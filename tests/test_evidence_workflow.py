from dataclasses import replace
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from src.literature_review.documents import (
    AcquisitionResult,
    DocumentRecord,
    DocumentStatus,
    EvidenceChunk,
    EvidenceIndexer,
    ParsedDocument,
    ParsedPage,
)
from src.literature_review.exporting import export_audit_bundle
from src.literature_review.models import ResearchRun, WorkflowStage, utc_now_iso
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore
from src.literature_review.verification import (
    ClaimVerification,
    EvidenceReviewDecision,
    VerificationStatus,
)
from src.literature_review.workflow import (
    ClaimVerificationHandler,
    DocumentAcquisitionHandler,
    DraftingHandler,
    EvidenceIndexingHandler,
    EvidenceReviewGateHandler,
    EvaluationHandler,
    PersistentWorkflowEngine,
    PlanningHandler,
    StageContext,
    StageExecutionError,
    StageWaitingError,
)


def paper_record() -> dict[str, object]:
    return {
        "citation_key": "memorypaper",
        "title": "Reflective Memory",
        "authors": ["A Researcher"],
        "year": 2025,
        "venue": "Test venue",
        "url": "https://example.test/memory.pdf",
        "category": "memory mechanism",
        "contribution": "Evaluates reflective memory.",
        "evidence": "Test fixture.",
        "tags": ["memory"],
    }


class FixtureAcquirer:
    def acquire(self, run_id, paper, artifact_store) -> AcquisitionResult:
        artifact = artifact_store.write_bytes(
            run_id,
            "documents/memorypaper.pdf",
            b"%PDF-1.7\nfixture",
        )
        document = DocumentRecord.acquired(
            run_id,
            "memorypaper",
            str(paper["url"]),
            relative_path=artifact.relative_path,
            sha256=artifact.sha256,
            byte_size=artifact.size_bytes,
            access_method="downloaded",
        )
        return AcquisitionResult(document, True)


class FixtureParser:
    def parse(self, document, path) -> ParsedDocument:
        if document.status != DocumentStatus.ACQUIRED:
            raise ValueError("only acquired documents can be parsed")
        text = (
            "Results\nThe reflective memory method improved evaluation accuracy and "
            "reduced repeated errors across later agent trials. "
        ) * 12
        parsed = replace(
            document,
            status=DocumentStatus.PARSED,
            parser="fixture",
            parser_version="1",
            parse_quality=1.0,
            page_count=1,
            parsed_at=utc_now_iso(),
        )
        return ParsedDocument(
            parsed,
            (ParsedPage(1, text, 0, len(text)),),
            (),
        )


class FeedbackAwareOrchestrator:
    feedback: list[dict[str, object] | None] = []

    def __init__(self, output_dir: Path, initial_review_feedback=None, **kwargs) -> None:
        self.output_dir = output_dir
        self.initial_review_feedback = initial_review_feedback
        self.__class__.feedback.append(initial_review_feedback)

    def run(self):
        self.output_dir.mkdir(parents=True, exist_ok=True)
        revised = isinstance(self.initial_review_feedback, dict)
        claim = (
            "Reflective memory improved evaluation accuracy [memorypaper] and reduced repeated errors "
            "across later agent trials [memorypaper]."
            if revised
            else "The system achieved ninety percent legal accuracy [memorypaper]."
        )
        (self.output_dir / "survey.md").write_text(
            f"# Review\n\n## Results\n{claim}\n",
            encoding="utf-8",
        )
        payloads = {
            "search_report.json": {"records_included": 1},
            "review_report.json": {"status": "accepted"},
            "final_verification.json": {
                "status": "accepted",
                "unknown_citations": [],
                "unsupported_claims": [],
            },
            "evaluation_report.json": {"status": "premature"},
            "revision_log.json": {"iterations": [{"iteration": 1}]},
        }
        for name, payload in payloads.items():
            (self.output_dir / name).write_text(
                json.dumps(payload),
                encoding="utf-8",
            )
        (self.output_dir / "reflection_log.md").write_text(
            "Accepted.\n",
            encoding="utf-8",
        )
        return {"status": "accepted"}


class EvidenceWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = TemporaryDirectory()
        root = Path(self.temporary.name)
        self.corpus = root / "papers.json"
        self.corpus.write_text(json.dumps([paper_record()]), encoding="utf-8")
        self.store = SQLiteWorkflowStore(root / "workflow.db")
        self.artifacts = LocalArtifactStore(root / "artifacts")
        FeedbackAwareOrchestrator.feedback = []

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def engine(self) -> PersistentWorkflowEngine:
        drafting = DraftingHandler(
            orchestrator_factory=FeedbackAwareOrchestrator,
        ).enable_claim_verification()
        return PersistentWorkflowEngine(
            self.store,
            self.artifacts,
            {
                WorkflowStage.PLANNING: PlanningHandler(full_text_enabled=True),
                WorkflowStage.ACQUIRING_DOCUMENTS: DocumentAcquisitionHandler(
                    FixtureAcquirer()
                ),
                WorkflowStage.INDEXING_EVIDENCE: EvidenceIndexingHandler(
                    FixtureParser(),
                    EvidenceIndexer(),
                ),
                WorkflowStage.DRAFTING: drafting,
                WorkflowStage.CLAIM_VERIFICATION: ClaimVerificationHandler(),
                WorkflowStage.AWAITING_EVIDENCE_REVIEW: EvidenceReviewGateHandler(),
                WorkflowStage.EVALUATING: EvaluationHandler(),
            },
            runtime_config={"full_text_enabled": True},
        )

    def test_interrupt_during_chunk_write_rolls_back_document(self) -> None:
        engine = self.engine()
        run = ResearchRun.create("Agent memory")
        with patch.object(EvidenceChunk, "to_dict", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                engine.start(run.topic, self.corpus, run=run)

        (document,) = self.store.list_documents(run.run_id)
        self.assertEqual(document.status, DocumentStatus.ACQUIRED)
        self.assertEqual(self.store.list_evidence_chunks(run.run_id), [])
        engine.resume(run.run_id)
        self.assertTrue(self.store.list_evidence_chunks(run.run_id))

    def test_resume_rejects_changed_pdf_before_replacing_committed_index(self) -> None:
        engine = self.engine()
        run = ResearchRun.create("Agent memory")
        commit = self.store.replace_document_with_chunks

        def interrupt_after_commit(document, chunks):
            commit(document, chunks)
            raise KeyboardInterrupt

        with patch.object(self.store, "replace_document_with_chunks", interrupt_after_commit):
            with self.assertRaises(KeyboardInterrupt):
                engine.start(run.topic, self.corpus, run=run)

        (document,) = self.store.list_documents(run.run_id)
        chunks = self.store.list_evidence_chunks(run.run_id)
        self.assertTrue(chunks)
        original = self.artifacts.read_bytes(run.run_id, document.relative_path)
        self.artifacts.write_bytes(run.run_id, document.relative_path, original[:-1] + b"X")
        with patch.object(FixtureParser, "parse") as parse:
            with self.assertRaisesRegex(StageExecutionError, "SHA-256"):
                engine.resume(run.run_id)
            parse.assert_not_called()
        self.assertEqual(self.store.list_documents(run.run_id), [document])
        self.assertEqual(self.store.list_evidence_chunks(run.run_id), chunks)
        self.assertIsNone(self.store.get_checkpoint(run.run_id, WorkflowStage.INDEXING_EVIDENCE))

        self.artifacts.write_bytes(run.run_id, document.relative_path, original)
        engine.resume(run.run_id)
        self.assertTrue(self.artifacts.exists(run.run_id, "evidence/parsed/memorypaper.json"))

    def test_resume_rebuilds_parsed_artifact_and_missing_legacy_chunks(self) -> None:
        parsed_path = "evidence/parsed/memorypaper.json"
        write_json = self.artifacts.write_json

        def interrupt_parsed_write(run_id, relative_path, content):
            if relative_path == parsed_path:
                raise KeyboardInterrupt
            return write_json(run_id, relative_path, content)

        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                engine = self.engine()
                run = ResearchRun.create("Agent memory")
                with patch.object(self.artifacts, "write_json", interrupt_parsed_write):
                    with self.assertRaises(KeyboardInterrupt):
                        engine.start(run.topic, self.corpus, run=run)

                (document,) = self.store.list_documents(run.run_id)
                self.assertEqual(document.status, DocumentStatus.PARSED)
                chunks = self.store.list_evidence_chunks(run.run_id)
                self.assertTrue(chunks)
                self.assertFalse(self.artifacts.exists(run.run_id, parsed_path))
                if legacy:
                    self.store.replace_evidence_chunks(
                        run.run_id, document.document_id, []
                    )

                engine.resume(run.run_id)

                self.assertEqual(self.store.list_evidence_chunks(run.run_id), chunks)
                parsed = self.artifacts.read_json(run.run_id, parsed_path)
                (restored,) = self.store.list_documents(run.run_id)
                self.assertEqual(parsed["document"], restored.to_dict())
                self.assertTrue(parsed["pages"][0]["text"])
                manifest = self.artifacts.read_json(
                    run.run_id, "evidence/index_manifest.json"
                )
                self.assertEqual(manifest["documents"][0]["chunk_count"], len(chunks))
                self.assertEqual(manifest["chunks"], [chunk.to_dict() for chunk in chunks])
                checkpoint = self.store.get_checkpoint(
                    run.run_id, WorkflowStage.INDEXING_EVIDENCE
                )
                self.assertIsNotNone(checkpoint)
                self.assertIn(parsed_path, checkpoint.output_artifact_hashes)

    def test_reindex_preserves_changed_passages_across_interruptions_and_export(self) -> None:
        engine = self.engine()
        run = engine.start("Agent memory", self.corpus)
        context = StageContext(
            replace(run, current_stage=WorkflowStage.INDEXING_EVIDENCE),
            self.artifacts, self.store, self.corpus, engine.runtime_config, lambda: False,
        )
        handler = EvidenceIndexingHandler(FixtureParser())
        history = self.artifacts.path_for(run.run_id, "evidence/history/documents")
        original = self.store.list_evidence_chunks(run.run_id)
        handler(context)
        self.assertFalse(list(history.rglob("*.json")))

        def reindex(version):
            class OCRParser(FixtureParser):
                def parse(self, document, path):
                    parsed = super().parse(document, path)
                    page, = parsed.pages
                    ocr = {"engine": "tesseract", "version": version, "language": "eng",
                           "accepted": True, "confidence": 0.95}
                    return replace(parsed, pages=(replace(page, source="ocr", ocr=ocr),))

            EvidenceIndexingHandler(OCRParser())(context)

        commit = self.store.replace_document_with_chunks
        with patch.object(self.store, "replace_document_with_chunks", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                reindex("5.3")
        self.assertEqual(self.store.list_evidence_chunks(run.run_id), original)
        first, = history.rglob("*.json")
        intact = first.read_bytes()
        first.write_bytes(b"damaged")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            reindex("5.3")
        self.assertEqual(first.read_bytes(), b"damaged")
        self.assertEqual(self.store.list_evidence_chunks(run.run_id), original)
        first.write_bytes(intact)
        first_stat = first.stat()
        reindex("5.3")
        self.assertEqual(first.stat().st_ino, first_stat.st_ino)
        previous = self.store.list_evidence_chunks(run.run_id)

        def interrupt_after_commit(document, chunks):
            commit(document, chunks)
            raise KeyboardInterrupt

        with patch.object(self.store, "replace_document_with_chunks", interrupt_after_commit):
            with self.assertRaises(KeyboardInterrupt):
                reindex("5.4")
        reindex("5.4")
        current = self.store.list_evidence_chunks(run.run_id)
        snapshots = list(history.rglob("*.json"))
        self.assertEqual(len(snapshots), 2)
        output = self.corpus.with_suffix(".zip")
        export_audit_bundle(self.store, self.artifacts, run.run_id, output, include_pdfs=False)
        with ZipFile(output) as archive:
            manifest = json.loads(archive.read("audit/manifest.json"))
            expected = {c.chunk_id: c.to_dict() for c in original + previous + current}
            self.assertEqual({c["chunk_id"]: c for c in manifest["evidence_chunks"]}, expected)
            self.assertEqual(len(manifest["document_history"]), 2)
            for path in snapshots:
                relative = path.relative_to(history).as_posix()
                data = archive.read(f"artifacts/evidence/history/documents/{relative}")
                self.assertEqual(hashlib.sha256(data).hexdigest(), path.stem)
        first.write_bytes(b"damaged")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            export_audit_bundle(self.store, self.artifacts, run.run_id, output)

    def test_evidence_feedback_reaches_writer_and_forces_new_draft(self) -> None:
        engine = self.engine()
        waiting = engine.start("Agent memory", self.corpus)

        self.assertEqual(waiting.current_stage, WorkflowStage.AWAITING_EVIDENCE_REVIEW)
        self.assertFalse(
            self.artifacts.exists(waiting.run_id, "final/evaluation_report.json")
        )
        self.assertEqual(len(FeedbackAwareOrchestrator.feedback), 1)
        blocking_results = [
            item
            for item in self.store.list_claim_verifications(waiting.run_id)
            if item.blocking
        ]
        blocking_claim_ids = {item.claim_id for item in blocking_results}
        self.assertTrue(blocking_claim_ids)
        for claim_id in blocking_claim_ids:
            self.store.put_evidence_review_decision(
                EvidenceReviewDecision.create(
                    waiting.run_id,
                    claim_id,
                    "require_revision",
                    "The cited PDF does not support this claim.",
                    "test",
                    verification_fingerprints=tuple(
                        item.fingerprint
                        for item in blocking_results
                        if item.claim_id == claim_id
                    ),
                )
            )

        completed = engine.resume(waiting.run_id)

        self.assertEqual(completed.current_stage, WorkflowStage.COMPLETED)
        self.assertEqual(completed.revision_count, 1)
        self.assertEqual(len(FeedbackAwareOrchestrator.feedback), 2)
        feedback = FeedbackAwareOrchestrator.feedback[1]
        self.assertIsInstance(feedback, dict)
        assert isinstance(feedback, dict)
        self.assertTrue(feedback["revision_request_ids"])
        versions = {claim.draft_version for claim in self.store.list_claims(waiting.run_id)}
        self.assertEqual(versions, {1, 2})
        latest = self.store.list_claims(waiting.run_id, draft_version=2)
        latest_ids = {claim.claim_id for claim in latest}
        latest_results = [
            item
            for item in self.store.list_claim_verifications(waiting.run_id)
            if item.claim_id in latest_ids
        ]
        self.assertTrue(latest_results)
        self.assertTrue(all(not item.blocking for item in latest_results))
        revision_transitions = [
            event
            for event in self.store.list_events(waiting.run_id)
            if event.event_type == "stage_transition"
            and event.payload.get("to_stage") == WorkflowStage.DRAFTING.value
            and "revision_count" in event.payload
        ]
        self.assertEqual(len(revision_transitions), 1)
        self.assertEqual(revision_transitions[0].payload["revision_count"], 1)
        self.assertEqual(engine.resume(waiting.run_id).revision_count, 1)
        evaluation = self.artifacts.read_json(
            waiting.run_id,
            "final/evaluation_report.json",
        )
        self.assertEqual(evaluation["evaluation_scope"], "post_evidence")
        self.assertEqual(evaluation["evidence_status"], "accepted")

    def test_refreshed_document_results_can_complete_without_a_risk_decision(self) -> None:
        engine = self.engine()
        waiting = engine.start("Agent memory", self.corpus)
        claims = self.store.list_claims(waiting.run_id, draft_version=1)
        old_results = self.store.list_claim_verifications(waiting.run_id)
        chunk = self.artifacts.read_json(
            waiting.run_id,
            "evidence/index_manifest.json",
        )["chunks"][0]
        supported = tuple(
            ClaimVerification.create(
                run_id=waiting.run_id,
                claim_id=result.claim_id,
                citation_key=result.citation_key,
                status=VerificationStatus.SUPPORTED,
                evidence_chunk_ids=(chunk["chunk_id"],),
                evidence_pages=(chunk["page_start"],),
                reason="The refreshed PDF supports the claim.",
                confidence=0.9,
                verifier="deterministic",
                blocking=False,
                fingerprint=(f"{index + 1:064x}"[-64:]),
            )
            for index, result in enumerate(old_results)
        )
        self.store.replace_claim_verifications(
            waiting.run_id,
            tuple(claim.claim_id for claim in claims),
            supported,
        )

        completed = engine.resume(waiting.run_id)

        self.assertEqual(completed.current_stage, WorkflowStage.COMPLETED)
        self.assertEqual(completed.revision_count, 0)
        final_review = self.artifacts.read_json(
            waiting.run_id,
            "evidence/final_review.json",
        )
        self.assertEqual(
            final_review["status"],
            "accepted_after_document_refresh",
        )
        evaluation = self.artifacts.read_json(
            waiting.run_id,
            "final/evaluation_report.json",
        )
        self.assertEqual(
            evaluation["evidence_status"],
            "accepted_after_document_refresh",
        )
        self.assertEqual(
            evaluation["scores"]["claim_source_alignment"],
            5.0,
        )

    def test_claim_verification_replay_reuses_the_same_draft_version(self) -> None:
        engine = self.engine()
        waiting = engine.start("Agent memory", self.corpus)
        handler = ClaimVerificationHandler()
        context = StageContext(
            run=waiting,
            artifact_store=self.artifacts,
            workflow_store=self.store,
            corpus_path=self.corpus,
            runtime_config={"full_text_enabled": True},
            _cancellation_check=lambda: False,
        )

        handler(context)

        versions = {
            claim.draft_version
            for claim in self.store.list_claims(waiting.run_id)
        }
        self.assertEqual(versions, {1})

    def test_stale_risk_decision_returns_to_human_review(self) -> None:
        engine = self.engine()
        waiting = engine.start("Agent memory", self.corpus)
        old_result = next(
            item
            for item in self.store.list_claim_verifications(waiting.run_id)
            if item.blocking
        )
        self.store.put_evidence_review_decision(
            EvidenceReviewDecision.create(
                waiting.run_id,
                old_result.claim_id,
                "accept_risk",
                "The previous evidence state was unavailable.",
                "test",
                verification_fingerprints=(old_result.fingerprint,),
            )
        )
        refreshed = ClaimVerification.create(
            run_id=waiting.run_id,
            claim_id=old_result.claim_id,
            citation_key=old_result.citation_key,
            status=VerificationStatus.NOT_FOUND,
            evidence_chunk_ids=(),
            evidence_pages=(),
            reason="The refreshed PDF does not support the claim.",
            confidence=0.8,
            verifier="deterministic",
            blocking=True,
            fingerprint="f" * 64,
        )
        self.store.replace_claim_verifications(
            waiting.run_id,
            (old_result.claim_id,),
            (refreshed,),
        )
        context = StageContext(
            run=waiting,
            artifact_store=self.artifacts,
            workflow_store=self.store,
            corpus_path=self.corpus,
            runtime_config={"full_text_enabled": True},
            _cancellation_check=lambda: False,
        )

        with self.assertRaises(StageWaitingError):
            EvidenceReviewGateHandler()(context)


if __name__ == "__main__":
    unittest.main()
