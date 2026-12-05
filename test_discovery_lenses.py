"""Exercise multi-pass discovery without making paid model calls."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import clip_selection
import video_pipeline as pipeline
from discovery_lenses import LENSES


def candidate(start, reason="One developed idea"):
    return dict(
        start=start,
        end=start + 40,
        title="An idea",
        reason=reason,
        quote="The explanation.",
        format="answer",
        angle="explanation",
    )


class DiscoveryTests(unittest.TestCase):
    def test_four_passes_keep_focus_merge_duplicates_and_record_provenance(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
            pipeline, "DATA", Path(folder)
        ), patch.object(pipeline, "JOBS", {}), patch.object(
            pipeline,
            "windows",
            return_value=[
                pipeline.mark_boundaries([{"start": 0, "end": 40, "text": "A point."}])
            ],
        ):
            job = pipeline.create("video", "Example", focus="Customer choices")
            calls = []

            def select(rows, **kwargs):
                calls.append(kwargs)
                lens = kwargs["lens"]
                starts = {
                    "coherent": 0,
                    "contrarian": 0,
                    "surprising": 100,
                    "statistic": 200,
                }
                return {"clips": [candidate(starts[lens], lens)]}

            result = pipeline.discover_candidates(job, [], select)
            self.assertEqual([c["lens"] for c in calls], list(LENSES))
            self.assertTrue(
                all(c["focus"] == "Customer choices" and not c["review"] for c in calls)
            )
            self.assertEqual(len(result), 3)
            self.assertEqual(result[2]["discovery_lenses"], ["statistic"])
            self.assertEqual(result[0]["discovery_lenses"], ["coherent", "contrarian"])
            self.assertEqual(result[0]["discovery_reasons"]["contrarian"], "contrarian")
            diagnostics = json.loads(
                (Path(folder) / job["id"] / "selection-diagnostics.json").read_text()
            )
            self.assertEqual(len(diagnostics["passes"]), 4)
            self.assertEqual(diagnostics["accepted_per_section"], [4])

    def test_cancellation_prevents_the_next_lens_call(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
            pipeline, "DATA", Path(folder)
        ), patch.object(pipeline, "JOBS", {}), patch.object(
            pipeline,
            "windows",
            return_value=[
                pipeline.mark_boundaries([{"start": 0, "end": 40, "text": "A point."}])
            ],
        ):
            job = pipeline.create("video", "Example")
            calls = []

            def select(*args, **kwargs):
                calls.append(kwargs["lens"])
                job["cancelled"] = True
                return {"clips": []}

            with self.assertRaises(pipeline.Cancelled):
                pipeline.discover_candidates(job, [], select)
            self.assertEqual(calls, ["coherent"])
            self.assertFalse(pipeline.MODEL_LOCK.locked())

    def test_old_candidates_are_rediscovered_from_reused_transcript(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
            pipeline, "DATA", Path(folder)
        ), patch.object(pipeline, "JOBS", {}):
            prior = Path(folder) / "prior"
            prior.mkdir()
            (prior / "candidates.json").write_text(json.dumps([candidate(0)]))
            job = pipeline.create("video", "Example")
            job["candidates_from"] = "prior"
            rows, selector = ["saved transcript"], object()
            with patch.object(
                pipeline, "discover_candidates", return_value=[]
            ) as discover:
                self.assertEqual(pipeline.choose(job, rows, selector), [])
            discover.assert_called_once_with(job, rows, selector)

    def test_each_lens_reaches_the_model_with_bounded_output_and_shared_context(self):
        rows = [{"start": 0, "end": 40, "text": "A complete point."}]
        prompts = []
        with patch("local_config.api_key", return_value="test"), patch(
            "clip_selection.generate", return_value=[]
        ) as generate:
            for lens in LENSES:
                clip_selection.select(rows, lens=lens, review=False)
                args, kwargs = generate.call_args
                prompts.append(args[0])
                self.assertEqual(kwargs["max_clips"], 2)
                self.assertTrue(kwargs["editorial"])
                self.assertIn("SHARED CONTEXT DECISION PATH", args[0])
                self.assertEqual(args[2], ["S0-S0"])
        self.assertEqual(len(set(prompts)), 4)

    def test_unknown_lens_is_rejected_before_any_api_call(self):
        with patch("clip_selection.generate") as generate:
            with self.assertRaisesRegex(ValueError, "Unknown discovery lens"):
                clip_selection.select([], lens="invented")
            generate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
