"""Server-side OpenAI Responses calls. No keys or raw remote errors reach clients."""

import json
from pathlib import Path
import requests
import local_config

ENDPOINT = "https://api.openai.com/v1/responses"


def editorial_prompt(name):
    folder = Path(__file__).resolve().parent / "prompts"
    return (
        (folder / name).read_text()
        + "\n\n"
        + (folder / "clip-story-structure-v1.txt").read_text()
        + "\n\n"
        + (folder / "clip-context-decision-v1.txt").read_text()
    )


def generate(prompt, transcript, ranges, *, max_clips=3, editorial=False):
    if not 1 <= max_clips <= 5:
        raise ValueError("Request between one and five clips.")
    key = local_config.api_key()
    if not ranges:
        return []
    schema = {
        "type": "object",
        "properties": {
            "clips": {
                "type": "array",
                "maxItems": max_clips,
                "items": {
                    "type": "object",
                    "properties": {
                        "range": {"type": "string", "enum": ranges},
                        "title": {"type": "string"},
                        "payoff": {"type": "string"},
                    },
                    "required": ["range", "title", "payoff"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["clips"],
        "additionalProperties": False,
    }
    if editorial:
        item = schema["properties"]["clips"]["items"]
        item["properties"].update(
            {
                "format": {"type": "string", "enum": ["question_answer", "answer"]},
                "angle": {
                    "type": "string",
                    "enum": ["unexpected", "practical", "explanation"],
                },
            }
        )
        item["required"].extend(["format", "angle"])
    payload = {
        "model": local_config.model(),
        "instructions": prompt,
        "input": transcript,
        "store": False,
        "max_output_tokens": 6000,
        "text": {
            "format": {
                "type": "json_schema",
                "name": "clip_selection",
                "strict": True,
                "schema": schema,
            }
        },
    }
    try:
        response = requests.post(
            ENDPOINT,
            headers={"Authorization": "Bearer " + key},
            json=payload,
            timeout=(10, 180),
            allow_redirects=False,
        )
    except requests.RequestException:
        raise RuntimeError(
            "Could not reach OpenAI. Check your connection and try again."
        ) from None
    if response.status_code != 200:
        errors = {
            401: "OpenAI rejected the key. Check OPENAI_API_KEY in .env.",
            403: "This OpenAI project cannot access the requested model.",
            404: "OpenAI could not find that model. Check OPENAI_MODEL in .env.",
            429: "OpenAI rate or billing limit reached. Check your API billing or try later.",
        }
        raise RuntimeError(
            errors.get(
                response.status_code,
                "OpenAI could not complete the request. Check the model setting or try again.",
            )
        )
    try:
        result = response.json()
        if result.get("status") != "completed":
            raise RuntimeError(
                "OpenAI did not finish selecting clips. Try again with a shorter excerpt."
            )
        contents = [
            c
            for item in result.get("output", [])
            if item.get("type") == "message"
            for c in item.get("content", [])
        ]
        if any(c.get("type") == "refusal" for c in contents):
            raise RuntimeError(
                "OpenAI declined this selection. Try a different excerpt."
            )
        text = "".join(
            c.get("text", "") for c in contents if c.get("type") == "output_text"
        )
        clips = json.loads(text)["clips"]
        if not isinstance(clips, list) or len(clips) > max_clips:
            raise ValueError()
        for clip in clips:
            if (
                not isinstance(clip, dict)
                or clip.get("range") not in ranges
                or any(
                    not isinstance(clip.get(k), str) or not clip[k].strip()
                    for k in ("title", "payoff")
                )
            ):
                raise ValueError()
            if editorial and (
                clip.get("format") not in ("question_answer", "answer")
                or clip.get("angle") not in ("unexpected", "practical", "explanation")
            ):
                raise ValueError()
        return clips
    except (ValueError, KeyError, TypeError, AttributeError):
        raise RuntimeError(
            "OpenAI returned an invalid selection. No clips were exported."
        ) from None
