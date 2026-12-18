import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import project_library as library
import video_pipeline as pipeline


class ProjectLibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data = self.root / ".data/jobs"
        self.data.mkdir(parents=True)
        for name, value in (
            ("ROOT", self.root),
            ("DATA", self.data),
            ("JOBS", {}),
            ("WORKERS", {}),
        ):
            patcher = patch.object(pipeline, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def project(self, kind="video"):
        job = pipeline.create(
            kind,
            "Episode",
            (
                "https://www.youtube.com/watch?v=T8o96yHj0WU"
                if kind == "youtube"
                else None
            ),
        )
        base = self.data / job["id"]
        (base / "source.mp4").write_bytes(b"original video")
        (base / "transcript.json").write_text(
            json.dumps([{"start": 0, "end": 40, "text": "A complete thought."}])
        )
        (base / "clip-1.mp4").write_bytes(b"clip")
        pipeline.update(
            job,
            status="complete",
            audio_track={"language": "en"},
            clips=[{"video": f'/media/{job["id"]}/clip-1.mp4'}],
        )
        return job

    def test_compact_input_is_not_reused_as_a_full_quality_download(self):
        job = self.project("youtube")
        pipeline.update(job, compact_download=True)
        with patch.object(pipeline, "compact_mode", return_value=False):
            self.assertIsNone(pipeline.find_existing(job["url"]))
        with patch.object(pipeline, "compact_mode", return_value=True):
            self.assertEqual(pipeline.find_existing(job["url"])["id"], job["id"])
        with patch.object(pipeline, "start"):
            fork = library.retry(job["id"], "different clips", None)
            self.assertTrue(fork["compact_download"])

    def test_library_recovers_all_projects_from_disk_without_browser_history(self):
        jobs = [self.project() for _ in range(12)]
        pipeline.JOBS.clear()
        found = library.list_projects()
        self.assertEqual({j["id"] for j in found}, {j["id"] for j in jobs})
        self.assertTrue(all(j["clips"][0]["available"] for j in found))

    def test_hiding_persists_and_does_not_remove_files_or_break_worker_updates(self):
        job = self.project()
        library.set_hidden(job["id"], True)
        pipeline.update(job, message="Still here")
        pipeline.JOBS.clear()
        self.assertTrue(library.list_projects()[0]["hidden"])
        self.assertTrue((self.data / job["id"] / "clip-1.mp4").exists())
        library.set_hidden(job["id"], False)
        self.assertFalse(library.list_projects()[0]["hidden"])

    def test_missing_clip_is_reported_and_reselection_remains_available(self):
        job = self.project()
        (self.data / job["id"] / "clip-1.mp4").unlink()
        item = library.describe(job)
        self.assertFalse(item["clips"][0]["available"])
        self.assertTrue(item["can_retry"])

    def test_versioned_clip_urls_still_resolve_to_existing_files(self):
        job = self.project("youtube")
        job["clips"][0]["video"] += "?v=7"
        pipeline.update(job, clips=job["clips"])
        self.assertTrue(library.describe(job)["clips"][0]["available"])
        self.assertEqual(pipeline.find_existing(job["url"])["id"], job["id"])

    def test_finder_changes_are_reflected_without_restarting_server(self):
        job = self.project()
        clip = self.data / job["id"] / "clip-1.mp4"
        moved = self.root / "moved-clip.mp4"
        clip.rename(moved)
        self.assertFalse(library.describe(pipeline.get(job["id"]))["clips"][0]["available"])
        moved.rename(clip)
        self.assertTrue(library.describe(pipeline.get(job["id"]))["clips"][0]["available"])
        (self.data / job["id"]).rename(self.root / "moved-project")
        self.assertEqual(library.list_projects(), [])
        with self.assertRaises(ValueError):
            library.describe(pipeline.get(job["id"]))

    def test_project_size_includes_nested_working_files(self):
        job = self.project()
        before = library.describe(job)["storage_bytes"]
        revisions = self.data / job["id"] / "revisions"
        revisions.mkdir()
        (revisions / "saved.mp4").write_bytes(b"another version")
        self.assertEqual(library.describe(job)["storage_bytes"] - before, len(b"another version"))

    def test_delete_removes_only_selected_project(self):
        job, other = self.project(), self.project()
        original = self.root / "original.mp4"
        original.write_bytes(b"untouched")
        cache = self.root / ".data/youtube-cache"
        cache.mkdir()
        (cache / "shared.mp4").write_bytes(b"shared")
        library.delete_project(job["id"])
        self.assertFalse((self.data / job["id"]).exists())
        self.assertTrue((self.data / other["id"]).exists())
        self.assertEqual(original.read_bytes(), b"untouched")
        self.assertEqual((cache / "shared.mp4").read_bytes(), b"shared")

    def test_delete_waits_for_cancelled_worker_to_exit(self):
        job = self.project()
        pipeline.update(job, status="cancelled")
        pipeline.WORKERS[job["id"]] = object()
        with self.assertRaises(ValueError):
            library.delete_project(job["id"])
        pipeline.WORKERS.clear()
        library.delete_project(job["id"])

    def test_retry_reuses_inputs_for_both_sources_and_survives_original_deletion(self):
        for kind in ("video", "youtube"):
            with self.subTest(kind=kind):
                prior = self.project(kind)
                with patch.object(pipeline, "start") as start:
                    job = library.retry(prior["id"], "New angle", object())
                source = start.call_args.args[2]
                self.assertEqual(job["focus"], "New angle")
                self.assertEqual(job["transcript_from"], job["id"])
                library.delete_project(prior["id"])
                self.assertEqual(source.read_bytes(), b"original video")
                with patch.object(pipeline, "download") as download, patch.object(
                    pipeline, "transcribe"
                ) as transcribe, patch.object(
                    pipeline, "choose", return_value=[]
                ), patch(
                    "local_config.api_key", return_value="test"
                ):
                    pipeline.run(job, object(), source)
                    download.assert_not_called()
                    transcribe.assert_not_called()
                self.assertEqual(job["status"], "complete")

    def test_retry_recovers_youtube_source_from_shared_cache(self):
        job = self.project("youtube")
        source = self.data / job["id"] / "source.mp4"
        cache = self.root / ".data/youtube-cache"
        cache.mkdir()
        target = cache / f"T8o96yHj0WU-{pipeline.CACHE_VERSION}.mp4"
        source.rename(target)
        self.assertTrue(library.reusable(job))
        with patch.object(pipeline, "start") as start:
            library.retry(job["id"], "Advice", object())
        target.unlink()
        self.assertEqual(start.call_args.args[2].read_bytes(), b"original video")

    def test_retry_rejects_missing_or_outdated_inputs_without_creating_a_job(self):
        job = self.project()
        pipeline.update(job, pipeline_version="old")
        with self.assertRaises(ValueError):
            library.retry(job["id"], "Advice", object())
        self.assertEqual(len(list(self.data.iterdir())), 1)

    def test_reveal_accepts_only_existing_project_files(self):
        job = self.project()
        with patch("project_library.subprocess.run") as run:
            library.reveal(job["id"], "clip-1.mp4")
            self.assertEqual(
                run.call_args.args[0],
                ["/usr/bin/open", "-R", str(self.data / job["id"] / "clip-1.mp4")],
            )
            for clip in ("../../original.mp4", "source.mp4", "clip-2.mp4"):
                with self.assertRaises(ValueError):
                    library.reveal(job["id"], clip)
        with self.assertRaises(ValueError):
            library.folder("../outside")


if __name__ == "__main__":
    unittest.main()
