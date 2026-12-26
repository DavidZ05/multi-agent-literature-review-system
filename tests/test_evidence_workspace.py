import base64
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.literature_review.documents import (
    AcquisitionResult, DocumentAcquirer, DocumentRecord, EvidenceChunk, EvidenceIndexer, PDFParser,
)
from src.literature_review.documents.options import saved_language
from src.literature_review.models import ResearchRun, WorkflowStage
from src.literature_review.runtime import build_engine
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore
from src.literature_review.verification import ClaimExtractor, ClaimVerifier, VerificationStatus
from src.literature_review.workbench.service import WorkbenchService
from tests.pdf_fixture import sample_pdf


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.artifacts = LocalArtifactStore(Path(temp.name) / "artifacts")
        self.store = SQLiteWorkflowStore(Path(temp.name) / "workflow.db")
        self.store.initialize()
        self.workbench = WorkbenchService(self.store, artifact_root=self.artifacts.root)
        run = ResearchRun.create("Memory")
        self.store.create_run(run)
        self.rid = run.run_id
        self.acquired = DocumentAcquirer().import_pdf(self.rid, "smith", sample_pdf(), self.artifacts)
        self.path = self.artifacts.path_for(self.rid, self.acquired.relative_path)
        self.parsed = PDFParser().parse(self.acquired, self.path)
        self.doc = self.parsed.document
        self.chunks = EvidenceIndexer().build(self.parsed)
        self.store.replace_document_with_chunks(self.doc, self.chunks)
        self.meta = "evidence/parsed/smith.json"
        self.artifacts.write_json(self.rid, self.meta, self.parsed.to_dict())

    def page(self, number=1, **kwargs):
        return self.workbench.document_page(self.rid, self.doc.document_id, number, **kwargs)

    def test_real_raster_and_location_are_page_bound(self):
        first, second = self.chunks
        result = self.page(chunk_id=first.chunk_id)
        self.assertEqual(result["page_count"], 2)
        self.assertTrue(base64.b64decode(result["image"].split(",")[1]).startswith(b"\x89PNG"))
        self.assertTrue(result["precise"])
        self.assertEqual(result["source"], "native")
        self.assertEqual(len(result["highlights"]), len(first.text.split()))
        self.assertTrue(all(0 <= v <= 1 for box in result["highlights"] for v in box))
        self.assertFalse(self.page(2, chunk_id=first.chunk_id)["precise"])
        self.assertTrue(self.page(2, chunk_id=second.chunk_id)["precise"])
        meta = self.parsed.to_dict()
        meta["pages"][0]["text"] = "different"
        self.artifacts.write_json(self.rid, self.meta, meta)
        self.assertFalse(self.page(chunk_id=first.chunk_id)["precise"])

    def test_heading_is_not_part_of_the_claim_and_windows_respect_paragraph_breaks(self):
        first, _ = self.chunks
        self.assertEqual(first.section, "Results")
        self.assertTrue(first.text.startswith("Reflective memory"))
        claims = ClaimExtractor().extract(
            self.rid, "Reflective memory improved accuracy in repeated trials [smith].", draft_version=1,
        )
        result, = ClaimVerifier().verify(claims, [self.doc], self.chunks)
        self.assertEqual(result.status, VerificationStatus.SUPPORTED)
        page = replace(self.parsed.pages[0], text="Results\nWe evaluated Model A.\n\nIt improved accuracy.")
        chunks = EvidenceIndexer().build(replace(self.parsed, pages=(page,)))
        self.assertEqual([c.text for c in chunks], ["We evaluated Model A.", "It improved accuracy."])

    def test_no_cross_run_pages_no_unchecked_rendering(self):
        other = ResearchRun.create("Other")
        self.store.create_run(other)
        with patch("src.literature_review.workbench.pages.render_page") as render:
            for n in (0, 3, -1, True):
                with self.assertRaises(FileNotFoundError):
                    self.page(n)
            with self.assertRaises(FileNotFoundError):
                self.page(chunk_id="chunk_" + "9" * 32)
            with self.assertRaises(FileNotFoundError):
                self.workbench.document_page(other.run_id, self.doc.document_id, 1)
            self.artifacts.write_bytes(self.rid, self.doc.relative_path, b"%PDF-changed")
            with self.assertRaisesRegex(ValueError, "changed"):
                self.page()
            render.assert_not_called()

    def test_grade_is_provenance_not_a_verdict(self):
        page, last = self.parsed.pages
        ocr = {"engine": "tesseract", "language": "eng", "version": "5",
               "accepted": True, "confidence": 0.96, "boxes": []}
        parsed = replace(self.parsed, pages=(replace(page, source="ocr", ocr=ocr), last))
        first, second = EvidenceIndexer().build(parsed)
        self.assertEqual((first.evidence_grade, second.evidence_grade), ("B", "A"))
        self.assertNotIn("boxes", first.provenance[0]["ocr"])
        self.assertEqual(first, EvidenceChunk.from_dict(first.to_dict()))
        for confidence in (None, True, 0.4, float("nan")):
            record = first.to_dict()
            bad = {**ocr, "confidence": confidence}
            record["provenance"] = [{**first.provenance[0], "ocr": bad}]
            with self.assertRaisesRegex(ValueError, "confidence"):
                EvidenceChunk.from_dict(record)
        self.assertNotEqual(first.chunk_id, self.chunks[0].chunk_id)
        ocr["accepted"] = False
        self.assertEqual(EvidenceIndexer().build(parsed), (second,))
        claims = ClaimExtractor().extract(
            self.rid, "Reflective memory decreased accuracy in repeated trials [smith].", draft_version=1,
        )
        missing = DocumentRecord.unavailable(self.rid, "smith", self.doc.source_url, "missing")
        for grade, docs, chunks in [
            ("A", [self.doc], self.chunks), ("B", [self.doc], [first]),
            ("C", [replace(missing, has_abstract=True)], []), ("D", [missing], []), ("E", [], []),
        ]:
            with self.subTest(grade=grade):
                result, = ClaimVerifier().verify(claims, docs, chunks)
                self.assertEqual(result.audit["evidence_grade"], grade)
                self.assertNotEqual(result.status, VerificationStatus.SUPPORTED)
                self.assertTrue(result.blocking)

    def test_missing_ocr_retries_without_reacquisition_or_language_drift(self):
        from tests.test_evidence_workflow import paper_record
        from tests.test_optional_ocr import _tsv

        def acquire(run_id, paper, artifacts):
            doc = DocumentAcquirer().import_pdf(run_id, paper["citation_key"], sample_pdf(), artifacts)
            return AcquisitionResult(doc, True)

        corpus = self.artifacts.root / "test.json"
        corpus.write_text(json.dumps([paper_record()]), encoding="utf-8")
        config = dict(environment={}, full_text_enabled=True)
        engine = build_engine(self.store, self.artifacts.root, ocr_language="eng", **config)
        fetch = self.enterContext(patch.object(DocumentAcquirer, "acquire", side_effect=acquire))
        self.enterContext(patch("src.literature_review.documents.parser.looks_corrupt", return_value=True))
        with patch("src.literature_review.documents.ocr.shutil.which", return_value=None):
            run = engine.start("Memory", corpus)
        self.assertEqual(run.status.value, "retry_wait")
        self.assertEqual(run.current_stage, WorkflowStage.INDEXING_EVIDENCE)
        self.assertFalse(self.store.list_evidence_chunks(run.run_id))
        with self.assertRaisesRegex(ValueError, "OCR settings"):
            build_engine(self.store, self.artifacts.root, **config).resume(run.run_id)
        language = saved_language(self.artifacts, run.run_id, store=self.store)
        restored = build_engine(self.store, self.artifacts.root, ocr_language=language, **config)
        with patch("src.literature_review.documents.ocr._engine", return_value=("tesseract", "5")), \
                patch("src.literature_review.documents.ocr._invoke", return_value=(0, _tsv(), b"")):
            resumed = restored.resume(run.run_id)
        self.assertNotEqual(resumed.current_stage, WorkflowStage.INDEXING_EVIDENCE)
        chunks = self.store.list_evidence_chunks(run.run_id)
        self.assertEqual([c.evidence_grade for c in chunks], ["B", "B"])
        fetch.assert_called_once()

    def test_legacy_and_ocr_run_settings(self):
        self.assertIsNone(saved_language(self.artifacts, self.rid, store=self.store))
        for language, enabled in [("eng", False), ("deu", True), (True, True)]:
            with self.assertRaises(ValueError):
                build_engine(self.store, self.artifacts.root, environment={}, ocr_language=language,
                             full_text_enabled=enabled)
        request = {"runtime_config": {"full_text_enabled": True, "ocr_language": "chi_sim"}}
        path = "inputs/research_request.json"
        record = self.artifacts.write_json(self.rid, path, request)
        self.store.append_event(self.rid, "run_created", {"request_sha256": record.sha256,
                                "ocr_language": "chi_sim"}, WorkflowStage.CREATED)
        self.assertEqual(saved_language(self.artifacts, self.rid, store=self.store), "chi_sim")
        request["runtime_config"]["ocr_language"] = "eng"
        self.artifacts.write_json(self.rid, path, request)
        with self.assertRaisesRegex(ValueError, "OCR settings"):
            saved_language(self.artifacts, self.rid, store=self.store)
