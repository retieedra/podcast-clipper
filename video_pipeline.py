"""Local video jobs: original audio, Whisper, clip selection and MP4 exports."""

import html
import json
import math
import os
import re
import subprocess
import threading
import time
import uuid
import local_config
from openai_editor import generate, editorial_prompt
from editorial_refinement import MAX_CLIPS, diverse_set, refine_clips, overlaps
from clip_boundaries import VERSION, mark_boundaries, eligible_ranges
from discovery_lenses import LENSES
from media_source import (
    CACHE_VERSION,
    node_runtime,
    original_audio_formats,
    audio_details,
)
from pathlib import Path
from urllib.parse import urlparse, parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
DATA = ROOT / ".data" / "jobs"
DATA.mkdir(parents=True, exist_ok=True)
JOBS = {}
WORKERS = {}
STATE_LOCK = threading.RLock()
MODEL_LOCK = threading.Lock()
TRANSCRIPTION_LOCK = threading.Lock()
MAX_UPLOAD = 2 * 1024**3


class Cancelled(Exception):
    pass


def youtube_url(value):
    u = urlparse(value.strip())
    host = (u.hostname or "").removeprefix("www.")
    if u.scheme not in ("http", "https") or u.username or u.password:
        raise ValueError("Paste a YouTube video link.")
    parts = u.path.strip("/").split("/")
    vid = (
        parts[0]
        if host == "youtu.be"
        else (
            (
                parse_qs(u.query).get("v", [""])[0]
                if u.path == "/watch"
                else (
                    parts[1]
                    if len(parts) > 1 and parts[0] in ("shorts", "live", "embed")
                    else ""
                )
            )
            if host in ("youtube.com", "m.youtube.com")
            else ""
        )
    )
    if not re.fullmatch(r"[\w-]{11}", vid, flags=re.ASCII):
        raise ValueError("Use a YouTube video link, not a channel or playlist.")
    return vid, "https://www.youtube.com/watch?v=" + vid


def update(job, **fields):
    with STATE_LOCK:
        job.update(fields, updated=time.time())
        target = DATA / job["id"] / "job.json"
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(job))
        temp.replace(target)


def validate_focus(value):
    if not isinstance(value, str) or len(value) > 500:
        raise ValueError("Keep your moment preferences under 500 characters.")
    return value.strip()


def focus_context(value):
    return (
        (
            "Viewer preferences for selecting moments: "
            + json.dumps(value)
            + ". Prioritize these topics when present, using only the source transcript. Keep the required duration and range rules.\n\n"
        )
        if value
        else ""
    )


def create(kind, title, url=None, focus=""):
    job = {
        "id": uuid.uuid4().hex,
        "kind": kind,
        "title": title,
        "url": url,
        "status": "queued",
        "stage": "opening",
        "message": "Opening your episode…",
        "percent": 0,
        "clips": [],
        "created": time.time(),
        "cancelled": False,
        "focus": validate_focus(focus),
        "pipeline_version": VERSION,
        "model": local_config.model(),
    }
    (DATA / job["id"]).mkdir()
    with STATE_LOCK:
        JOBS[job["id"]] = job
    update(job)
    return job


def get(job_id):
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        return None
    with STATE_LOCK:
        if job_id in JOBS:
            return dict(JOBS[job_id])
        p = DATA / job_id / "job.json"
        if not p.is_file():
            return None
        job = json.loads(p.read_text())
        if job["status"] in ("queued", "processing", "uploading"):
            job.update(
                status="error",
                message="Processing stopped when the local server restarted.",
                error="Processing stopped when the local server restarted. Please try again.",
            )
        JOBS[job_id] = job
        return dict(job)


def find_existing(url, focus=""):
    canonical = youtube_url(url)[1]
    focus = validate_focus(focus)
    candidates = []
    for path in DATA.glob("*/job.json"):
        try:
            item = get(path.parent.name)
            if (
                not item
                or item.get("pipeline_version") != VERSION
                or (item.get("compact_download") and not compact_mode())
                or item.get("model") != local_config.model()
                or item.get("url") != canonical
                or item.get("focus", "").strip() != focus
            ):
                continue
            if (
                item["status"] == "complete"
                and item.get("clips")
                and all(
                    (DATA / item["id"] / Path(urlsplit(c["video"]).path).name).is_file()
                    for c in item["clips"]
                )
            ):
                candidates.append(item)
            elif item["status"] in ("queued", "processing"):
                candidates.append(item)
        except (ValueError, OSError, KeyError):
            continue
    return max(candidates, key=lambda x: x.get("created", 0)) if candidates else None


def check(job):
    if job.get("cancelled"):
        raise Cancelled()


def cancel(job_id):
    get(job_id)
    with STATE_LOCK:
        job = JOBS.get(job_id)
        if job and job["status"] not in ("complete", "error", "cancelled"):
            update(job, cancelled=True, status="cancelled", message="Cancelled")
    return get(job_id)


def command(job, args, timeout=900, stdin=None, on_tick=None):
    check(job)
    with subprocess.Popen(
        args,
        stdin=subprocess.PIPE if stdin else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as proc:
        deadline = time.monotonic() + timeout
        try:
            while True:
                check(job)
                try:
                    out, err = proc.communicate(input=stdin, timeout=0.5)
                    break
                except subprocess.TimeoutExpired:
                    stdin = None
                    if on_tick:
                        on_tick()
                    if time.monotonic() > deadline:
                        raise RuntimeError(
                            "This processing step took too long. Try again with a shorter video."
                        )
            if proc.returncode:
                raise RuntimeError(
                    err.strip()[-1200:] or "The video could not be processed."
                )
            return out
        except BaseException:
            proc.kill()
            proc.communicate()
            raise


def ffmpeg():
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def normalize(rows):
    """Resolve overlapping caption cues while preserving source start times and words."""
    cleaned = []
    for r in rows:
        start, end = float(r["start"]), float(r["end"])
        text = html.unescape(re.sub(r"<[^>]+>", "", r["text"])).strip()
        if text and math.isfinite(start) and math.isfinite(end) and 0 <= start < end:
            cleaned.append(dict(r, start=start, end=end, text=text))
    cleaned.sort(key=lambda r: r["start"])
    result = []
    for i, r in enumerate(cleaned):
        end = (
            min(r["end"], cleaned[i + 1]["start"]) if i + 1 < len(cleaned) else r["end"]
        )
        if end > r["start"]:
            result.append(dict(r, end=end))
    if not result:
        raise RuntimeError("No spoken transcript could be found in this video.")
    return result


def group_cues(rows):
    """Combine brief captions into readable spans without discarding any cue."""
    groups = []
    current = None
    for r in mark_boundaries(rows):
        if current and (
            r["start"] - current["end"] > 3
            or current["safe_end"]
            or len(current["text"]) > 700
        ):
            groups.append(current)
            current = None
        if current:
            current["end"] = r["end"]
            current["text"] += " " + r["text"]
            current["safe_end"] = r["safe_end"]
        else:
            current = dict(r)
    if current:
        groups.append(current)
    for i, g in enumerate(groups):
        g["context_before"] = " ".join(r["text"] for r in groups[max(0, i - 2) : i])
        g["context_after"] = " ".join(r["text"] for r in groups[i + 1 : i + 3])
    return groups


def windows(rows):
    out = []
    i = 0
    while i < len(rows):
        batch = []
        length = 0
        for r in rows[i:]:
            if batch and (length + len(r["text"]) > 4700 or len(batch) >= 24):
                break
            batch.append(r)
            length += len(r["text"]) + 60
        if not batch:
            break
        out.append(batch)
        if i + len(batch) >= len(rows):
            break
        i += max(1, len(batch) - 4)
    return out


def compact_mode():
    return os.environ.get("MOMENT_COMPACT") == "1"


def download(job):
    import yt_dlp

    folder = DATA / job["id"]
    vid = youtube_url(job["url"])[0]
    cache = ROOT / ".data/youtube-cache"
    cache.mkdir(exist_ok=True)
    cached = cache / f"{vid}-{CACHE_VERSION}.mp4"
    meta = cache / f"{vid}-{CACHE_VERSION}.json"
    try:
        import requests

        response = requests.get(
            "https://i.ytimg.com/vi/" + vid + "/hqdefault.jpg", timeout=12
        )
        if (
            response.ok
            and response.headers.get("Content-Type", "").startswith("image/")
            and len(response.content) < 5_000_000
        ):
            (folder / "poster.jpg").write_bytes(response.content)
            update(job, thumbnail=f'/media/{job["id"]}/poster.jpg')
    except Exception:
        pass
    if cached.is_file() and meta.is_file():
        info = json.loads(meta.read_text())
        update(
            job,
            title=info.get("title") or job["title"],
            duration=info.get("duration"),
            audio_track=info.get("audio_track"),
            stage="download",
            message="Opening the downloaded episode…",
            percent=30,
        )
        return cached
    compact = compact_mode()
    if compact:
        update(job, compact_download=True)
    last = [0]

    def hook(d):
        check(job)
        if time.monotonic() - last[0] < 0.4:
            return
        last[0] = time.monotonic()
        total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
        frac = min(1, d.get("downloaded_bytes", 0) / total) if total else 0
        update(
            job,
            stage="download",
            message="Downloading the episode…",
            percent=10 + int(frac * 20),
            download_percent=round(frac * 100) if total else None,
        )

    node = node_runtime()
    opts = {
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "outtmpl": str(folder / "source.%(ext)s"),
        "format": (
            "bestvideo[height<=360]+bestaudio[abr<=80]/"
            "best[height<=360]/bestvideo[height<=360]+bestaudio"
            if compact
            else "bestvideo+bestaudio/best"
        ),
        "merge_output_format": "mp4",
        "ffmpeg_location": ffmpeg(),
        "progress_hooks": [hook],
        "socket_timeout": 30,
        "retries": 2,
        "fragment_retries": 2,
        "max_filesize": MAX_UPLOAD,
        "js_runtimes": {"node": {"path": node}},
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = json.loads(
            command(
                job,
                [
                    str(ROOT / ".venv/bin/python"),
                    "-m",
                    "yt_dlp",
                    "--no-playlist",
                    "--skip-download",
                    "--dump-single-json",
                    "--no-warnings",
                    "--js-runtimes",
                    "node:" + node,
                    job["url"],
                ],
                timeout=120,
            )
        )
        if info.get("is_live"):
            raise RuntimeError("Use a finished video rather than a live stream.")
        if (info.get("duration") or 0) > 4 * 3600:
            raise RuntimeError("Please use an episode shorter than four hours.")
        info["formats"] = original_audio_formats(info)
        # Metadata extraction may contain a previously selected dubbed stream.
        # Let the downloader select again from the original-language formats only.
        for key in ("requested_formats", "requested_downloads"):
            info.pop(key, None)
        update(
            job,
            title=info.get("title") or job["title"],
            duration=info.get("duration"),
            percent=10,
            stage="download",
            message="Downloading the episode…",
        )
        info = ydl.process_ie_result(info, download=True)
        track = audio_details(info)
        update(job, audio_track=track)
    check(job)
    files = [
        p
        for p in folder.glob("source.*")
        if p.suffix in (".mp4", ".mkv", ".webm", ".mov")
    ]
    if not files:
        raise RuntimeError("The video download did not produce a playable file.")
    source = max(files, key=lambda p: p.stat().st_size)
    # Reuse completed source downloads for future sessions from this same public video.
    import shutil

    if source.suffix == ".mp4" and not compact:
        temporary = cached.with_suffix(".tmp")
        shutil.copyfile(source, temporary)
        temporary.replace(cached)
        meta.write_text(
            json.dumps(
                {
                    "title": job["title"],
                    "duration": job.get("duration"),
                    "audio_track": track,
                }
            )
        )
    return source


def transcribe(job, source):
    update(job, stage="transcript", message="Preparing the audio…", percent=30)
    audio = DATA / job["id"] / "audio.wav"
    command(
        job,
        [
            ffmpeg(),
            "-nostdin",
            "-y",
            "-i",
            str(source),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            str(audio),
        ],
    )
    update(job, message="Waiting for the local transcription worker…")
    while not TRANSCRIPTION_LOCK.acquire(timeout=0.5):
        check(job)
    try:
        check(job)
        progress_file = DATA / job["id"] / "transcription-progress.json"
        progress_file.unlink(missing_ok=True)
        started = time.monotonic()
        last_update = [0]

        def progress():
            now = time.monotonic()
            if now - last_update[0] < 2:
                return
            last_update[0] = now
            state = (
                json.loads(progress_file.read_text()) if progress_file.exists() else {}
            )
            elapsed = int(now - started)
            done, total = state.get("completed", 0), state.get("total", 0)
            fraction = min(1, done / total) if total else 0
            if total:
                message = f"Transcribing audio: {int(done)//60}:{int(done)%60:02d} of {int(total)//60}:{int(total)%60:02d} ({round(fraction*100)}%)"
            else:
                message = (
                    "Loading the speech model and reading the first audio segment…"
                )
            update(
                job,
                message=f"{message} · {elapsed//60}:{elapsed%60:02d} elapsed",
                percent=32 + int(fraction * 28),
                transcription=state,
            )

        args = [
            str(ROOT / ".venv/bin/python"),
            str(ROOT / "transcribe.py"),
            str(audio),
            "--progress",
            str(progress_file),
        ]
        language = (job.get("audio_track") or {}).get("language")
        if language:
            args.extend(["--language", language.split("-")[0]])
        progress()
        result = command(job, args, timeout=3600, on_tick=progress)
        if progress_file.exists():
            update(job, transcription=json.loads(progress_file.read_text()))
    finally:
        TRANSCRIPTION_LOCK.release()
    rows = normalize(json.loads(result))
    if compact_mode():
        audio.unlink(missing_ok=True)
    return rows


def discover_candidates(job, rows, selector):
    batches = windows(group_cues(rows))
    candidates = []
    diagnostics = {
        "words": len(rows),
        "sections": len(batches),
        "eligible_ranges": [len(eligible_ranges(batch)) for batch in batches],
        "accepted_per_section": [],
        "discovery_version": VERSION,
        "passes": [],
    }
    if not any(diagnostics["eligible_ranges"]):
        raise RuntimeError(
            "The transcript has no usable sentence boundaries for 30–90 second clips. Check the source audio and try again."
        )
    for i, batch in enumerate(batches):
        section_count = 0
        for j, (lens, (label, _)) in enumerate(LENSES.items()):
            check(job)
            update(
                job,
                stage="select",
                message=f"Looking for {label}: section {i+1} of {len(batches)}…",
                percent=60 + int((i + j / len(LENSES)) / len(batches) * 18),
                section=i + 1,
                sections=len(batches),
            )
            with MODEL_LOCK:
                check(job)
                choices = selector(
                    batch, focus=job.get("focus", ""), review=False, lens=lens
                )["clips"]
            check(job)
            section_count += len(choices)
            diagnostics["passes"].append(
                dict(section=i + 1, lens=lens, candidates=len(choices))
            )
            for c in choices:
                duplicate = next(
                    (
                        x
                        for x in candidates
                        if abs(c["start"] - x["start"]) < 8
                        and abs(c["end"] - x["end"]) < 8
                    ),
                    None,
                )
                if duplicate is not None:
                    duplicate["discovery_reasons"][lens] = c["reason"]
                    if lens not in duplicate["discovery_lenses"]:
                        duplicate["discovery_lenses"].append(lens)
                else:
                    candidates.append(
                        dict(
                            c,
                            discovery_version=VERSION,
                            discovery_lenses=[lens],
                            discovery_reasons={lens: c["reason"]},
                        )
                    )
            (DATA / job["id"] / "selection-diagnostics.json").write_text(
                json.dumps(diagnostics)
            )
        diagnostics["accepted_per_section"].append(section_count)
    (DATA / job["id"] / "selection-diagnostics.json").write_text(
        json.dumps(diagnostics)
    )
    return candidates


def choose(job, rows, selector):
    candidates_from = job.get("candidates_from")
    if candidates_from:
        candidates = json.loads(
            (DATA / candidates_from / "candidates.json").read_text()
        )
        if not candidates or any(
            c.get("discovery_version") != VERSION for c in candidates
        ):
            candidates = discover_candidates(job, rows, selector)
    else:
        candidates = discover_candidates(job, rows, selector)
    if not candidates:
        return []
    pool = list(candidates)
    (DATA / job["id"] / "candidates.json").write_text(json.dumps(pool))
    # Rank candidates in bounded groups while preserving useful formats.
    while len(candidates) > MAX_CLIPS:
        winners = []
        for offset in range(0, len(candidates), 10):
            batch = candidates[offset : offset + 10]
            if len(batch) <= MAX_CLIPS:
                winners.extend(batch)
                continue
            update(
                job,
                stage="select",
                message="Comparing the strongest moments…",
                percent=79,
            )
            body = focus_context(job.get("focus", "")) + "\n\n".join(
                f'C{i}: {c["title"]} | {c["end"]-c["start"]:.1f} seconds | {c.get("format")} | {c.get("angle")}\n{c["reason"]}\nDiscovery reasons: {json.dumps(c.get("discovery_reasons", {}))}\n{c["quote"]}\nBefore: {c.get("context_before", "")}\nAfter: {c.get("context_after", "")}'
                for i, c in enumerate(batch)
            )
            with MODEL_LOCK:
                ranks = generate(
                    editorial_prompt("rank-clips.txt"),
                    body,
                    [f"C{i}" for i in range(len(batch))],
                    max_clips=MAX_CLIPS,
                )
            seen = set()
            for r in ranks[:MAX_CLIPS]:
                if re.fullmatch(r"C\d+", r["range"]):
                    k = int(r["range"][1:])
                    if k < len(batch) and k not in seen:
                        winners.append(batch[k])
                        seen.add(k)
        if not winners:
            raise RuntimeError("The model could not rank the selected moments.")
        candidates = winners
    proposed = diverse_set(candidates, pool)

    def refinement_progress(index, total):
        check(job)
        update(
            job,
            stage="select",
            message=f"Finishing the thought: clip {index+1} of {total}…",
            percent=79,
        )

    with MODEL_LOCK:
        selected = refine_clips(rows, proposed, progress=refinement_progress)
        attempted = list(proposed)
        # A rejected cut should not prevent another complete source moment from
        # filling the collection. Bound retries to control API use.
        while len(attempted) < MAX_CLIPS + 5:
            need_short = not any(
                c["speech_end"] - c["speech_start"] <= 45 for c in selected
            )
            if len(selected) >= MAX_CLIPS and not need_short:
                break
            remaining = [
                c
                for c in candidates + pool
                if c not in attempted and not any(overlaps(c, x) for x in selected)
            ]
            remaining.sort(
                key=lambda c: (
                    (c["end"] - c["start"] > 45)
                    if need_short
                    else (c["end"] - c["start"] <= 45)
                )
            )
            if not remaining:
                break
            candidate = remaining[0]
            attempted.append(candidate)
            check(job)
            update(job, message="Checking an alternative complete moment…", percent=79)
            alternatives = refine_clips(rows, [candidate], prefer_short=need_short)
            for clip in alternatives:
                if any(overlaps(clip, x) for x in selected):
                    continue
                if len(selected) < MAX_CLIPS:
                    selected.append(clip)
                elif need_short and clip["speech_end"] - clip["speech_start"] <= 45:
                    selected[-1] = clip
    (DATA / job["id"] / "selected-clips.json").write_text(json.dumps(selected))
    return selected


def trim_tail_padding(job, source, clip):
    """Stop in a pause if the next voice starts inside the optional padding."""
    end = clip["end"]
    speech_end = clip.get("speech_end", end)
    padding = end - speech_end
    if padding < 0.17:
        return clip
    try:
        log = command(
            job,
            [
                ffmpeg(),
                "-nostdin",
                "-v",
                "error",
                "-ss",
                str(speech_end),
                "-t",
                str(padding),
                "-i",
                str(source),
                "-map",
                "0:a:0",
                "-af",
                "asetpts=PTS-STARTPTS,silencedetect=noise=-42dB:d=0.15,"
                "ametadata=mode=print:file=-",
                "-f",
                "null",
                "-",
            ],
            timeout=15,
        )
    except RuntimeError:
        # Silence detection is optional on older FFmpeg builds.
        return clip
    # Only a completed pause has an end event. An uninterrupted quiet tail
    # should be kept, and a timestamp alone cannot justify removing speech.
    events = re.findall(r"lavfi\.silence_end=([0-9.]+)", log)
    if not events:
        return clip
    resume = float(events[-1])
    if 0.15 <= resume <= padding - 0.02:
        cut = round(speech_end + resume - 0.05, 3)
        if cut - clip["start"] >= 30:
            return dict(clip, end=cut)
    return clip


def render(job, source, clips):
    result = []
    for i, c in enumerate(clips):
        if not c.get("boundary_checked"):
            raise RuntimeError(
                "Clip boundaries were not checked. Please generate new clips."
            )
        check(job)
        update(
            job,
            stage="export",
            message=f"Creating clip {i+1} of {len(clips)}…",
            percent=80 + int(i / max(1, len(clips)) * 19),
        )
        c = trim_tail_padding(job, source, c)
        name = f"clip-{i+1}.mp4"
        dest = DATA / job["id"] / name
        command(
            job,
            [
                ffmpeg(),
                "-nostdin",
                "-y",
                "-ss",
                str(c["start"]),
                "-i",
                str(source),
                "-t",
                str(c["end"] - c["start"]),
                "-map",
                "0:v:0",
                "-map",
                "0:a:0?",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "17",
                "-c:a",
                "aac",
                "-b:a",
                "256k",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(dest),
            ],
            timeout=600,
        )
        result.append(
            dict(
                c,
                video=f'/media/{job["id"]}/{name}',
                download=f'/media/{job["id"]}/{name}?download=1',
                bytes=dest.stat().st_size,
            )
        )
    return result


def run(job, selector, source=None):
    try:
        update(job, status="processing")
        local_config.api_key()
        if job["kind"] == "youtube" and source is None:
            source = download(job)
        transcript_from = job.get("transcript_from")
        if transcript_from:
            rows = normalize(
                json.loads((DATA / transcript_from / "transcript.json").read_text())
            )
            update(job, message="Reusing the verified local transcript…", percent=60)
        else:
            rows = transcribe(job, source)
        update(job, transcript_source="Local Whisper with word timestamps")
        check(job)
        (DATA / job["id"] / "transcript.json").write_text(
            json.dumps(rows, ensure_ascii=False)
        )
        update(
            job,
            transcript_segments=len(rows),
            stage="select",
            percent=60,
            message="Finding complete moments…",
        )
        clips = choose(job, rows, selector)
        if not clips:
            update(
                job,
                status="complete",
                stage="done",
                percent=100,
                message="No complete 30–90 second moments were selected.",
                clips=[],
            )
            return
        exported = render(job, source, clips)
        update(
            job,
            status="complete",
            stage="done",
            message="Your clips are ready.",
            percent=100,
            clips=exported,
        )
    except Cancelled:
        update(job, status="cancelled", message="Cancelled")
    except Exception as e:
        (DATA / job["id"] / "error.txt").write_text(str(e))
        message = str(e)
        if "Sign in" in message or "confirm you" in message:
            message = "YouTube could not provide this video for download. You can upload the video directly instead."
        update(
            job,
            status="error",
            error=message[:500],
            message="Could not finish this episode.",
        )


def start(job, selector, source=None):
    def work():
        try:
            run(job, selector, source)
        finally:
            with STATE_LOCK:
                WORKERS.pop(job["id"], None)

    with STATE_LOCK:
        worker = threading.Thread(target=work, daemon=True)
        WORKERS[job["id"]] = worker
        worker.start()


def worker_active(job_id):
    with STATE_LOCK:
        return job_id in WORKERS
