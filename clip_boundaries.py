"""Conservative textual boundary guards. These do not replace audio review."""

import re

VERSION = "four-lenses-statistic-context-v9"


def ends_sentence(text):
    text = text.strip().rstrip("\"'”’)]}")
    if not text or text.endswith(("...", "…")):
        return False
    if re.search(r"\b(?:Mr|Mrs|Ms|Dr|Prof|Sr|Jr|vs|etc|e\.g|i\.e)\.$", text, re.I):
        return False
    if re.search(r"\b[A-Z]\.$", text):
        return False
    return text.endswith((".", "?", "!"))


def mark_boundaries(rows):
    return [
        dict(
            r,
            safe_start=r.get(
                "safe_start",
                ends_sentence(rows[i - 1]["text"]) if i else r["start"] <= 0.5,
            ),
            safe_end=r.get("safe_end", ends_sentence(r["text"])),
        )
        for i, r in enumerate(rows)
    ]


def eligible_ranges(rows):
    return [
        f"S{i}-S{j}"
        for i, r in enumerate(rows)
        if r["safe_start"]
        for j in range(i, len(rows))
        if rows[j]["safe_end"] and 30 <= rows[j]["end"] - r["start"] <= 90
    ]
