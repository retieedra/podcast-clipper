import unittest
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
import video_pipeline as pipeline

from editorial_refinement import diverse_set, padded_times, refine_clips, sentences


class EditorialTests(unittest.TestCase):
    def test_export_trims_sound_after_pause_only_in_padding(self):
        clip = dict(start=12, speech_end=50, end=50.49)
        log = "lavfi.silence_start=0.2\nlavfi.silence_end=0.443152\n"
        with patch.object(pipeline, "command", return_value=log), patch.object(
            pipeline, "ffmpeg", return_value="ffmpeg"
        ):
            result = pipeline.trim_tail_padding({}, "sample.mp4", clip)
            self.assertEqual(result["end"], 50.393)
            self.assertEqual(clip["end"], 50.49)
            short = dict(clip, start=20.48)
            self.assertEqual(pipeline.trim_tail_padding({}, "a", short), short)

    def test_quiet_or_unknown_tail_keeps_original_cut(self):
        clip = dict(start=10, speech_end=50, end=50.5)
        with patch.object(
            pipeline, "command", side_effect=["lavfi.silence_start=0.2", RuntimeError()]
        ), patch.object(pipeline, "ffmpeg", return_value="ffmpeg"):
            for _ in range(2):
                self.assertEqual(pipeline.trim_tail_padding({}, "a", clip), clip)
            with self.assertRaises(pipeline.Cancelled):
                with patch.object(pipeline, "command", side_effect=pipeline.Cancelled):
                    pipeline.trim_tail_padding({}, "a", clip)

    def test_rejected_final_clip_is_replaced_from_saved_candidates(self):
        pool = [
            dict(
                self.candidate(i * 100, 35 if i == 0 else 65),
                speech_start=i * 100,
                speech_end=i * 100 + (35 if i == 0 else 65),
                discovery_version=pipeline.VERSION,
            )
            for i in range(6)
        ]
        with tempfile.TemporaryDirectory() as folder, patch.object(
            pipeline, "DATA", Path(folder)
        ), patch.object(pipeline, "JOBS", {}):
            prior = Path(folder) / "prior"
            prior.mkdir()
            (prior / "candidates.json").write_text(json.dumps(pool))
            job = pipeline.create("video", "Example")
            job["candidates_from"] = "prior"
            ranks = [
                {"range": f"C{i}", "title": "An idea", "payoff": "A point"}
                for i in range(5)
            ]
            with patch("video_pipeline.generate", return_value=ranks), patch(
                "video_pipeline.refine_clips", side_effect=[pool[:4], [pool[5]]]
            ) as refine:
                result = pipeline.choose(job, [], None)
            self.assertEqual(len(result), 5)
            self.assertEqual(result[-1]["start"], 500)
            self.assertEqual(refine.call_count, 2)

    def candidate(self, start, duration=70, **extra):
        return dict(
            start=start,
            end=start + duration,
            title="A complete point",
            reason="A payoff",
            quote="A complete explanation.",
            format="answer",
            angle="practical",
            **extra,
        )

    def test_collection_preserves_length_and_angle_without_question_quota(self):
        long = [self.candidate(i * 100) for i in range(5)]
        short = self.candidate(600, 35)
        question = dict(self.candidate(700), format="question_answer")
        unexpected = dict(self.candidate(800), angle="unexpected")
        result = diverse_set(long, [*long, short, question, unexpected])
        self.assertEqual(len(result), 5)
        self.assertIn(short, result)
        self.assertNotIn(question, result)
        self.assertIn(unexpected, result)
        self.assertEqual(sum(c["end"] - c["start"] <= 45 for c in result), 1)

    def test_variety_never_duplicates_overlapping_ranges(self):
        first = self.candidate(0, 35)
        overlapping = dict(self.candidate(10), format="question_answer")
        result = diverse_set([first, overlapping], [first, overlapping])
        self.assertEqual(result, [first])

    def test_sentence_precision_retains_short_closing_line(self):
        words = [
            {"start": 0, "end": 40, "text": "An analogy."},
            {"start": 40.5, "end": 43, "text": "So the same applies to AI."},
        ]
        self.assertEqual(len(sentences(words)), 2)
        original = self.candidate(0, 40)
        corrected = {
            "range": "S0-S1",
            "title": "Analogy and conclusion",
            "payoff": "A lesson",
            "format": "answer",
            "angle": "practical",
        }
        with patch(
            "editorial_refinement.generate",
            side_effect=[
                [corrected],
                [
                    {
                        "range": "C0",
                        "title": "Analogy and conclusion",
                        "payoff": "A lesson",
                    }
                ],
            ],
        ) as model:
            result = refine_clips(words, [original])
        self.assertEqual(result[0]["speech_end"], 43)
        self.assertTrue(result[0]["quote"].endswith("So the same applies to AI."))
        self.assertTrue(result[0]["boundary_checked"])
        self.assertEqual(model.call_args.kwargs["max_clips"], 5)

    def test_padding_does_not_include_the_next_speaker(self):
        words = [
            {"start": 1, "end": 2, "text": "Before."},
            {"start": 3, "end": 40, "text": "Answer."},
            {"start": 40.1, "end": 41, "text": "Next question?"},
        ]
        start, end = padded_times(words, 3, 40)
        self.assertGreater(start, 2)
        self.assertLess(end, 40.1)
        self.assertGreater(end, 40)

    def test_padding_leaves_half_second_after_complete_speech(self):
        words = [
            {"start": 3, "end": 40, "text": "Answer."},
            {"start": 40.8, "end": 42, "text": "Next question?"},
        ]
        self.assertEqual(padded_times(words, 3, 40)[1], 40.5)
        words[1]["start"] = 40.42
        self.assertEqual(padded_times(words, 3, 40)[1], 40.37)
        words[1]["start"] = 40.03
        self.assertEqual(padded_times(words, 3, 40)[1], 40)

    def test_padding_respects_ninety_second_limit(self):
        words = [{"start": 3, "end": 92.9, "text": "Answer."}]
        start, end = padded_times(words, 3, 92.9)
        self.assertLessEqual(end - start, 90)
        self.assertGreaterEqual(end, 92.9)

    def test_final_review_can_reject_unfinished_thought(self):
        words = [{"start": 0, "end": 40, "text": "A sentence."}]
        choice = {
            "range": "S0-S0",
            "title": "A sentence",
            "payoff": "A point",
            "format": "answer",
            "angle": "explanation",
        }
        with patch("editorial_refinement.generate", side_effect=[[choice], []]):
            self.assertEqual(refine_clips(words, [self.candidate(0, 40)]), [])


if __name__ == "__main__":
    unittest.main()
