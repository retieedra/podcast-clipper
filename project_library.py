"""Disk-backed projects and narrowly scoped local file actions."""

import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import video_pipeline as pipeline


def folder(job_id):
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        raise ValueError("This project could not be found.")
    path = pipeline.DATA / job_id
    if path.is_symlink() or not path.is_dir():
        raise ValueError("This project could not be found.")
    return path


def source_for(job):
    base = folder(job["id"])
    for name in ("source.mp4", "source.mov", "source.webm", "source.mkv"):
        path = base / name
        if path.is_file() and not path.is_symlink():
            return path
    if job["kind"] == "youtube":
        vid = pipeline.youtube_url(job["url"])[0]
        path = (
            pipeline.ROOT
            / ".data/youtube-cache"
            / f"{vid}-{pipeline.CACHE_VERSION}.mp4"
        )
        if path.is_file() and not path.is_symlink():
            return path
    return None


def reusable(job):
    return bool(
        job.get("pipeline_version") == pipeline.VERSION
        and (job["kind"] != "youtube" or job.get("audio_track"))
        and (folder(job["id"]) / "transcript.json").is_file()
        and source_for(job)
    )


def describe(job):
    base = folder(job["id"])
    clips = []
    for clip in job.get("clips", []):
        name = Path(urlsplit(clip.get("video", "")).path).name
        available = bool(
            re.fullmatch(r"clip-[1-5]\.mp4", name) and (base / name).is_file()
        )
        clips.append(dict(clip, available=available))
    return dict(
        job,
        clips=clips,
        can_retry=reusable(job),
        busy=pipeline.worker_active(job["id"]),
        storage_bytes=sum(
            p.stat().st_size
            for p in base.rglob("*")
            if p.is_file() and not p.is_symlink()
        ),
    )


def list_projects():
    projects = []
    with pipeline.STATE_LOCK:
        for path in pipeline.DATA.glob("*/job.json"):
            try:
                folder(path.parent.name)
                job = pipeline.get(path.parent.name)
                if job:
                    projects.append(describe(job))
            except (ValueError, OSError, KeyError, TypeError):
                continue
    return sorted(projects, key=lambda j: j.get("created", 0), reverse=True)


def set_hidden(job_id, hidden):
    with pipeline.STATE_LOCK:
        folder(job_id)
        pipeline.get(job_id)
        job = pipeline.JOBS.get(job_id)
        if not job:
            raise ValueError("This project could not be found.")
        pipeline.update(job, hidden=hidden)
        return describe(job)


def delete_project(job_id):
    with pipeline.STATE_LOCK:
        base = folder(job_id)
        job = pipeline.get(job_id)
        if (
            not job
            or pipeline.worker_active(job_id)
            or job["status"] in ("queued", "processing", "uploading")
        ):
            raise ValueError(
                "Stop processing and wait for this project to finish stopping before deleting it."
            )
        for other in list_projects():
            if (
                other["id"] != job_id
                and other.get("transcript_from") == job_id
                and (other["busy"] or other["status"] in ("queued", "processing"))
            ):
                raise ValueError(
                    "Another project is still using this transcript. Wait for it to finish."
                )
        shutil.rmtree(base)
        pipeline.JOBS.pop(job_id, None)


def reveal(job_id, clip=None):
    base = folder(job_id)
    target = base
    if clip is not None:
        if not isinstance(clip, str) or not re.fullmatch(r"clip-[1-5]\.mp4", clip):
            raise ValueError("Choose an existing clip.")
        target = base / clip
    if not target.exists() or target.is_symlink():
        raise ValueError("This file is no longer on this Mac.")
    subprocess.run(["/usr/bin/open", "-R", str(target)], check=True, timeout=10)


def retry(job_id, focus, selector):
    """Snapshot reusable inputs before starting so old projects can be deleted safely."""
    with pipeline.STATE_LOCK:
        prior = pipeline.get(job_id)
        if not prior or not reusable(prior):
            raise ValueError(
                "The saved source or transcript is unavailable. Choose the source again."
            )
        if pipeline.worker_active(job_id) or prior["status"] in (
            "queued",
            "processing",
            "uploading",
        ):
            raise ValueError(
                "Wait for this project to finish before finding different clips."
            )
        focus = pipeline.validate_focus(focus)
        job = pipeline.create(prior["kind"], prior["title"], prior.get("url"), focus)
        base = folder(job["id"])
        source = source_for(prior)
        dest = base / ("source" + source.suffix)
        try:
            # A hard link avoids duplicating a large source and survives deletion of the old project.
            try:
                os.link(source, dest)
            except OSError:
                shutil.copyfile(source, dest)
            shutil.copyfile(
                folder(job_id) / "transcript.json", base / "transcript.json"
            )
            pipeline.update(
                job,
                transcript_from=job["id"],
                compact_download=prior.get("compact_download", False),
                audio_track=prior.get("audio_track"),
                duration=prior.get("duration"),
            )
        except Exception:
            shutil.rmtree(base)
            pipeline.JOBS.pop(job["id"], None)
            raise
        pipeline.start(job, selector, dest)
        return job
