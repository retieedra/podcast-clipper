"""Read server-only settings on demand, so saving .env needs no restart."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT / ".env"
ALLOWED = {"OPENAI_API_KEY", "OPENAI_MODEL", "MOMENT_PORT", "WHISPER_MODEL"}


def settings():
    values = {}
    if ENV_FILE.is_file():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.removeprefix("export ").split("=", 1)
            key, value = key.strip(), value.strip()
            if key not in ALLOWED:
                continue
            if value.startswith(('"', "'")):
                if len(value) < 2 or value[-1] != value[0]:
                    raise RuntimeError("Check the quotes in your local .env file.")
                value = value[1:-1]
            else:
                value = value.split(" #", 1)[0].strip()
            values[key] = value
    for key in ALLOWED:
        if key in os.environ:
            values[key] = os.environ[key]
    return values


def model():
    return settings().get("OPENAI_MODEL") or "gpt-6.2-astra"


def whisper_model():
    return settings().get("WHISPER_MODEL") or "mlx-community/whisper-base-mlx"


def api_key():
    key = settings().get("OPENAI_API_KEY", "").strip()
    if not key or key in ("your_api_key_here", "paste_your_key_here"):
        raise RuntimeError(
            "Add OPENAI_API_KEY to podcast-clips-ui/.env, save it, then try again."
        )
    return key


def port():
    value = int(settings().get("MOMENT_PORT") or 4176)
    if not 1024 <= value <= 65535:
        raise RuntimeError("MOMENT_PORT must be between 1024 and 65535.")
    return value
