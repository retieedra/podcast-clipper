"""Collection variety and final sentence-level, context-aware clip boundaries."""

import json
from pathlib import Path

from clip_boundaries import ends_sentence
from openai_editor import generate, editorial_prompt

ROOT = Path(__file__).resolve().parent
MAX_CLIPS = 5


def overlaps(a, b):
    return max(a["start"], b["start"]) < min(a["end"], b["end"])


def diverse_set(ranked, pool, limit=MAX_CLIPS):
    """Reserve useful formats without inventing them or duplicating a moment."""
    ordered = ranked + [c for c in pool if c not in ranked]
    selected = []
    preferences = [
        lambda c: 30 <= c["end"] - c["start"] <= 45,
        lambda c: c.get("angle") == "unexpected",
    ]
    for matches in preferences:
        if any(matches(c) for c in selected):
            continue
        options = (
            sorted(ordered, key=lambda c: c["end"] - c["start"] <= 45)
            if selected
            else ordered
        )
        choice = next(
            (
                c
                for c in options
                if matches(c) and not any(overlaps(c, other) for other in selected)
            ),
            None,
        )
        if choice:
            selected.append(choice)
    for candidate in sorted(ordered, key=lambda c: c["end"] - c["start"] <= 45):
        if len(selected) >= limit:
            break
        if not any(overlaps(candidate, other) for other in selected):
            selected.append(candidate)
    return selected[:limit]


def sentences(words):
    """Preserve every word and expose each actual sentence end as a cut option."""
    result = []
    current = []
    for word in words:
        current.append(word)
        if ends_sentence(word["text"]):
            result.append(
                {
                    "start": current[0]["start"],
                    "end": word["end"],
                    "text": " ".join(w["text"] for w in current),
                    "complete": True,
                }
            )
            current = []
    if current:
        result.append(
            {
                "start": current[0]["start"],
                "end": current[-1]["end"],
                "text": " ".join(w["text"] for w in current),
                "complete": False,
            }
        )
    return result


def excerpt_context(rows, start, end):
    return " ".join(r["text"] for r in rows if start <= r["start"] < end)


def padded_times(words, start, end):
    """Add a little breathing room only where no adjacent spoken word is present."""
    previous = max((w["end"] for w in words if w["end"] <= start), default=0)
    following = min(
        (w["start"] for w in words if w["start"] >= end), default=end + 0.55
    )
    head = min(0.12, max(0, start - previous) / 2)
    # Let the final word decay naturally, stopping 50 ms before the next word.
    # This is timing padding, not a substitute for selecting the full thought.
    tail = min(0.5, max(0, following - end - 0.05))
    remaining = max(0, 90 - (end - start))
    tail = min(tail, remaining)
    head = min(head, remaining - tail)
    return round(max(0, start - head), 3), round(end + tail, 3)


def refine_clips(words, clips, progress=lambda index, total: None, prefer_short=True):
    source = sentences(words)
    refined = []
    short_index = next(
        (i for i, c in enumerate(clips) if c["end"] - c["start"] <= 45),
        (
            min(range(len(clips)), key=lambda i: clips[i]["end"] - clips[i]["start"])
            if clips
            else None
        ),
    )
    if not prefer_short:
        short_index = None
    for index, candidate in enumerate(clips):
        progress(index, len(clips))
        nearby = [
            r
            for r in source
            if r["end"] >= candidate["start"] - 45
            and r["start"] <= candidate["end"] + 45
        ]
        ranges = []
        for a, first in enumerate(nearby):
            for b in range(a, len(nearby)):
                last = nearby[b]
                duration = last["end"] - first["start"]
                shared = min(last["end"], candidate["end"]) - max(
                    first["start"], candidate["start"]
                )
                if last["complete"] and 30 <= duration <= 90 and shared >= 15:
                    ranges.append(f"S{a}-S{b}")
        body = json.dumps(
            {
                "candidate": candidate,
                "short_slot": index == short_index,
                "sentences": {f"S{i}": r for i, r in enumerate(nearby)},
            }
        )
        choices = generate(
            editorial_prompt("clip-refinement-v1.txt"),
            body,
            ranges,
            max_clips=1,
            editorial=True,
        )
        if not choices:
            continue
        choice = choices[0]
        a, b = (int(part[1:]) for part in choice["range"].split("-"))
        start, end = nearby[a]["start"], nearby[b]["end"]
        cut_start, cut_end = padded_times(words, start, end)
        clip = dict(
            candidate,
            title=choice["title"],
            reason=choice["payoff"],
            start=cut_start,
            end=cut_end,
            speech_start=start,
            speech_end=end,
            quote=" ".join(r["text"] for r in nearby[a : b + 1]),
            format=choice["format"],
            angle=choice["angle"],
            boundary_checked=False,
            context_before=excerpt_context(source, start - 45, start),
            context_after=excerpt_context(source, end, end + 45),
        )
        if not any(overlaps(clip, other) for other in refined):
            refined.append(clip)
    if not refined:
        return []
    accepted = generate(
        editorial_prompt("clip-final-review-v1.txt"),
        json.dumps({f"C{i}": c for i, c in enumerate(refined)}),
        [f"C{i}" for i in range(len(refined))],
        max_clips=MAX_CLIPS,
    )
    ids = {c["range"] for c in accepted}
    return [
        dict(c, boundary_checked=True) for i, c in enumerate(refined) if f"C{i}" in ids
    ]
