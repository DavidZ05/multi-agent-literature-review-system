"""Opt-in PDFium to Tesseract integration, without paper or model APIs."""

import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.literature_review.documents.ocr import PageOCR
from tests.pdf_fixture import sample_pdf


class LocalOCRSmoke(unittest.TestCase):
    def test_recognize_english_page(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "sample.pdf"
            data = sample_pdf()
            path.write_bytes(data)
            reader = PageOCR("eng", path, hashlib.sha256(data).hexdigest(), 80, None, None)
            text, metadata = reader.read(1)
            self.assertTrue(metadata["accepted"], metadata["warning"])
            self.assertIn("memory", text.casefold())
            self.assertTrue(metadata["boxes"])
