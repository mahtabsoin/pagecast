import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from shutil import copyfile

from poll_feed import poll
from produce import ROOT, build, prepare
from release import build as release


class ProductionTest(unittest.TestCase):
    def test_transcript_to_draft_to_approved_feed(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            folder = Path(tmp)
            transcript = folder / "transcript.txt"
            transcript.write_text("09:22 Guest: The billboard went to another customer.", encoding="utf-8")
            args = SimpleNamespace(link="https://example.org/episode", out=folder / "intake",
                                   transcript=transcript, title="Example")
            job, status = prepare(args)
            self.assertEqual(status, "ready_for_editor")
            self.assertTrue((job / "production.md").exists())
            fixture = ROOT / "examples" / "vanta"
            copyfile(fixture / "edition.json", job / "edition.json")
            copyfile(fixture / "assets" / "highway-101.jpg", job / "assets" / "highway-101.jpg")
            rows = [
                {"time": "09:22", "description": "The billboard", "destination": "main", "page": 1},
                {"time": "46:31", "description": "The ad", "destination": "main", "page": 2},
            ]
            (job / "coverage.json").write_text(json.dumps(rows), encoding="utf-8")
            (job / "review.md").write_text("Fixture for pipeline verification.", encoding="utf-8")
            draft = build(job)
            entry = {"html": "draft/reader.html", "pdf": "draft/edition.pdf", "title": "Example",
                     "source": args.link, "date": "2026-03-31", "slug": "example", "approved": True}
            manifest = job / "release.json"
            manifest.write_text(json.dumps({"editions": [entry]}), encoding="utf-8")
            snapshot = release(manifest, folder / "site", "https://example.org/pagecast/")
            self.assertIn("editions/example", (snapshot / "feed.xml").read_text(encoding="utf-8"))
            transcript_path = next(job.glob("transcript-*.txt"))
            transcript_path.write_text("changed input", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "transcript changed"):
                build(job)

    def test_metadata_poll_remembers_seen_episodes(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            folder = Path(tmp)
            feed = folder / "feed.xml"
            feed.write_text("""<rss><channel><title>Example</title><item><title>First</title>
                <guid>1</guid></item><item><title>Second</title><guid>2</guid></item></channel></rss>""",
                            encoding="utf-8")
            queue = folder / "queue"
            self.assertEqual(len(poll(str(feed), queue, 1, metadata_only=True)), 1)
            self.assertEqual(len(poll(str(feed), queue, 1, metadata_only=True)), 1)
            self.assertEqual(poll(str(feed), queue, 1, metadata_only=True), [])
            self.assertEqual(len(list(queue.glob("*/source.json"))), 2)
