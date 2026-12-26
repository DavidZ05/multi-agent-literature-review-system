from __future__ import annotations

from contextlib import nullcontext
from dataclasses import replace
import hashlib
from io import BytesIO
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.literature_review.documents import ocr, render
from src.literature_review.documents.index import EvidenceIndexer
from src.literature_review.documents.models import DocumentRecord, DocumentStatus
from src.literature_review.documents.options import parse_source
from src.literature_review.documents.parser import PDFParser


_NATIVE = "A readable page with enough native text for the parser. " * 4
_HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
_PNG = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + struct.pack(">II", 100, 200)


def _tsv(confidence: int = 94) -> bytes:
    rows = [
        f"5\t1\t1\t1\t{i // 2 + 1}\t{i % 2 + 1}\t{10 + i % 2 * 40}\t{i // 2 * 20}\t30\t10\t{confidence}\t{word}\n"
        for i, word in enumerate("Results show repeated improvement across multiple independently measured outcomes and validation datasets".split())
    ]
    return (_HEADER + "".join(rows)).encode()


class OCRTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory(dir=Path.cwd()))
        self.path = Path(folder) / "test.pdf"
        self.cache = Path(folder) / "cache"
        data = b"%PDF-1.7\nmock"
        self.path.write_bytes(data)
        self.doc = DocumentRecord.acquired(
            "run_" + "a" * 32, "paper", "https://example.test/paper.pdf",
            relative_path="documents/test.pdf", sha256=hashlib.sha256(data).hexdigest(),
            byte_size=len(data), access_method="imported",
        )
        self.binary = self.enterContext(patch.object(ocr.shutil, "which", return_value="tesseract"))
        self.render = self.enterContext(patch.object(ocr, "render_page", return_value=_PNG))
        self.expected_png = _PNG
        self.cli = self.enterContext(patch.object(ocr, "run_local", side_effect=self.command))
        self.response = (0, _tsv(), b"")
        self.languages = b"eng\nchi_sim\n"
        self.version = b"tesseract 5.4.1\n"

    def command(self, command, timeout, check, data):
        if command[1] == "--version":
            return 0, self.version, b""
        if command[1] == "--list-langs":
            return 0, self.languages, b""
        self.assertEqual(command[1:4], ["stdin", "stdout", "-l"])
        self.assertEqual(command[-1], "tsv")
        self.assertEqual(data, self.expected_png)
        return self.response

    def parse(self, texts, language="eng", check=None, **options):
        pages = [SimpleNamespace(extract_text=lambda t=t: t) for t in texts]
        module = SimpleNamespace(open=lambda path: nullcontext(SimpleNamespace(pages=pages)))
        with patch.dict(sys.modules, {"pdfplumber": module}):
            return PDFParser(language, **options).parse(
                self.doc, self.path, cache_dir=self.cache, cancellation_check=check,
            )

    def test_ocr_is_opt_in_and_lazy(self):
        self.binary.return_value = None
        self.assertEqual(self.parse(["Short", ""], None).pages[0].text, "Short")
        native = self.parse([_NATIVE], "chi_sim").pages[0]
        self.assertEqual(native.source, "native")
        self.assertIsNone(native.ocr)
        self.binary.assert_not_called()
        self.assertFalse(self.cache.exists())
        for language in ["fra", "", "eng;echo", True]:
            with self.assertRaises(ValueError):
                PDFParser(language)

    def test_mixed_sources_and_offsets(self):
        result = self.parse([_NATIVE, "", "(cid:12)" * 20, _NATIVE], "eng+chi_sim")
        first, page, _, last = result.pages
        self.assertEqual([p.source for p in result.pages], ["native", "ocr", "ocr", "native"])
        self.assertEqual([call.args[1] for call in self.render.call_args_list], [2, 3])
        self.assertEqual(self.cli.call_args.args[0][-2], "eng+chi_sim")
        self.assertEqual(page.char_start, first.char_end + 1)
        self.assertEqual(last.char_start, result.pages[2].char_end + 1)
        self.assertEqual(page.quality, 0.94)
        self.assertTrue(page.ocr["accepted"])
        self.assertEqual(page.ocr["version"], "5.4.1")
        self.assertEqual(page.ocr["boxes"][0]["bbox"], [0.1, 0, 0.3, 0.05])
        for box in page.ocr["boxes"]:
            self.assertEqual(page.text[box["char_start"]:box["char_end"]], box["text"])

    def test_corrupt_native_pages_do_not_count_as_evidence_or_readable_text(self):
        corrupt = "Accuracy reached 92%. " + "(cid:12)" * 20
        result = self.parse([corrupt], None)
        self.assertEqual(result.document.status, DocumentStatus.LOW_QUALITY)
        self.assertEqual(result.document.parse_quality, 0.0)
        self.assertEqual(EvidenceIndexer().build(result), ())
        mixed = self.parse([_NATIVE, corrupt, _NATIVE], None)
        blank = self.parse([_NATIVE, "", _NATIVE], None)
        self.assertEqual(mixed.document.parse_quality, blank.document.parse_quality)
        first, bad, last = mixed.pages
        self.assertEqual((bad.source, bad.text, bad.quality), ("unavailable", "", 0.0))
        self.assertEqual(bad.char_start, bad.char_end)
        self.assertEqual(last.char_start, first.char_end + 2)
        self.assertEqual([c.page_start for c in EvidenceIndexer().build(mixed)], [1, 3])
        self.binary.assert_not_called()

    def test_sparse_native_text_survives_failed_or_rejected_ocr(self):
        sparse = "Table 1\n\n\nValidation results"
        expected = "Table 1\n\nValidation results"
        for error, warning in [
            (TimeoutError(), "ocr_timeout"),
            (None, "ocr_rejected_low_confidence"),
        ]:
            with self.subTest(warning=warning):
                self.render.side_effect = error
                self.response = (0, _tsv(40), b"")
                result = self.parse([sparse, "(cid:12)" * 20, _NATIVE])
                page, corrupt, last = result.pages
                self.assertEqual((page.source, page.text), ("native", expected))
                self.assertEqual(page.quality, round(len(expected) / 80, 4))
                self.assertFalse(page.ocr["accepted"])
                self.assertIn("page_1:" + warning, result.quality_warnings)
                self.assertEqual((corrupt.source, corrupt.text), ("unavailable", ""))
                self.assertEqual(last.char_start, len(expected) + 2)
                self.assertEqual(EvidenceIndexer().build(result)[0].evidence_grade, "A")

    def test_native_parse_source_honors_cancellation_and_legacy_signature(self):
        extracted = []

        def extract():
            extracted.append(True)
            return _NATIVE

        pages = [SimpleNamespace(extract_text=extract) for _ in range(8)]
        module = SimpleNamespace(open=lambda path: nullcontext(SimpleNamespace(pages=pages)))
        artifacts = SimpleNamespace(path_for=lambda run_id, path: self.path)
        with patch.dict(sys.modules, {"pdfplumber": module}):
            with self.assertRaises(InterruptedError):
                parse_source(PDFParser(), self.doc, artifacts, None, lambda: bool(extracted))
        self.assertEqual(len(extracted), 1)
        legacy = SimpleNamespace(parse=lambda doc, path: (doc, path))
        self.assertEqual(
            parse_source(legacy, self.doc, artifacts, None, lambda: False), (self.doc, self.path)
        )

    def test_image_only_pdf_reaches_local_cli(self):
        from PIL import Image

        with Image.new("RGB", (200, 300), "white") as image:
            image.save(self.path, "PDF")
        doc = replace(self.doc, sha256=hashlib.sha256(self.path.read_bytes()).hexdigest())
        self.expected_png = render.render_page(self.path, 1)
        self.render.side_effect = render.render_page
        parsed = PDFParser("eng").parse(doc, self.path, cache_dir=self.cache)
        self.assertEqual(parsed.document.status, DocumentStatus.PARSED)
        self.assertEqual(parsed.pages[0].source, "ocr")
        self.assertEqual(parsed.pages[0].ocr["boxes"][0]["bbox"][0], 10 / 600)

    def test_bad_coordinates_are_not_cached(self):
        self.response = (0, _tsv().replace(b"\t30\t10\t", b"\t300\t10\t"), b"")
        self.assertEqual(self.parse([""]).pages[0].source, "unavailable")
        self.response = (0, _tsv(), b"")
        self.assertEqual(self.parse([""]).pages[0].source, "ocr")

    def test_multilingual_offsets_count_characters_not_bytes(self):
        word = "\u7814\u7a76\u7ed3\u679c"
        self.response = (0, _tsv().replace(b"Results", word.encode()), b"")
        page = self.parse([""], "eng+chi_sim").pages[0]
        first, second = page.ocr["boxes"][:2]
        self.assertEqual(page.text[:first["char_end"]], word)
        self.assertEqual(second["char_start"], len(word) + 1)
        self.assertEqual(page, self.parse([""], "eng+chi_sim").pages[0])
        self.render.assert_called_once()

    def test_rejected_text_never_becomes_evidence(self):
        for i, data in enumerate([
            _tsv(44), _tsv(100).splitlines(keepends=True)[0], _tsv(101),
            _tsv().replace(b"\t30\t10\t", b"\t300\t10\t"), b"broken",
            _tsv(99).replace(b"Results", b"X" * 500),
        ]):
            self.response = (0, data, b"")
            parsed = self.parse([""], minimum_page_characters=80 + i)
            self.assertEqual(parsed.document.status, DocumentStatus.LOW_QUALITY)
            page = parsed.pages[0]
            self.assertEqual((page.text, page.source, page.char_end), ("", "unavailable", 0))
            self.assertFalse(page.ocr["accepted"])
            self.assertFalse(page.ocr["boxes"])
            self.assertIn("page_1:" + page.ocr["warning"], parsed.quality_warnings)

    def test_numeric_confidence_rechecked_on_cache_hit_and_old_schema_ignored(self):
        with patch.object(ocr, "_CACHE_VERSION", 1):
            self.assertEqual(self.parse([""]).pages[0].source, "ocr")
        self.response = (0, _tsv().replace(b"\t94\trepeated", b"\t0\t92%"), b"")
        for _ in range(2):
            result = self.parse([""])
            page = result.pages[0]
            self.assertGreater(page.ocr["confidence"], 0.9)
            self.assertEqual(page.ocr["warning"], "ocr_rejected_low_confidence")
            self.assertEqual((page.source, page.text), ("unavailable", ""))
            self.assertEqual(EvidenceIndexer().build(result), ())
        self.assertEqual(self.render.call_count, 2)

    def test_numeric_cutoff_does_not_reject_an_isolated_unclear_word(self):
        engine = ocr.PageOCR("eng", self.path, self.doc.sha256, 80, cache_dir=None, check=None)
        for score, word, accepted in [(79, b"92%", False), (80, b"92%", True), (0, b"the", True)]:
            with self.subTest(score=score, word=word):
                tsv = _tsv().replace(b"\t94\trepeated", b"\t%d\t%s" % (score, word))
                self.response = (0, tsv, b"")
                _, metadata = engine.read(1)
                self.assertEqual(metadata["accepted"], accepted)

    def test_missing_engine_or_partial_language_fails_explicitly(self):
        self.binary.return_value = None
        with self.assertRaisesRegex(ocr.OCRUnavailable, "PATH"):
            self.parse([""])
        self.binary.return_value = "tesseract"
        self.languages = b"eng\n"
        with self.assertRaisesRegex(ocr.OCRUnavailable, "chi_sim"):
            self.parse([""], "eng+chi_sim")
        self.render.assert_not_called()
        self.languages += b"chi_sim\n"
        self.response = (0, _tsv(), b"Failed loading language 'chi_sim'")
        with self.assertRaisesRegex(ocr.OCRUnavailable, "chi_sim"):
            self.parse([""], "eng+chi_sim")

    def test_resume_revalidates_cache_and_settings(self):
        with self.assertRaises(InterruptedError):
            self.parse(["", ""], check=lambda: self.render.called)
        self.assertEqual(self.render.call_count, 1)
        entry, = self.cache.glob("*.json")
        self.parse(["", ""])
        self.assertEqual(self.render.call_count, 2)
        entry.write_bytes(entry.read_bytes().replace(b"Results", b"Fabricated"))
        self.assertTrue(self.parse([""]).pages[0].text.startswith("Results"))
        self.assertEqual(self.render.call_count, 3)
        self.parse([""], "chi_sim")
        self.parse([""], minimum_page_characters=81)
        self.version = b"tesseract 5.5.0"
        self.parse([""])
        self.assertEqual(self.render.call_count, 6)
        self.path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.parse([""])
        self.doc = replace(self.doc, sha256=hashlib.sha256(b"changed").hexdigest())
        self.parse([""])
        self.assertEqual(self.render.call_count, 7)

    def test_cache_does_not_follow_symlinks(self):
        self.parse([""])
        entry, = self.cache.glob("*.json")
        target = self.path.parent / "outside"
        entry.rename(target)
        original = target.read_bytes()
        entry.symlink_to(target)
        self.parse([""])
        self.assertEqual(self.render.call_count, 2)
        self.assertEqual(target.read_bytes(), original)
        self.assertFalse(entry.is_symlink())

    def test_timeout_is_retryable(self):
        self.render.side_effect = TimeoutError()
        page = self.parse([""]).pages[0]
        self.assertEqual(page.ocr["warning"], "ocr_timeout")
        self.assertEqual(page.text, "")
        self.render.side_effect = None
        self.assertEqual(self.parse([""]).pages[0].source, "ocr")


class RenderTests(unittest.TestCase):
    def test_rounding_at_edge_limit_produces_ocr_compatible_raster(self):
        from PIL import Image

        with TemporaryDirectory(dir=Path.cwd()) as folder:
            path = Path(folder) / "rounded.pdf"
            with Image.new("RGB", (842, 1190), "white") as image:
                image.save(path, "PDF", resolution=72)
            with Image.open(BytesIO(render.render_page(path, 1))) as png:
                self.assertLessEqual(max(png.size), render.MAX_EDGE)
                self.assertTrue(ocr._words(_tsv().decode(), *png.size)[0])

    def test_worker_renders_real_pdf_and_limits_size(self):
        from PIL import Image

        with TemporaryDirectory(dir=Path.cwd()) as folder:
            path = Path(folder) / "scan.pdf"
            with Image.new("RGB", (1400, 1400), "red") as image:
                image.save(path, "PDF")
            with Image.open(BytesIO(render.render_page(path, 1))) as png:
                self.assertEqual(png.format, "PNG")
                self.assertLessEqual(max(png.size), render.MAX_EDGE)
                self.assertLessEqual(png.width * png.height, render.MAX_PIXELS)
                self.assertGreater(png.getpixel((25, 25))[0], 240)
            for number in (0, -1, True, 2):
                with self.assertRaises(ValueError):
                    render.render_page(path, number)

    def test_polling_for_cancellation_preserves_large_input(self):
        command = [
            sys.executable, "-B", "-c",
            "import sys, time; time.sleep(0.4); print(len(sys.stdin.buffer.read()))",
        ]
        data = b"x" * 2_000_000
        code, output, _ = render.run_local(command, 2, lambda: False, data)
        self.assertEqual((code, int(output)), (0, len(data)))

    def test_cancel_and_timeout_stop_the_worker(self):
        command = [sys.executable, "-B", "-c", "import time; time.sleep(15)"]
        checks = iter([False, True])
        with self.assertRaises(InterruptedError):
            render.run_local(command, 2, lambda: next(checks))
        with self.assertRaises(TimeoutError):
            render.run_local(command, 0, None)
