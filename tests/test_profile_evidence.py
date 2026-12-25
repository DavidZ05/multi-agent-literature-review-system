from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.literature_review.documents import AcquisitionResult, DocumentAcquirer, DocumentRecord
from src.literature_review.models import RunStatus, WorkflowStage
from src.literature_review.planning import ResearchPlanner
from src.literature_review.runtime import build_engine
from src.literature_review.storage import SQLiteWorkflowStore
from src.literature_review.verification import (
    ClaimExtractor, ClaimVerifier, EvidenceReviewDecision, VerificationStatus,
)
from src.literature_review.workflow import ClaimVerificationHandler, EvidenceReviewGateHandler, StageContext


class ProfileEvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.seed = root / "seed.json"
        self.seed.write_text(json.dumps([{
            "title": "Irrigation in dry climates", "citation_key": "lee2025",
            "authors": ["A. Lee"], "year": 2025, "venue": "Fixture",
            "url": "https://example.test/irrigation", "category": "Irrigation",
            "tags": ["irrigation"], "contribution": "Reports water usage across farms.",
            "evidence": "metadata only",
        }]), encoding="utf-8")
        self.profile = replace(ResearchPlanner().plan("Irrigation"),
                               inclusion_criteria=("Studies published after 2010.",))
        self.store = SQLiteWorkflowStore(root / "db")
        self.engine = build_engine(self.store, root / "artifacts", full_text_enabled=True,
                                   environment={}, review_profile=self.profile)

    def start(self):
        def unavailable(run_id, paper, artifacts):
            return AcquisitionResult(
                DocumentRecord.unavailable(run_id, paper["citation_key"], paper["url"], "no_pdf"),
                False,
            )
        with patch.object(DocumentAcquirer, "acquire", side_effect=unavailable):
            return self.engine.start(self.profile.topic, self.seed)

    def test_planning_text_and_bibliography_do_not_block_documented_risk(self):
        run = self.start()
        self.assertEqual(run.current_stage, WorkflowStage.AWAITING_EVIDENCE_REVIEW)
        claims = self.store.list_claims(run.run_id)
        self.assertFalse(any(c.section == "References" for c in claims))
        results = self.store.list_claim_verifications(run.run_id)
        self.assertEqual({r.status for r in results}, {VerificationStatus.FULL_TEXT_UNAVAILABLE})
        for claim_id in {r.claim_id for r in results}:
            self.store.put_evidence_review_decision(EvidenceReviewDecision.create(
                run.run_id, claim_id, "accept_risk", "Full text unavailable", "test",
                verification_fingerprints=tuple(r.fingerprint for r in results if r.claim_id == claim_id),
            ))
        self.assertEqual(self.engine.resume(run.run_id).status, RunStatus.COMPLETED)

    def test_mixed_decisions_only_forward_requested_revisions(self):
        paper, = json.loads(self.seed.read_text(encoding="utf-8"))
        self.seed.write_text(json.dumps([paper, {
            **paper, "citation_key": "kim2024", "title": "Irrigation trials",
            "contribution": "Compares field irrigation methods.",
            "url": "https://example.test/trials",
        }]), encoding="utf-8")
        run = self.start()
        results = self.store.list_claim_verifications(run.run_id)
        ids = sorted({r.claim_id for r in results if r.blocking})
        self.assertGreaterEqual(len(ids), 2)
        for claim_id in ids:
            action = "require_revision" if claim_id == ids[0] else "accept_risk"
            self.store.put_evidence_review_decision(EvidenceReviewDecision.create(
                run.run_id, claim_id, action, "Full text unavailable", "test",
                verification_fingerprints=tuple(r.fingerprint for r in results if r.claim_id == claim_id),
            ))
        artifacts = self.engine.artifact_store
        context = StageContext(run, artifacts, self.store, self.seed, self.engine.runtime_config, lambda: False)
        outcome = EvidenceReviewGateHandler()(context)
        self.assertEqual(outcome.next_stage, WorkflowStage.DRAFTING)
        feedback = outcome.output_artifacts["evidence/revision_feedback.json"]
        self.assertEqual({issue["claim_id"] for issue in feedback["issues"]}, {ids[0]})
        original = artifacts.read_json(run.run_id, "evidence/latest_feedback.json")
        self.assertEqual({issue["claim_id"] for issue in original["issues"]}, set(ids))

    def test_empty_verification_never_accepts(self):
        self.assertFalse(ClaimVerifier().report([], [])["accepted"])
        run = self.start()
        artifacts = self.engine.artifact_store
        artifacts.write_text(run.run_id, "final/survey.md", "~~~\nReports 12% [lee2025].\n~~~")
        context = StageContext(run, artifacts, self.store, self.seed, self.engine.runtime_config, lambda: False)
        with self.assertRaisesRegex(ValueError, "no verifiable claims"):
            ClaimVerificationHandler()(context)

    def test_only_approved_scope_is_exempt_and_body_citation_prefix_is_checked(self):
        run = self.start()
        body = (
            "**Include:** Studies published after 2010.\n\n"
            "**Include:** Studies published after 2099.\n\n"
            "[lee2025] Reports a gain of 99%.\n\n"
            "## References\n- [lee2025] A. Lee (2025).\n| 2025 | Lee |"
        )
        claims = ClaimExtractor().extract(run.run_id, body, draft_version=1, review_profile=self.profile)
        factual = [c.text for c in claims if c.requires_citation]
        self.assertEqual(factual, ["**Include:** Studies published after 2099.",
                                   "[lee2025] Reports a gain of 99%."])
