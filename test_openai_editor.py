import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import requests
import local_config
import openai_editor
import server
import video_pipeline as pipeline
from clip_boundaries import ends_sentence, mark_boundaries, eligible_ranges


class OpenAITests(unittest.TestCase):
    def response(self, clips=None, status="completed"):
        data = {
            "status": status,
            "output": [
                {
                    "type": "message",
                    "content": [
                        {
                            "type": "output_text",
                            "text": json.dumps({"clips": clips or []}),
                        }
                    ],
                }
            ],
        }
        return SimpleNamespace(status_code=200, json=lambda: data)

    def test_env_reload_without_executing_file_contents(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(
            os.environ, {}, clear=True
        ), patch.object(local_config, "ENV_FILE", Path(d) / ".env"):
            local_config.ENV_FILE.write_text("OPENAI_API_KEY=\n")
            with self.assertRaisesRegex(RuntimeError, "Add OPENAI_API_KEY"):
                local_config.api_key()
            local_config.ENV_FILE.write_text(
                'OPENAI_API_KEY="test-one"\nOPENAI_MODEL=test-model\n'
            )
            self.assertEqual(local_config.api_key(), "test-one")
            local_config.ENV_FILE.write_text("OPENAI_API_KEY=test-two\n")
            self.assertEqual(local_config.api_key(), "test-two")
            with patch.dict(os.environ, {"OPENAI_API_KEY": "env-wins"}):
                self.assertEqual(local_config.api_key(), "env-wins")

    def test_response_request_and_validation(self):
        clip = {"range": "S0-S2", "title": "A choice", "payoff": "A consequence"}
        with patch("local_config.api_key", return_value="secret-test"), patch(
            "local_config.model", return_value="test-model"
        ), patch(
            "openai_editor.requests.post", return_value=self.response([clip])
        ) as post:
            self.assertEqual(
                openai_editor.generate("instructions", "transcript", ["S0-S2"]), [clip]
            )
            args = post.call_args.kwargs
            self.assertEqual(args["headers"]["Authorization"], "Bearer secret-test")
            self.assertFalse(args["json"]["store"])
            self.assertTrue(args["json"]["text"]["format"]["strict"])
            self.assertNotIn("secret-test", json.dumps(args["json"]))
            self.assertFalse(args["allow_redirects"])
            post.return_value = self.response([dict(clip, range="S9-S999")])
            with self.assertRaisesRegex(RuntimeError, "invalid selection"):
                openai_editor.generate("x", "y", ["S0-S2"])
            post.return_value = self.response(status="incomplete")
            with self.assertRaisesRegex(RuntimeError, "did not finish"):
                openai_editor.generate("x", "y", ["S0-S2"])
            post.return_value = SimpleNamespace(
                status_code=200,
                json=lambda: {
                    "status": "completed",
                    "output": [{"type": "message", "content": [{"type": "refusal"}]}],
                },
            )
            with self.assertRaisesRegex(RuntimeError, "declined"):
                openai_editor.generate("x", "y", ["S0-S2"])

    def test_remote_errors_never_expose_key_or_body(self):
        with patch("local_config.api_key", return_value="secret-test"), patch(
            "openai_editor.requests.post",
            return_value=SimpleNamespace(status_code=401, text="secret-test"),
        ):
            with self.assertRaises(RuntimeError) as error:
                openai_editor.generate("x", "y", ["S0-S1"])
            self.assertNotIn("secret-test", str(error.exception))
        with patch("local_config.api_key", return_value="test"), patch(
            "openai_editor.requests.post", side_effect=requests.Timeout("secret-test")
        ):
            with self.assertRaises(RuntimeError) as error:
                openai_editor.generate("x", "y", ["S0-S1"])
            self.assertNotIn("secret-test", str(error.exception))

    def test_missing_key_never_calls_network(self):
        with patch(
            "local_config.api_key", side_effect=RuntimeError("Missing key")
        ), patch("openai_editor.requests.post") as post:
            with self.assertRaises(RuntimeError):
                openai_editor.generate("x", "y", ["S0-S1"])
            post.assert_not_called()

    def test_five_clip_editorial_schema_and_metadata_validation(self):
        clips = [
            dict(
                range=f"C{i}",
                title="An idea",
                payoff="A payoff",
                format="question_answer",
                angle="unexpected",
            )
            for i in range(5)
        ]
        with patch("local_config.api_key", return_value="test"), patch(
            "openai_editor.requests.post", return_value=self.response(clips)
        ) as post:
            result = openai_editor.generate(
                "rules",
                "source",
                [f"C{i}" for i in range(5)],
                max_clips=5,
                editorial=True,
            )
            self.assertEqual(len(result), 5)
            schema = post.call_args.kwargs["json"]["text"]["format"]["schema"]
            self.assertEqual(schema["properties"]["clips"]["maxItems"], 5)
            clips[0]["format"] = "invented"
            post.return_value = self.response(clips)
            with self.assertRaisesRegex(RuntimeError, "invalid selection"):
                openai_editor.generate(
                    "rules",
                    "source",
                    [f"C{i}" for i in range(5)],
                    max_clips=5,
                    editorial=True,
                )

    def test_incomplete_end_and_mid_sentence_start_are_ineligible(self):
        rows = [
            {"start": 0, "end": 15, "text": "We decided to"},
            {"start": 15, "end": 32, "text": "stop the campaign."},
            {
                "start": 32,
                "end": 65,
                "text": "Before the tactics, I kind of want to make the",
            },
        ]
        choices = eligible_ranges(mark_boundaries(rows))
        self.assertEqual(choices, ["S0-S1"])
        for text in ["Dr.", "Wait...", "I kind of want to make the"]:
            self.assertFalse(ends_sentence(text))

    def test_window_does_not_invent_start_or_lose_following_context(self):
        rows = [
            {
                "start": i * 15,
                "end": i * 15 + 10,
                "text": ("continued" if i == 5 else "A full sentence."),
            }
            for i in range(40)
        ]
        grouped = pipeline.group_cues(rows)
        following = next(g for g in grouped if g["start"] == 90)
        self.assertFalse(following["safe_start"])
        self.assertFalse(mark_boundaries([following])[0]["safe_start"])
        self.assertTrue(grouped[23]["context_after"])

    def test_semantic_review_can_reject_well_punctuated_clip(self):
        rows = [
            {
                "start": 0,
                "end": 40,
                "text": "This doubled sales.",
                "context_after": "But only for returning customers.",
            }
        ]
        with patch("local_config.api_key", return_value="test"), patch(
            "clip_selection.generate",
            side_effect=[
                [{"range": "S0-S0", "title": "Sales", "payoff": "Sales doubled"}],
                [],
            ],
        ) as model:
            self.assertEqual(server.select(rows), {"clips": []})
            self.assertIn("only for returning customers", model.call_args.args[1])

    def test_old_exports_not_reused(self):
        with tempfile.TemporaryDirectory() as d, patch.object(
            pipeline, "DATA", Path(d)
        ), patch.object(pipeline, "JOBS", {}):
            job = pipeline.create("youtube", "Episode", "https://youtu.be/T8o96yHj0WU")
            file = Path(d) / job["id"] / "clip-1.mp4"
            file.write_bytes(b"video")
            pipeline.update(
                job,
                status="complete",
                clips=[{"video": f"/media/{job['id']}/clip-1.mp4"}],
                pipeline_version="old",
            )
            self.assertIsNone(pipeline.find_existing(job["url"]))

    def test_unchecked_clip_never_exported(self):
        with patch("video_pipeline.command") as command:
            with self.assertRaisesRegex(RuntimeError, "boundaries"):
                pipeline.render({}, "source", [{"start": 0, "end": 40}])
            command.assert_not_called()


if __name__ == "__main__":
    unittest.main()
