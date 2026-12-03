"""Select and review complete timestamped clips through the OpenAI editor."""

import json
import math
from pathlib import Path
import re

import local_config
import video_pipeline as pipeline
from openai_editor import generate, editorial_prompt
from clip_boundaries import mark_boundaries, eligible_ranges
from discovery_lenses import LENSES

ROOT = Path(__file__).resolve().parent


def select(rows, focus="", review=True, lens=None):
    if lens is not None and lens not in LENSES:
        raise ValueError("Unknown discovery lens.")
    local_config.api_key()
    focus = pipeline.validate_focus(focus)
    if not isinstance(rows, list) or not rows or len(rows) > 500:
        raise ValueError("Use a timestamped transcript excerpt with 1–500 segments.")
    lines = []
    prev = 0
    for i, r in enumerate(rows):
        if not isinstance(r, dict):
            raise ValueError("Each segment needs start, end and text.")
        a, b, t = (r.get(k) for k in ("start", "end", "text"))
        if (
            not all(type(v) in (int, float) and math.isfinite(v) for v in (a, b))
            or not (prev <= a < b)
            or not isinstance(t, str)
            or not t.strip()
        ):
            raise ValueError(
                "Segments need ordered, non-overlapping times in seconds and nonempty text."
            )
        prev = b
        lines.append(f"S{i} [{a:g} to {b:g} sec]: {t}")
    transcript = (
        "Select complete exchanges. S1-S4, for example, includes every segment from S1 through S4.\n"
        + "\n".join(lines)
    )
    if len(transcript) > 7500:
        raise ValueError(
            "Use a shorter excerpt for this first prompt test (about 5 minutes)."
        )
    rows = mark_boundaries(rows)
    ranges = eligible_ranges(rows)
    if not ranges:
        return {"clips": []}
    if len(ranges) > 250:
        raise ValueError("Choose a shorter excerpt with fewer possible cuts.")
    transcript = pipeline.focus_context(focus) + transcript
    prompt = editorial_prompt("clip-editor-v3.txt")
    limit = 3
    if lens is not None:
        prompt += "\n\n" + (ROOT / "prompts" / LENSES[lens][1]).read_text()
        limit = 2
    cuts = generate(
        prompt,
        transcript,
        ranges,
        max_clips=limit,
        editorial=True,
    )
    used = set()
    valid = []
    for c in cuts[:limit]:
        if c["range"] not in ranges:
            continue
        a, b = map(int, re.findall(r"\d+", c["range"]))
        if type(a) != int or type(b) != int or not 0 <= a <= b < len(rows):
            continue
        ids = set(range(a, b + 1))
        start, end = rows[a]["start"], rows[b]["end"]
        if ids & used or not 30 <= end - start <= 90:
            continue
        used.update(ids)
        valid.append(
            dict(
                title=c["title"],
                reason=c["payoff"],
                start=start,
                end=end,
                quote=" ".join(r["text"] for r in rows[a : b + 1]),
                boundary_checked=review,
                format=c.get("format", "answer"),
                angle=c.get("angle", "explanation"),
                context_before=rows[a].get(
                    "context_before",
                    " ".join(r["text"] for r in rows[max(0, a - 2) : a]),
                ),
                context_after=rows[b].get(
                    "context_after", " ".join(r["text"] for r in rows[b + 1 : b + 3])
                ),
            )
        )
    if valid and review:
        review = generate(
            editorial_prompt("clip-boundary-review-v2.txt"),
            json.dumps({f"C{i}": c for i, c in enumerate(valid)}),
            [f"C{i}" for i in range(len(valid))],
        )
        accepted = {c["range"] for c in review}
        valid = [c for i, c in enumerate(valid) if f"C{i}" in accepted]
    return {"clips": valid}
