import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from start import run


class LinkTest(unittest.TestCase):
    def test_episode_with_given_transcript_preserves_source_and_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            text = folder / "words.txt"
            text.write_text("[00:01] Guest: Hello.", encoding="utf-8")
            opts = SimpleNamespace(link="https://example.org/episode", out=folder, transcript=text, title="Example")
            first = run(opts)
            self.assertEqual(first, run(opts))
            data = json.loads(first.read_text())
            self.assertEqual(data["episode_url"], opts.link)
            self.assertEqual((first.parent / data["transcript_file"]).read_bytes(), text.read_bytes())

    def test_audio_only_does_not_silently_start_asr(self):
        with tempfile.TemporaryDirectory() as temp:
            opts = SimpleNamespace(link="https://example.org/episode.mp3", out=Path(temp),
                                   transcript=None, media=None, title="Example", transcribe=False)
            self.assertEqual(json.loads(run(opts).read_text())["status"], "needs_transcription")

    def test_youtube_captions(self):
        with tempfile.TemporaryDirectory() as temp:
            loader = unittest.mock.MagicMock()
            metadata = {"title":"Demo", "subtitles":{"en":[{"ext":"vtt","url":"https://example.org/captions"}]}}
            loader.YoutubeDL.return_value.__enter__.return_value.extract_info.return_value = metadata
            opts = SimpleNamespace(link="https://www.youtube.com/watch?v=example", out=Path(temp), transcript=None, media=None, title="", language="en")
            with patch.dict("sys.modules", {"yt_dlp":loader}), patch("intake.read_source", return_value=(b"WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nHello","https://example.org/captions")):
                self.assertEqual(json.loads(run(opts).read_text())["origin"], "publisher captions")
