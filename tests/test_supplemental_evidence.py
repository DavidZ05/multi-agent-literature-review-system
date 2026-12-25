from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from src.literature_review.documents import DocumentAcquirer
from src.literature_review.models import ResearchRun, StageCheckpoint, WorkflowStage, utc_now_iso
from src.literature_review.providers.http import HttpResponse
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore
from src.literature_review.workflow import (
    DocumentAcquisitionHandler, EvidenceIndexingHandler, StageContext,
)
from tests.test_evidence_workflow import FixtureParser, paper_record


class SupplementalEvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.store = SQLiteWorkflowStore(root / "fixture.db")
        self.store.initialize()
        self.artifacts = LocalArtifactStore(root / "artifacts")
        run = ResearchRun.create("Memory")
        self.store.create_run(run)
        self.rid = run.run_id
        self.corpus = "discovery/approved_corpus.json"
        self.artifacts.write_json(self.rid, self.corpus, [paper_record()])
        self.context = StageContext(
            run, self.artifacts, self.store, root / "unused.json",
            {"research_budget": {"mode": "auto"}}, lambda: False,
        )
        self.transport = Mock()
        self.transport.get.return_value = HttpResponse(200, b"%PDF-1.7 fixture", {})
        self.acquire = DocumentAcquisitionHandler(DocumentAcquirer(transport=self.transport))
        self.parser = Mock(wraps=FixtureParser())
        self.index = EvidenceIndexingHandler(self.parser)
        self.acquire(self.context)
        result = self.index(self.context)
        hashes = {
            path: self.artifacts.write_json(self.rid, path, content).sha256
            for path, content in result.output_artifacts.items()
        }
        self.store.put_checkpoint(StageCheckpoint(
            self.rid, WorkflowStage.INDEXING_EVIDENCE, "initial", hashes,
            "completed", utc_now_iso(), result.next_stage,
        ))
        self.original, = self.store.list_documents(self.rid)
        self.chunks = self.store.list_evidence_chunks(self.rid)
        self.assertTrue(self.chunks)
        self.transport.get.reset_mock()
        self.parser.reset_mock()

    def test_only_new_paper_is_downloaded_and_parsed(self):
        new = dict(paper_record(), citation_key="newpaper", url="https://example.test/new.pdf")
        self.artifacts.write_json(self.rid, self.corpus, [paper_record(), new])
        self.transport.get.side_effect = lambda url, headers: (
            HttpResponse(200, b"%PDF-1.7 new", {}) if url == new["url"] else HttpResponse(503, b"", {})
        )
        acquired = self.acquire(self.context).output_artifacts
        self.assertEqual(acquired["evidence/document_manifest.json"]["acquired_count"], 2)
        self.assertIn(self.original.relative_path, acquired)
        indexed = self.index(self.context).output_artifacts
        self.transport.get.assert_called_once_with(new["url"], {"Accept": "application/pdf"})
        self.parser.parse.assert_called_once()
        self.assertEqual(self.parser.parse.call_args.args[0].citation_key, "newpaper")
        self.assertEqual(self.store.get_document(self.rid, "memorypaper"), self.original)
        self.assertEqual(self.store.list_evidence_chunks(self.rid, citation_key="memorypaper"), self.chunks)
        self.assertIn("evidence/parsed/memorypaper.json", indexed)
        self.assertGreater(indexed["evidence/index_manifest.json"]["chunk_count"], len(self.chunks))

    def test_changed_pdf_is_rejected_before_reuse_or_replacement(self):
        self.acquire(self.context)
        self.transport.get.assert_not_called()
        self.artifacts.write_bytes(self.rid, self.original.relative_path, b"%PDF-1.7 changed")
        for handler in (self.index, self.acquire):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                handler(self.context)
        self.transport.get.assert_not_called()
        self.parser.parse.assert_not_called()
        self.assertEqual(self.store.list_documents(self.rid), [self.original])
        self.assertEqual(self.store.list_evidence_chunks(self.rid), self.chunks)

    def test_missing_chunks_are_rebuilt_from_verified_pdf(self):
        self.store.replace_evidence_chunks(self.rid, self.original.document_id, [])
        self.acquire(self.context)
        self.index(self.context)
        self.transport.get.assert_not_called()
        self.parser.parse.assert_called_once()
        self.assertEqual(self.store.list_evidence_chunks(self.rid), self.chunks)

    def test_reassigned_citation_key_cannot_reuse_another_source(self):
        changed = dict(paper_record(), url="https://example.test/different.pdf")
        self.artifacts.write_json(self.rid, self.corpus, [changed])
        with self.assertRaisesRegex(ValueError, "source changed"):
            self.acquire(self.context)
        self.transport.get.assert_not_called()
        self.assertEqual(self.store.list_evidence_chunks(self.rid), self.chunks)
