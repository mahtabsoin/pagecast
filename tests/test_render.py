import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import pymupdf as pdf
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from render import render


class RenderTests(unittest.TestCase):
    def test_example_outputs_and_overflow(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as work:
            work = Path(work)
            sample = work / "sample"
            shutil.copytree(ROOT / "examples" / "vanta", sample)
            source = sample / "edition.json"
            destination = work / "out"
            render(source, destination)
            with pdf.open(destination / "edition.pdf") as document:
                self.assertEqual(len(document), 2)
                self.assertIn("They lost the billboard.", document[0].get_text())
                self.assertEqual(document[0].rect, document[1].rect)
            reader = (destination / "reader.html").read_text(encoding="utf8")
            self.assertEqual(reader.count("<details>"), 2)
            self.assertIn("46:31", reader)
            self.assertIn('font-family="display"', reader)
            with Image.open(destination / "contact-sheet.jpg") as sheet:
                self.assertEqual(sheet.size, (500,322))
            edition = json.loads(source.read_text(encoding="utf-8-sig"))
            edition["pages"][0]["blocks"][1]["box"][3] = 2
            source.write_text(json.dumps(edition), encoding="utf8")
            original_pdf = (destination / "edition.pdf").read_bytes()
            with self.assertRaisesRegex(ValueError, "Page 1: Text does not fit"):
                render(source, destination)
            self.assertEqual(original_pdf, (destination / "edition.pdf").read_bytes())


if __name__ == "__main__":
    unittest.main()

