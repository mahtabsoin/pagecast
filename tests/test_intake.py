import json
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import intake


class IntakeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.feed = self.root / "feed.xml"
        self.out = self.root / "out"
        self.transcript = self.root / "first.txt"
        self.transcript.write_text("[00:00] Test.", encoding="utf-8")
        self.feed.write_text("""<rss version="2.0" xmlns:podcast="https://podcastindex.org/namespace/1.0">
        <channel><title>Test</title><link>https://example.org/show</link>
        <item><guid>one</guid><title>First</title><link>one.html</link>
        <pubDate>Tue, 01 Oct 2024 18:00:00 GMT</pubDate><podcast:transcript url="first.txt" type="text/plain" language="en"/>
        <enclosure url="one.mp3" type="audio/mpeg"/></item>
        <item><guid>two</guid><title>Second</title><pubDate>Tue, 08 Oct 2024 18:00:00 GMT</pubDate>
        <enclosure url="two.mp3" type="audio/mpeg"/></item></channel></rss>""", encoding="utf-8")

    def collect(self, *options):
        intake.main([str(self.feed), "--out", str(self.out), *options])
        return [json.loads(p.read_text(encoding="utf8")) for p in self.out.glob("*/source.json")]

    def test_latest_fallback(self):
        record, = self.collect()
        self.assertEqual((record["guid"], record["status"]), ("two", "needs_transcription"))
        self.assertTrue(record["audio_url"].endswith("two.mp3"))

    def test_repeat_refresh_and_recover(self):
        first, = self.collect("--episode", "one")
        self.assertEqual(first["status"], "ready")
        cached = self.out / first["id"] / first["transcript_file"]
        self.assertEqual(cached.read_bytes(), self.transcript.read_bytes())
        self.transcript.write_text("[00:00] Corrected.", encoding="utf-8")
        self.assertEqual(first, self.collect("--episode", "one")[0])
        second, = self.collect("--episode", "one", "--refresh")
        self.assertEqual(second["id"], first["id"])
        self.assertNotEqual(second["sha256"], first["sha256"])
        self.transcript.unlink()
        with self.assertRaises(SystemExit):
            self.collect("--episode", "one", "--refresh")
        self.assertEqual(second, self.collect("--episode", "one")[0])

    def test_page_and_preferred_language(self):
        page = self.root / "one.html"
        page.write_text('<link rel="alternate" type="application/rss+xml" href="feed.xml">', encoding="utf-8")
        items, scope = intake.discover(str(page))
        self.assertEqual(items[0]["guid"], "one")
        items[0]["transcripts"].insert(0, {"url":"https://invalid.example/unneeded","type":"text/plain","language":"es"})
        self.assertEqual(intake.prepare(items[0], self.out, scope, "en", False)["language"], "en")

    def test_standalone_publisher_link(self):
        page = self.root / "no-feed.html"
        page.write_text('<a href="transcript.txt">Transcript</a>', encoding="utf-8")
        (self.root / "transcript.txt").write_text("Example body", encoding="utf-8")
        items, scope = intake.discover(str(page))
        self.assertEqual(intake.prepare(items[0], self.out, scope, "en", False)["status"], "ready")

    def test_remote_feed_cannot_read_local(self):
        with self.assertRaises(ValueError):
            intake.read_source(self.transcript.as_uri(), None)


if __name__ == "__main__":
    unittest.main()
