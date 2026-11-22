"""Server-side OpenAI Responses calls. No keys or raw remote errors reach clients."""

import json
import requests
import local_config

ENDPOINT = "https://api.openai.com/v1/responses"


def generate(prompt, transcript, ranges):
    key = local_config.api_key()
    if not ranges:
        return []
    schema = {
        "type": "object",
        "properties": {
            "clips": {
                "type": "array",
                "maxItems": 3,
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
        if not isinstance(clips, list) or len(clips) > 3:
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
        return clips
    except (ValueError, KeyError, TypeError, AttributeError):
        raise RuntimeError(
            "OpenAI returned an invalid selection. No clips were exported."
        ) from None
