"""Loopback-only Moment API, background video jobs and local media delivery."""

import json, mimetypes, re, subprocess
from urllib.parse import unquote, parse_qs
import video_pipeline as pipeline
import project_library as library
import local_config
from clip_selection import select
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent
FILES = {"/examples/editor-test.json": "examples/editor-test.json"}


class Handler(BaseHTTPRequestHandler):
    def send(self, code, data, kind="application/json"):
        if not isinstance(data, bytes):
            data = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        port = self.server.server_port
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origins = {
            None,
            *("http://" + h for h in hosts),
            "http://127.0.0.1:4174",
            "http://localhost:4174",
        }
        return (
            self.headers.get("Host") in hosts and self.headers.get("Origin") in origins
        )

    def do_GET(self):
        if not self.allowed():
            return self.send(403, {})
        request_path = self.path.split("?")[0]
        if request_path == "/api/projects":
            return self.send(200, {"projects": library.list_projects()})
        if request_path == "/api/health":
            try:
                local_config.api_key()
                configured = True
            except RuntimeError:
                configured = False
            return self.send(
                200,
                {
                    "service": "moment",
                    "ready": configured,
                    "provider": "openai",
                    "model": local_config.model(),
                },
            )
        if request_path == "/api/episodes":
            try:
                query = parse_qs(self.path.partition("?")[2])
                job = pipeline.find_existing(
                    query.get("url", [""])[0], query.get("focus", [""])[0]
                )
                return self.send(200, {"job": library.describe(job) if job else None})
            except ValueError as e:
                return self.send(400, {"error": str(e)})
        match = re.fullmatch(r"/api/jobs/([a-f0-9]{32})", request_path)
        if match:
            try:
                with pipeline.STATE_LOCK:
                    job = pipeline.get(match[1])
                    data = library.describe(job) if job else None
                return self.send(200 if data else 404, data or {"error": "This project is no longer on this Mac."})
            except (ValueError, OSError):
                return self.send(404, {"error": "This project is no longer on this Mac."})
        media = re.fullmatch(
            r"/media/([a-f0-9]{32})/(clip-[1-5]\.mp4|poster\.jpg)", request_path
        )
        if media:
            path = pipeline.DATA / media[1] / media[2]
            if not path.is_file():
                return self.send(404, {})
            if path.suffix == ".jpg":
                return self.send(200, path.read_bytes(), "image/jpeg")
            return self.media(path)
        build = ROOT / "frontend" / "dist"
        if request_path in ("/", "/index.html"):
            path = build / "index.html"
            if not path.is_file():
                return self.send(
                    503,
                    {
                        "error": "The frontend build is missing. Run start_moment.py to build and start Moment."
                    },
                )
        elif request_path in (
            "/art/pixel-wave.mp4",
            "/art/pixel-wave.png",
        ) or re.fullmatch(r"/assets/[A-Za-z0-9_.-]+", request_path):
            path = build / request_path.lstrip("/")
        else:
            relative = FILES.get(request_path)
            if not relative:
                return self.send(404, {})
            path = ROOT / relative
        if not path.is_file():
            return self.send(404, {})
        self.send(
            200,
            path.read_bytes(),
            mimetypes.guess_type(str(path))[0] or "application/octet-stream",
        )

    def media(self, path):
        size = path.stat().st_size
        start = 0
        end = size - 1
        status = 200
        value = self.headers.get("Range")
        if value:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", value)
            if not match or not any(match.groups()):
                return self.send(416, {"error": "Invalid byte range."})
            if not match[1]:
                start = max(0, size - int(match[2]))
            else:
                start = int(match[1])
                end = min(end, int(match[2])) if match[2] else end
            if start >= size or end < start:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if "download=1" in self.path:
            self.send_header(
                "Content-Disposition", f'attachment; filename="moment-{path.name}"'
            )
        self.end_headers()
        try:
            with path.open("rb") as f:
                f.seek(start)
                remaining = end - start + 1
                while remaining:
                    chunk = f.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_DELETE(self):
        if not self.allowed():
            return self.send(403, {})
        project = re.fullmatch(r"/api/projects/([a-f0-9]{32})", self.path)
        if project:
            try:
                library.delete_project(project[1])
                return self.send(200, {"deleted": True})
            except (ValueError, OSError) as e:
                return self.send(400, {"error": str(e)})
        match = re.fullmatch(r"/api/jobs/([a-f0-9]{32})", self.path)
        if not match:
            return self.send(404, {})
        job = pipeline.cancel(match[1])
        self.send(200 if job else 404, job or {})

    def do_POST(self):
        if not self.allowed():
            return self.send(403, {})
        try:
            size = int(self.headers.get("Content-Length", 0))
            action = re.fullmatch(r"/api/projects/([a-f0-9]{32})/(reveal|visibility|retry)", self.path)
            if action:
                if self.headers.get_content_type() != "application/json" or not 0 < size <= 10000:
                    return self.send(400, {"error": "Invalid project action."})
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("Invalid project action.")
                job_id, operation = action.groups()
                if operation == "reveal":
                    library.reveal(job_id, data.get("clip"))
                    return self.send(200, {"revealed": True})
                if operation == "visibility":
                    if not isinstance(data.get("hidden"), bool):
                        raise ValueError("Choose whether to hide this project.")
                    return self.send(200, library.set_hidden(job_id, data["hidden"]))
                local_config.api_key()
                return self.send(202, library.retry(job_id, data.get("focus", ""), select))
            local_config.api_key()
            if self.path == "/api/jobs/upload":
                name = Path(unquote(self.headers.get("X-Filename", "video.mp4"))).name
                ext = Path(name).suffix.lower()
                if ext not in (".mp4", ".mov", ".webm"):
                    return self.send(
                        400, {"error": "Choose an MP4, MOV or WebM video."}
                    )
                if not 0 < size <= pipeline.MAX_UPLOAD:
                    return self.send(413, {"error": "Choose a video under 2 GB."})
                job = pipeline.create(
                    "video",
                    name,
                    focus=pipeline.validate_focus(
                        unquote(self.headers.get("X-Moment-Focus", ""))
                    ),
                )
                path = pipeline.DATA / job["id"] / ("source" + ext)
                self.connection.settimeout(180)
                pipeline.update(
                    job,
                    status="uploading",
                    stage="upload",
                    message="Importing your video…",
                )
                try:
                    with path.open("wb") as f:
                        remaining = size
                        while remaining:
                            chunk = self.rfile.read(min(1024 * 1024, remaining))
                            if not chunk:
                                raise ValueError("The video upload was interrupted.")
                            f.write(chunk)
                            remaining -= len(chunk)
                    pipeline.start(job, select, path)
                    return self.send(202, dict(job))
                except Exception:
                    path.unlink(missing_ok=True)
                    pipeline.update(
                        job,
                        status="error",
                        error="The upload was interrupted. Please try again.",
                    )
                    raise
            if self.headers.get_content_type() != "application/json":
                return self.send(415, {})
            if not 0 < size <= 200000:
                return self.send(413, {"error": "The request is too large."})
            data = json.loads(self.rfile.read(size))
            if self.path == "/api/jobs/youtube":
                if not isinstance(data, dict) or not isinstance(data.get("url"), str):
                    raise ValueError("Paste a YouTube link.")
                vid, url = pipeline.youtube_url(data["url"])
                focus = pipeline.validate_focus(data.get("focus", ""))
                with pipeline.STATE_LOCK:
                    existing = pipeline.find_existing(url, focus)
                    if existing and not data.get("force"):
                        return self.send(200, dict(existing, reused=True))
                    title = existing["title"] if existing else "Opening episode…"
                    for metadata in (
                        ROOT / ".data/youtube-cache" / f"{vid}-hq.json",
                        ROOT / ".data/youtube-cache" / f"{vid}.json",
                    ):
                        if metadata.is_file():
                            try:
                                title = (
                                    json.loads(metadata.read_text()).get("title")
                                    or title
                                )
                                break
                            except (ValueError, OSError):
                                pass
                    transcript_from = data.get("reuse_transcript_from")
                    if transcript_from:
                        prior = (
                            pipeline.get(transcript_from)
                            if isinstance(transcript_from, str)
                            else None
                        )
                        if (
                            not prior
                            or prior.get("url") != url
                            or not prior.get("audio_track")
                            or not (
                                pipeline.DATA / transcript_from / "transcript.json"
                            ).is_file()
                            or not (
                                ROOT
                                / ".data/youtube-cache"
                                / f"{vid}-{pipeline.CACHE_VERSION}.mp4"
                            ).is_file()
                        ):
                            raise ValueError(
                                "A verified transcript and original source are required for this retry."
                            )
                    job = pipeline.create("youtube", title, url, focus=focus)
                    if transcript_from:
                        pipeline.update(job, transcript_from=transcript_from)
                        if (
                            data.get("reuse_candidates")
                            and prior.get("model") == local_config.model()
                            and (
                                pipeline.DATA / transcript_from / "candidates.json"
                            ).is_file()
                        ):
                            pipeline.update(job, candidates_from=transcript_from)
                    pipeline.start(job, select)
                return self.send(202, dict(job))
            if self.path != "/api/select":
                return self.send(404, {})
            if not pipeline.MODEL_LOCK.acquire(False):
                return self.send(
                    429,
                    {
                        "error": "The model is processing another episode. Try again shortly."
                    },
                )
            try:
                self.send(
                    200,
                    (
                        select(data.get("rows"), data.get("focus", ""))
                        if isinstance(data, dict)
                        else select(data)
                    ),
                )
            finally:
                pipeline.MODEL_LOCK.release()
        except ValueError as e:
            self.send(400, {"error": str(e)})
        except (OSError, RuntimeError, subprocess.SubprocessError, KeyError) as e:
            self.send(503, {"error": str(e)[:500]})


if __name__ == "__main__":
    port = local_config.port()
    print(f"Moment is ready at http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
