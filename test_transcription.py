"""Regressions for dubbed audio, worker progress and unusable transcripts."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from media_source import original_audio_formats, audio_details
from transcribe import aligned_words, write_progress
import video_pipeline as pipeline


class TranscriptionTests(unittest.TestCase):
    def test_original_track_wins_over_a_higher_quality_dub(self):
        video = dict(format_id="137", acodec="none", vcodec="h264")
        dubbed = dict(
            format_id="140-0",
            acodec="aac",
            language="ar",
            format_note="Arabic, medium",
            language_preference=-1,
        )
        original = dict(
            format_id="140-19",
            acodec="aac",
            language="en-US",
            format_note="English original (default), medium",
            language_preference=10,
        )
        info = {"language": "ar", "formats": [video, dubbed, original]}
        self.assertEqual(original_audio_formats(info), [video, original])
        self.assertEqual(
            audio_details({"requested_formats": [video, original]})["language"], "en-US"
        )

    def test_single_unlabelled_audio_remains_supported(self):
        audio = dict(format_id="18", acodec="aac", vcodec="h264")
        self.assertEqual(original_audio_formats({"formats": [audio]}), [audio])
        self.assertEqual(
            original_audio_formats({"language": "en", "formats": [audio]}), [audio]
        )

    def test_ambiguous_languages_do_not_silently_pick_a_dub(self):
        formats = [
            dict(format_id=lang, acodec="aac", language=lang) for lang in ("en", "fr")
        ]
        with self.assertRaisesRegex(RuntimeError, "original audio track"):
            original_audio_formats({"formats": formats})

    def test_progress_file_is_atomic_and_contains_real_audio_position(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "progress.json"
            write_progress(path, phase="transcribing", completed=60, total=180)
            self.assertEqual(json.loads(path.read_text())["completed"], 60)
            self.assertFalse(path.with_suffix(".tmp").exists())

    def test_word_timestamps_and_punctuation_are_preserved(self):
        result = {
            "segments": [
                {
                    "words": [
                        {"word": " Hello", "start": 1, "end": 1.4},
                        {"word": " there.", "start": 1.4, "end": 2},
                    ]
                }
            ]
        }
        self.assertEqual(
            aligned_words(result)[-1], {"text": "there.", "start": 1.4, "end": 2}
        )

    def test_boundary_failure_is_not_a_successful_empty_session(self):
        rows = [{"start": i, "end": i + 1, "text": "unpunctuated"} for i in range(100)]
        with self.assertRaisesRegex(RuntimeError, "sentence boundaries"):
            pipeline.choose(
                {}, rows, lambda *args, **kwargs: self.fail("Model should not run")
            )

    def test_subprocess_heartbeat_and_cancellation(self):
        job = {"cancelled": False}

        def cancel_on_tick():
            job["cancelled"] = True

        with self.assertRaises(pipeline.Cancelled):
            pipeline.command(
                job,
                [sys.executable, "-c", "import time; time.sleep(10)"],
                on_tick=cancel_on_tick,
            )

    def test_only_compact_transcription_discards_the_generated_wav(self):
        for compact in (False, True):
            with self.subTest(
                compact=compact
            ), tempfile.TemporaryDirectory() as directory, patch.object(
                pipeline, "DATA", Path(directory)
            ), patch.object(
                pipeline, "JOBS", {}
            ), patch.object(
                pipeline, "compact_mode", return_value=compact
            ):
                job = pipeline.create("video", "Test")
                folder = Path(directory) / job["id"]
                wav = folder / "audio.wav"
                wav.write_bytes(b"temporary")
                source = folder / "source.mp4"
                source.write_bytes(b"source")
                rows = [{"start": 0, "end": 1, "text": "Hello."}]
                with patch.object(
                    pipeline, "command", side_effect=["", json.dumps(rows)]
                ):
                    self.assertEqual(
                        pipeline.transcribe(job, source)[0]["text"], "Hello."
                    )
                self.assertEqual(wav.exists(), not compact)
                self.assertEqual(source.read_bytes(), b"source")

    def test_worker_lock_released_after_failure(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            pipeline, "DATA", Path(directory)
        ), patch.object(pipeline, "JOBS", {}):
            job = pipeline.create("video", "Test")
            with patch.object(
                pipeline, "command", side_effect=["", RuntimeError("worker failed")]
            ):
                with self.assertRaisesRegex(RuntimeError, "worker failed"):
                    pipeline.transcribe(job, "source.mp4")
            self.assertFalse(pipeline.TRANSCRIPTION_LOCK.locked())


if __name__ == "__main__":
    unittest.main()
