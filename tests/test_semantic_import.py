from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from src.literature_review.api import APIClientError, OpenAIChatClient
from src.literature_review.documents.models import DocumentRecord
from src.literature_review.documents import publication
from src.literature_review.documents.service import DocumentImportService, recover_import
from src.literature_review.exporting import export_audit_bundle
from src.literature_review.models import ResearchRun, RunStatus, WorkflowStage
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore
from src.literature_review.verification import (
    AtomicClaim, ClaimType, ClaimVerifier, EvidenceReviewDecision,
    active_evidence_decisions,
)
from src.literature_review.verification.settings import VerificationSettings
from tests.test_documents import FakePDF


class SemanticImportTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.store = SQLiteWorkflowStore(root / "workflow.db")
        self.store.initialize()
        self.artifacts = LocalArtifactStore(root / "artifacts")
        run = replace(
            ResearchRun.create("Memory"),
            status=RunStatus.WAITING,
            current_stage=WorkflowStage.AWAITING_EVIDENCE_REVIEW,
        )
        self.store.create_run(run)
        self.run_id = run.run_id
        document = DocumentRecord.unavailable(
            run.run_id, "study", "https://example.test/study.pdf", "http_404"
        )
        self.store.put_document(document)
        text = "Reflective memory improves retrieval accuracy."
        for version in (1, 2):
            claim = AtomicClaim.create(
                run_id=run.run_id, draft_version=version, text=text,
                claim_type=ClaimType.FACTUAL, citation_keys=("study",),
                section="Results", paragraph_index=0, sentence_index=0,
                requires_citation=True,
            )
            self.store.replace_claims(run.run_id, version, (claim,))
            results = ClaimVerifier().verify((claim,), (document,), ())
            self.store.put_claim_verifications(results)
        self.claim_id = claim.claim_id
        self.verifier = ClaimVerifier()
        self.decision = EvidenceReviewDecision.create(
            run.run_id, claim.claim_id, "accept_risk", "Unavailable.", "reviewer",
            verification_fingerprints=(results[0].fingerprint,),
        )
        self.store.put_evidence_review_decision(self.decision)
        self.source = root / "study.pdf"
        self.source.write_bytes(b"%PDF-1.7\nreplacement")
        passage = "Results\n" + text + " Supporting evaluation details." * 25
        module = SimpleNamespace(open=lambda path: FakePDF([passage]))
        self.pdf = patch.dict("sys.modules", {"pdfplumber": module})
        self.pdf.start()
        self.addCleanup(self.pdf.stop)

    def _import(self, verifier=None):
        return DocumentImportService(
            self.store, self.artifacts, verifier=verifier
        ).import_pdf(self.run_id, "study", self.source)

    def _snapshot(self):
        root = self.artifacts.path_for(self.run_id, "documents").parent
        return (
            self.store.list_documents(self.run_id),
            self.store.list_evidence_chunks(self.run_id),
            self.store.list_claim_verifications(self.run_id),
            self.store.list_evidence_review_decisions(self.run_id),
            [e for e in self.store.list_events(self.run_id) if e.event_type == "document_imported"],
            {p: p.read_bytes() for p in root.rglob("*") if p.is_file()},
        )

    def _pin_hybrid(self):
        env = {
            "AGENT_BACKEND": "api", "AGENT_API_BASE_URL": "https://example.test/v1",
            "AGENT_API_KEY": "fixture", "AGENT_MODEL": "fixture",
            "CLAIM_VERIFICATION_MODE": "deterministic",
        }
        settings = VerificationSettings.from_env(env, "hybrid").public_dict()
        request = self.artifacts.write_json(
            self.run_id, "inputs/research_request.json",
            {"runtime_config": {"full_text_enabled": True, "verification": settings}},
        )
        self.store.append_event(
            self.run_id, "run_created",
            {"verification": settings, "request_sha256": request.sha256},
            WorkflowStage.CREATED,
        )
        return env

    def test_cancellation_stops_later_provider_calls(self):
        env = self._pin_hybrid()
        first = self.store.list_claims(self.run_id, draft_version=2)[0]
        second = AtomicClaim.create(
            run_id=self.run_id, draft_version=2, text="Memory improves retrieval.",
            claim_type=ClaimType.FACTUAL, citation_keys=("study",), section="Results",
            paragraph_index=0, sentence_index=1, requires_citation=True,
        )
        self.store.replace_claims(self.run_id, 2, (first, second))
        before = self._snapshot()[:5]

        def cancel(*args, **kwargs):
            run = self.store.get_run(self.run_id)
            self.store.update_run(replace(run, status=RunStatus.CANCELLED))
            return {"status": "uncertain", "reason": "Insufficient context.", "quotes": []}

        with (
            patch.dict("os.environ", env, clear=True),
            patch.object(OpenAIChatClient, "complete_json", side_effect=cancel) as call,
            self.assertRaisesRegex(ValueError, "cancelled"),
        ):
            self._import()
        call.assert_called_once()
        self.assertEqual(self._snapshot()[:5], before)
        self.assertFalse(self.artifacts.exists(self.run_id, "documents/study.pdf"))

    def test_saved_verifier_uses_staged_evidence_and_invalidates_old_decision(self):
        env = self._pin_hybrid()
        response = {
            "status": "uncertain", "reason": "Insufficient context.", "quotes": [],
        }
        before = self.store.list_claim_verifications(self.run_id)
        with (
            patch.dict("os.environ", env, clear=True),
            patch.object(OpenAIChatClient, "complete_json", return_value=response) as call,
        ):
            self._import()
        call.assert_called_once()
        self.assertEqual(
            call.call_args.kwargs["user_payload"]["chunks"][0]["chunk_id"],
            self.store.list_evidence_chunks(self.run_id)[0].chunk_id,
        )
        results = self.store.list_claim_verifications(self.run_id)
        self.assertEqual(len(results), 2)
        self.assertEqual([r for r in results if r.claim_id != self.claim_id],
                         [r for r in before if r.claim_id != self.claim_id])
        latest = next(r for r in results if r.claim_id == self.claim_id)
        self.assertTrue(latest.blocking)
        self.assertEqual(latest.audit["semantic_status"], "uncertain")
        self.assertFalse(self.decision.applies_to((latest.fingerprint,)))
        decisions = self.store.list_evidence_review_decisions(self.run_id)
        self.assertEqual(decisions, [self.decision])
        self.assertEqual(active_evidence_decisions(results, decisions), {})
        report = self.artifacts.read_json(self.run_id, "evidence/claim_verification.json")
        self.assertEqual(report["verifications"], [latest.to_dict()])
        events = self.store.list_events(self.run_id)
        self.assertEqual(
            [(e.stage, e.payload["agent_id"]) for e in events if e.event_type == "agent_usage"],
            [(WorkflowStage.CLAIM_VERIFICATION, "semantic_verifier")],
        )

    def test_legacy_run_never_opts_in_from_the_environment(self):
        with (
            patch.dict("os.environ", {"CLAIM_VERIFICATION_MODE": "hybrid"}, clear=True),
            patch.object(OpenAIChatClient, "complete_json") as call,
        ):
            self._import()
        call.assert_not_called()
        report = self.artifacts.read_json(self.run_id, "evidence/claim_verification.json")
        self.assertEqual(report["verification"]["mode"], "deterministic")

    def test_provider_failure_is_safe_and_leaves_live_evidence_untouched(self):
        self._import(self.verifier)
        before = self._snapshot()
        self.source.write_bytes(b"%PDF-1.7\nsecond")

        def fail(claims, documents, chunks):
            self.assertEqual(self._snapshot()[:5], before[:5])
            self.assertNotEqual(documents[0].document_id, before[0][0].document_id)
            self.assertEqual({c.document_id for c in chunks}, {documents[0].document_id})
            self.assertEqual(self.artifacts.read_bytes(self.run_id, "documents/study.pdf"),
                             b"%PDF-1.7\nreplacement")
            raise APIClientError("secret provider detail", code="timeout", retryable=True)

        verifier = Mock()
        verifier.verify.side_effect = fail
        with self.assertRaisesRegex(ValueError, "verification failed") as raised:
            self._import(verifier)
        self.assertNotIn("secret", str(raised.exception))
        self.assertEqual(self._snapshot(), before)

    def test_incomplete_verification_cannot_clear_the_gate(self):
        before = self._snapshot()
        with (
            patch.object(self.verifier, "verify", return_value=()),
            self.assertRaisesRegex(ValueError, "incomplete"),
        ):
            self._import(self.verifier)
        self.assertEqual(self._snapshot(), before)

    def test_error_after_verification_write_rolls_back_entire_switch(self):
        before = self._snapshot()
        replace_results = self.store.replace_claim_verifications

        def fail(*args, **kwargs):
            replace_results(*args, **kwargs)
            raise RuntimeError("after verdict write")

        with (
            patch.object(self.store, "replace_claim_verifications", side_effect=fail),
            self.assertRaisesRegex(RuntimeError, "after verdict write"),
        ):
            self._import(self.verifier)
        self.assertEqual(self._snapshot(), before)

    def test_publication_failure_restores_previous_files_and_database(self):
        self._import(self.verifier)
        before = self._snapshot()
        self.source.write_bytes(b"%PDF-1.7\nsecond")
        move = Path.replace

        def fail(path, target):
            if path.name == "latest_feedback.json":
                raise OSError("publication failed")
            return move(path, target)

        with (
            patch.object(Path, "replace", fail),
            self.assertRaisesRegex(OSError, "publication failed"),
        ):
            self._import(self.verifier)
        self.assertEqual(self._snapshot(), before)

    def _interrupt_publication(self):
        move = Path.replace

        def interrupt(path, target):
            move(path, target)
            if path.name == "index_manifest.json":
                raise InterruptedError("interrupted publication")

        # Simulate process loss: SQLite rolls back but no Python recovery runs.
        with (
            patch.object(Path, "replace", interrupt),
            patch.object(publication, "reconcile"),
            self.assertRaises(InterruptedError),
        ):
            self._import(self.verifier)

    def test_export_reconciles_interrupted_import_before_collecting_files(self):
        original = self._import(self.verifier)
        before = self._snapshot()
        self.source.write_bytes(b"%PDF-1.7\nsecond")
        self._interrupt_publication()
        output = self.source.with_suffix(".zip")
        export_audit_bundle(self.store, self.artifacts, self.run_id, output)
        self.assertEqual(self._snapshot(), before)
        with ZipFile(output) as archive:
            manifest = json.loads(archive.read("audit/manifest.json"))
            index = json.loads(archive.read("artifacts/evidence/index_manifest.json"))
            self.assertEqual(manifest["documents"], [original.to_dict()])
            self.assertEqual(index["documents"][0]["document_id"], original.document_id)
            self.assertEqual(archive.read("artifacts/documents/study.pdf"), b"%PDF-1.7\nreplacement")

    def test_recovery_restores_partial_publication_before_next_import(self):
        self._import(self.verifier)
        before = self._snapshot()
        self.source.write_bytes(b"%PDF-1.7\nsecond")
        self._interrupt_publication()
        self.assertEqual(self.artifacts.read_bytes(self.run_id, "documents/study.pdf"),
                         self.source.read_bytes())
        self.source.unlink()
        with self.assertRaises(FileNotFoundError):
            self._import(self.verifier)
        self.assertEqual(self._snapshot(), before)
        recover_import(self.store, self.artifacts, self.run_id)
        self.assertEqual(self._snapshot(), before)

    def test_recovery_removes_uncommitted_first_import(self):
        before = self._snapshot()
        self._interrupt_publication()
        recover_import(self.store, self.artifacts, self.run_id)
        self.assertEqual(self._snapshot(), before)

    def test_recovery_preserves_committed_same_pdf_after_interrupted_cleanup(self):
        original = self._import(self.verifier)
        with (
            patch.object(publication, "_retire", side_effect=InterruptedError),
            self.assertRaises(InterruptedError),
        ):
            self._import(self.verifier)
        current = self.store.get_document(self.run_id, "study")
        self.assertNotEqual(current.document_id, original.document_id)
        self.assertEqual(current.sha256, original.sha256)
        recover_import(self.store, self.artifacts, self.run_id)
        self.assertEqual(self.store.get_document(self.run_id, "study"), current)
        parsed = self.artifacts.read_json(self.run_id, "evidence/parsed/study.json")
        self.assertEqual(parsed["document"], current.to_dict())
        self.assertFalse(self.artifacts.path_for(self.run_id, publication._PENDING).exists())

    def test_recovery_refuses_corrupt_backup_without_partial_restore(self):
        self._import(self.verifier)
        self.source.write_bytes(b"%PDF-1.7\nsecond")
        self._interrupt_publication()
        pending = self.artifacts.path_for(self.run_id, publication._PENDING)
        (pending / "documents/study.pdf.bak").write_bytes(b"damaged")
        interrupted = self._snapshot()
        output = self.source.with_suffix(".zip")
        with self.assertRaisesRegex(ValueError, "recovery failed"):
            export_audit_bundle(self.store, self.artifacts, self.run_id, output, include_pdfs=False)
        self.assertFalse(output.exists())
        with self.assertRaisesRegex(ValueError, "recovery failed"):
            self._import(self.verifier)
        self.assertEqual(self._snapshot(), interrupted)

    def test_cancellation_during_verification_prevents_switch(self):
        self._import(self.verifier)
        before = self._snapshot()
        self.source.write_bytes(b"%PDF-1.7\nsecond")
        verify = self.verifier.verify

        def cancel(*args):
            run = self.store.get_run(self.run_id)
            self.store.update_run(replace(run, status=RunStatus.CANCELLED))
            return verify(*args)

        with (
            patch.object(self.verifier, "verify", side_effect=cancel),
            self.assertRaisesRegex(ValueError, "cancelled"),
        ):
            self._import(self.verifier)
        self.assertEqual(self.store.get_run(self.run_id).status, RunStatus.CANCELLED)
        self.assertEqual(self._snapshot(), before)
