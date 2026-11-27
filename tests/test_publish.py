from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

import publish


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = Path(self.tmp.name)
        self.html = p / "sample.html"
        self.html.write_text("<html><body>page</body></html>", encoding="utf-8")
        self.pdf = p / "sample.pdf"
        self.pdf.write_bytes(b"%PDF-1.7\nexample")
        self.out = p / "archive"

    def run_package(self, **changes):
        args = dict(html_path=self.html, pdf_path=self.pdf, slug="vanta",
                    title="The <Vanta> edition", date="2026-03-31",
                    source="https://source.example/episodes/vanta",
                    base_url="https://reader.example/pagecast", approved=True, out=self.out)
        return publish.package(**(args | changes))

    def test_archive_and_feed_remain_consistent_across_updates(self):
        first = self.run_package()
        self.assertEqual(first, self.run_package())
        second = self.run_package(slug="next", title="Later episode", date="2026-04-01",
                                  source="https://source.example/episodes/next")
        third = self.run_package(title="Revised & complete")
        self.assertEqual(len(list((self.out / "releases").iterdir())), 3)
        self.assertEqual(third.name, (self.out / "CURRENT").read_text().strip())
        self.assertIn("&lt;Vanta&gt;", (first / "index.html").read_text(encoding="utf-8"))
        for path in (first, second, third):
            self.assertEqual((path / "editions/vanta/edition.pdf").read_bytes(), self.pdf.read_bytes())
        items = ET.parse(third / "feed.xml").findall("channel/item")
        self.assertEqual([item.findtext("title") for item in items], ["Later episode", "Revised & complete"])
        self.assertEqual(items[1].findtext("guid"),
                         "https://reader.example/pagecast/editions/vanta/index.html")
        self.assertEqual(int(items[1].find("enclosure").get("length")), len(self.pdf.read_bytes()))
        self.assertEqual(len(json.loads((third / "archive.json").read_bytes())["editions"]), 2)

    def test_rejected_inputs_and_partial_failure_preserve_current(self):
        first = self.run_package()
        for change in [dict(approved=False), dict(slug="../a"), dict(slug="other"),
                       dict(source="javascript:alert(1)"), dict(base_url="https://different.example")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.run_package(**change)
        with patch.object(publish, "write_archive", side_effect=OSError("no space")):
            with self.assertRaises(OSError):
                self.run_package(title="Pending revision")
        self.assertEqual((self.out / "CURRENT").read_text().strip(), first.name)
        self.assertEqual(len(list((self.out / "releases").iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
