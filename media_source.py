"""Select original-language YouTube audio, independently of download quality."""

import re
import shutil
from pathlib import Path

CACHE_VERSION = "original-v1"


def node_runtime():
    installed = shutil.which("node")
    bundled = (
        Path.home()
        / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node"
    )
    if installed:
        return installed
    if bundled.is_file():
        return str(bundled)
    raise RuntimeError(
        "Node.js is required for YouTube downloads. Install it and restart Moment."
    )


def original_audio_formats(info):
    """Keep video-only streams and original audio, excluding automatic dubs."""
    formats = info.get("formats", [])
    audio = [f for f in formats if f.get("acodec") not in (None, "none")]
    originals = [
        f
        for f in audio
        if (f.get("language_preference") or 0) >= 10
        or re.search(r"\boriginal\b", f.get("format_note") or "", re.I)
    ]
    languages = {f.get("language") for f in originals if f.get("language")}
    if not languages and info.get("language"):
        languages = {info["language"]}
    language_roots = {lang.split("-")[0] for lang in languages}
    original_ids = {f["format_id"] for f in originals}
    known = {f.get("language") for f in audio if f.get("language")}
    if language_roots:
        allowed = [
            f
            for f in audio
            if (
                f["format_id"] in original_ids
                or (f.get("language") or "").split("-")[0] in language_roots
            )
            and "dubbed" not in (f.get("format_note") or "").lower()
        ]
        # Single-language videos may label the page but omit stream languages.
        if not allowed and not known:
            allowed = [
                f for f in audio if "dubbed" not in (f.get("format_note") or "").lower()
            ]
    else:
        if len(known) > 1:
            raise RuntimeError(
                "The original audio track could not be identified. Upload the original video instead."
            )
        allowed = [
            f for f in audio if "dubbed" not in (f.get("format_note") or "").lower()
        ]
    if not allowed:
        raise RuntimeError(
            "The original audio is unavailable. Upload the original video instead."
        )
    ids = {f["format_id"] for f in allowed}
    return [f for f in formats if f.get("acodec") == "none" or f["format_id"] in ids]


def audio_details(info):
    streams = info.get("requested_formats") or [info]
    audio = next((f for f in streams if f.get("acodec") not in (None, "none")), {})
    return {key: audio.get(key) for key in ("format_id", "language", "format_note")}
