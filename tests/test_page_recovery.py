"""Check page metadata and exact OCR alignment without files or a database."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from src.literature_review.workbench.pages import _location


class PageRecoveryTests(unittest.TestCase):
    def location(self, page, chunk=None):
        doc = SimpleNamespace(run_id="run_1", document_id="doc_1", sha256="hash", citation_key="study")
        artifacts = Mock()
        artifacts.read_json.return_value = {
            "document": vars(doc), "pages": [{}, {"page_number": 2, **page}],
        }
        return _location(artifacts, doc, None, 2, chunk)

    def test_legacy_page_source_depends_on_extracted_text(self):
        for text, expected in (("", "unavailable"), ("  \n", "unavailable"), ("Results", "native")):
            with self.subTest(text=text):
                page = {"text": text, "char_start": 10, "char_end": 10 + len(text)}
                self.assertEqual(self.location(page), (expected, None, []))

    def test_duplicate_ocr_words_require_matching_page_local_offsets(self):
        first = {"text": "42", "char_start": 0, "char_end": 2, "bbox": [0.1, 0.2, 0.1, 0.1]}
        second = {"text": "42", "char_start": 3, "char_end": 5, "bbox": [0.7, 0.2, 0.1, 0.1]}
        ocr = {"accepted": True, "boxes": [first, second]}
        page = {"source": "ocr", "text": "42 42", "char_start": 10, "char_end": 15, "ocr": ocr}
        chunk = SimpleNamespace(page_start=2, page_end=2, char_start=10, char_end=12,
                                text="42", evidence_grade="B")
        self.assertEqual(self.location(page, chunk), ("ocr", None, [first["bbox"]]))
        for boxes in ([second, first], [dict(first, char_end=3), second], [first]):
            with self.subTest(boxes=boxes):
                ocr["boxes"] = boxes
                self.assertEqual(self.location(page, chunk), ("ocr", None, []))
