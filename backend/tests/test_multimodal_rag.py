import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pymupdf

from rag.multimodal.mineru_parser import import_content
from rag.multimodal.preview import write_preview


class MinerUImportTests(unittest.TestCase):
    def test_content_list_preserves_visual_evidence_and_routes(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            pdf = root / "paper.pdf"
            with pymupdf.open() as doc:
                page = doc.new_page(width=600, height=800)
                page.insert_text((40, 60), "Paper title")
                page.get_pixmap().save(root / "figure.png")
                doc.save(pdf)
            blocks = [
                {"type": "text", "text_level": 1, "text": "Paper title"},
                {"type": "text", "text": "Methods. " * 30},
                {"type": "image", "img_path": "figure.png", "image_caption": ["Figure 1: Method"]},
                {"type": "table", "table_caption": ["Table 1: Results"],
                 "table_body": "<table><tr><td colspan='2'>Score</td></tr><tr><td>A</td><td>95</td></tr></table>"},
                {"type": "equation", "text_format": "latex", "text": "$$x^2+y^2=1$$"},
                {"type": "discarded", "text": "Page footer"},
            ]
            for block in blocks:
                block.update(page_idx=0, bbox=[100, 100, 900, 400])
            content = root / "paper_content_list.json"
            content.write_text(json.dumps(blocks), encoding="utf-8")
            output = root / "out"
            manifest = import_content(pdf, content, output, max_chars=100)
            self.assertEqual(manifest["title"], "Paper title")
            self.assertEqual(manifest["counts"]["figure"], 1)
            self.assertEqual(manifest["counts"]["table"], 1)
            self.assertEqual(manifest["counts"]["formula"], 1)
            self.assertEqual(manifest["skipped_types"], {"discarded": 1})
            figure, table, formula = [c for c in manifest["chunks"] if c["kind"] != "text"]
            self.assertEqual(figure["embedding_route"], "multimodal")
            self.assertEqual(figure["text"], "Figure 1: Method")
            self.assertEqual(table["embedding_route"], "text")
            self.assertIn("colspan", table["raw_html"])
            self.assertEqual(table["rows"], [["Score"], ["A", "95"]])
            self.assertEqual(formula["embedding_route"], "text")
            self.assertIn("x^2", formula["text"])
            for chunk in (figure, table, formula):
                self.assertTrue((output / chunk["asset"]).is_file())
            self.assertTrue(write_preview(manifest, output).is_file())


if __name__ == "__main__":
    unittest.main()
