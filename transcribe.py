"""Local Whisper worker. Writes final word JSON to stdout and progress to a file."""

import argparse
from contextlib import redirect_stdout
import importlib
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import wave

import local_config


def write_progress(path, **fields):
    if path:
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(fields))
        temporary.replace(path)


def aligned_words(result):
    words = [
        {"start": word["start"], "end": word["end"], "text": word["word"].strip()}
        for segment in result["segments"]
        for word in segment.get("words", [])
        if word["word"].strip() and word["end"] > word["start"]
    ]
    if not words:
        raise RuntimeError(
            "Whisper could not align any speech. Try a clearer recording."
        )
    return words


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("--progress", type=Path)
    parser.add_argument("--language")
    args = parser.parse_args()

    os.environ["PATH"] = (
        str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")
    )
    os.environ["HF_HOME"] = str(Path(__file__).resolve().parent / ".data/models")
    write_progress(args.progress, phase="loading", completed=0)

    import numpy as np
    from tqdm import tqdm

    whisper = importlib.import_module("mlx_whisper.transcribe")

    # Adapt frame progress without editing the installed package. Whisper advances
    # after decoding each audio window, so this reports work rather than a timer.
    class TranscriptProgress(tqdm):
        def update(self, count=1):
            super().update(count)
            write_progress(
                args.progress,
                phase="transcribing",
                completed=self.n / 100,
                total=self.total / 100,
            )

    whisper.tqdm = SimpleNamespace(tqdm=TranscriptProgress)
    with wave.open(str(args.audio), "rb") as audio_file:
        if (
            audio_file.getframerate(),
            audio_file.getnchannels(),
            audio_file.getsampwidth(),
        ) != (16000, 1, 2):
            raise ValueError("Transcription expects 16 kHz mono PCM audio.")
        audio = (
            np.frombuffer(
                audio_file.readframes(audio_file.getnframes()), dtype=np.int16
            ).astype(np.float32)
            / 32768.0
        )

    with redirect_stdout(sys.stderr):
        result = whisper.transcribe(
            audio,
            path_or_hf_repo=local_config.whisper_model(),
            language=args.language,
            verbose=False,
            word_timestamps=True,
        )
    words = aligned_words(result)
    write_progress(
        args.progress,
        phase="complete",
        completed=len(audio) / 16000,
        total=len(audio) / 16000,
        language=result.get("language"),
    )
    print(json.dumps(words, ensure_ascii=False))


if __name__ == "__main__":
    main()
