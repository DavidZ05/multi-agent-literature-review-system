"""Exercise the evidence gates with SQLite and local fixture providers only."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from src.literature_review.discovery.budget import ResearchBudget
from src.literature_review.evaluation import _evidence_summary
from src.literature_review.models import RunStatus, WorkflowStage as Stage
from src.literature_review.runtime import build_engine, load_resume_verification_mode
from src.literature_review.storage import SQLiteWorkflowStore
from src.literature_review.verification import ClaimExtractor, ClaimVerifier, EvidenceReviewDecision
from src.literature_review.verification.factory import load_verifier
from src.literature_review.verification.feedback import current_decisions, validate_decision
from src.literature_review.verification.models import VerificationStatus as Status
from src.literature_review.verification.settings import VerificationSettings
from src.literature_review.workflow import (
    DocumentAcquisitionHandler, EvidenceIndexingHandler, PersistentWorkflowEngine,
)
from src.literature_review.workflow.research_loop import decide_research, research_progress
from src.literature_review.workflow.research_stages import review_queries
from tests.test_evidence_workflow import (
    FixtureAcquirer, FixtureParser, FeedbackAwareOrchestrator, paper_record,
)
from tests.test_semantic_agent import DEDICATED


def _answer(role, *, user_payload, system_prompt):
    return {"status": "supported", "reason": "Reported directly.",
            "quotes": [user_payload["chunks"][0]]}


class GapWriter(FeedbackAwareOrchestrator):
    def run(self, **kwargs):
        result = super().run()
        if not self.initial_review_feedback:
            (self.output_dir / "survey.md").write_text(
                "## Results\nThe system improved legal accuracy [memorypaper].", encoding="utf-8",
            )
        return result


class FixtureWriter(FeedbackAwareOrchestrator):
    def run(self, **kwargs):
        result = super().run()
        (self.output_dir / "survey.md").write_text(
            "## Results\nReflective memory improved evaluation accuracy [memorypaper]. "
            "Reflective memory reduced repeated errors [memorypaper].", encoding="utf-8",
        )
        return result


class VerificationPipelineTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.corpus = self.root / "seed.json"
        self.corpus.write_text(json.dumps([paper_record()]), encoding="utf-8")
        self.store = SQLiteWorkflowStore(self.root / "db")
        self.client = Mock()
        self.client.complete_json.side_effect = _answer

    def engine(self, mode="hybrid", *, manual=False, env=None):
        built = build_engine(
            self.store, self.root / "artifacts", full_text_enabled=True,
            verification_mode=mode, api_client=self.client,
            environment=env if env is not None else DEDICATED,
        )
        config = dict(built.runtime_config)
        handlers = dict(built.handlers)
        handlers[Stage.ACQUIRING_DOCUMENTS] = DocumentAcquisitionHandler(FixtureAcquirer())
        handlers[Stage.INDEXING_EVIDENCE] = EvidenceIndexingHandler(FixtureParser())
        handlers[Stage.DRAFTING].orchestrator_factory = FixtureWriter
        if manual:
            config["research_budget"] = ResearchBudget(mode="manual", max_rounds=1).to_dict()
            handlers[Stage.AWAITING_RESEARCH_APPROVAL] = review_queries
        return PersistentWorkflowEngine(self.store, built.artifact_store, handlers, runtime_config=config)

    def test_provider_interruption_reuses_only_verified_assessments(self):
        calls = []

        def interrupt(*args, **kwargs):
            calls.append(kwargs["user_payload"]["claim"])
            if len(calls) == 2:
                raise TimeoutError("sensitive detail")
            return _answer(*args, **kwargs)

        self.client.complete_json.side_effect = interrupt
        engine = self.engine()
        run = engine.start("Memory", self.corpus)
        self.assertEqual(run.status, RunStatus.RETRY_WAIT)
        self.assertEqual(load_resume_verification_mode(engine.artifact_store, run.run_id), "hybrid")
        with self.assertRaisesRegex(ValueError, "verification"):
            self.engine("deterministic").resume(run.run_id)
        with self.assertRaisesRegex(ValueError, "verification"):
            self.engine(env={**DEDICATED, "EVIDENCE_TOP_K": "1"}).resume(run.run_id)
        done = self.engine().resume(run.run_id)
        self.assertEqual(done.status, RunStatus.COMPLETED)
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[1], calls[2])
        self.assertNotEqual(calls[0], calls[1])
        self.assertNotIn("verifier-secret", str(self.store.list_events(run.run_id)))
        self.assertNotIn("sensitive detail", str(self.store.list_events(run.run_id)))
        with patch.dict("os.environ", DEDICATED, clear=True):
            verifier = load_verifier(self.store, engine.artifact_store, run.run_id)
            self.assertEqual(verifier.settings.mode, "hybrid")

    def test_changed_settings_cannot_enable_import_or_resume(self):
        engine = self.engine("deterministic")
        self.client.complete_json.side_effect = AssertionError("unexpected provider call")
        engine.handlers[Stage.DRAFTING].orchestrator_factory = FeedbackAwareOrchestrator
        run = engine.start("Memory", self.corpus)
        path = "inputs/research_request.json"
        request = engine.artifact_store.read_json(run.run_id, path)
        request["runtime_config"]["verification"] = VerificationSettings.from_env(DEDICATED, "hybrid").public_dict()
        engine.artifact_store.write_json(run.run_id, path, request)
        with self.assertRaisesRegex(ValueError, "verification"):
            self.engine().resume(run.run_id)
        with self.assertRaisesRegex(ValueError, "verification"):
            load_verifier(self.store, engine.artifact_store, run.run_id)

    def test_search_requires_separate_decision_and_is_consumed_on_decline(self):
        engine = self.engine("deterministic", manual=True)
        engine.handlers[Stage.DRAFTING].orchestrator_factory = GapWriter
        run = engine.start("Memory", self.corpus)
        rid = run.run_id
        self.assertEqual(run.current_stage, Stage.AWAITING_EVIDENCE_REVIEW)
        result, = self.store.list_claim_verifications(rid)
        decision = EvidenceReviewDecision.create(
            rid, result.claim_id, "request_search", "private reason", "tester",
            verification_fingerprints=(result.fingerprint,),
        )
        self.store.put_evidence_review_decision(decision)
        self.assertEqual(engine.resume(rid).current_stage, Stage.AWAITING_RESEARCH_APPROVAL)
        plan = research_progress(self.store, rid)["pending_plan"]
        self.assertNotIn("private reason", str(plan))
        self.assertNotIn("legal", str(plan))
        self.assertFalse(current_decisions(self.store, rid, [result], [decision]))
        decide_research(self.store, rid, plan_id=plan["plan_id"], action="decline")
        done = engine.resume(rid)
        self.assertEqual(done.status, RunStatus.COMPLETED)
        self.assertEqual(done.revision_count, 0)
        self.assertEqual(len(research_progress(self.store, rid)["rounds"]), 1)

    def test_survey_swap_cannot_reuse_old_evidence_or_send_edited_text(self):
        engine = self.engine()
        engine.handlers[Stage.DRAFTING].orchestrator_factory = GapWriter
        run = engine.start("Memory", self.corpus)
        self.assertEqual(run.current_stage, Stage.AWAITING_EVIDENCE_REVIEW)
        before = self.client.complete_json.call_count
        engine.artifact_store.write_text(run.run_id, "final/survey.md", "Unexpected local change.")
        with self.assertRaisesRegex(ValueError, "survey changed"):
            engine.resume(run.run_id)
        self.assertEqual(self.client.complete_json.call_count, before)
        self.assertEqual(self.store.get_run(run.run_id).status, RunStatus.WAITING)

    def test_exhaustion_blocks_saving_a_search_request(self):
        engine = self.engine("deterministic")
        engine.handlers[Stage.DRAFTING].orchestrator_factory = GapWriter
        run = engine.start("Memory", self.corpus)
        items = self.store.list_claim_verifications(run.run_id)
        state = research_progress(self.store, run.run_id)
        state["budget"] = ResearchBudget(mode="manual", timeout_minutes=1, max_cost_usd=1).to_dict()
        for elapsed, cost in ((60000, 0), (100, None), (100, 1)):
            state["usage"].update(active_ms=elapsed, cost_usd=cost)
            with self.assertRaisesRegex(ValueError, "budget exhausted"):
                validate_decision("request_search", items, state)

    def test_literal_but_unrelated_quote_is_not_enough(self):
        def irrelevant(*args, **kwargs):
            answer = _answer(*args, **kwargs)
            answer["quotes"] = [dict(answer["quotes"][0], text="later agent trials")]
            return answer

        self.client.complete_json.side_effect = irrelevant
        run = self.engine().start("Memory", self.corpus)
        self.assertEqual(run.current_stage, Stage.AWAITING_EVIDENCE_REVIEW)
        self.assertTrue(all(v.blocking for v in self.store.list_claim_verifications(run.run_id)))

    def test_omitted_percentage_is_not_grounded(self):
        engine = self.engine("hybrid_adjudication")
        engine.handlers[Stage.DRAFTING].orchestrator_factory = FeedbackAwareOrchestrator
        run = engine.start("Memory", self.corpus)
        result, = self.store.list_claim_verifications(run.run_id)
        self.assertTrue(result.blocking)
        self.assertTrue(result.audit["invalid_response"])

    def test_adjudication_cannot_override_a_local_failure(self):
        engine = self.engine("hybrid_adjudication")
        engine.handlers[Stage.DRAFTING].orchestrator_factory = GapWriter
        run = engine.start("Memory", self.corpus)
        self.assertEqual(run.current_stage, Stage.AWAITING_EVIDENCE_REVIEW)
        result, = self.store.list_claim_verifications(run.run_id)
        self.assertTrue(result.blocking)
        self.assertEqual(result.audit["adjudication_status"], "supported")
        self.assertNotEqual(result.status, Status.SUPPORTED)
        self.assertEqual(self.client.complete_json.call_count, 2)
        with self.assertRaises(ValueError):
            validate_decision("acknowledge_conflict", [result], {})

    def test_conflicts_are_blocking_but_individual_support_is_preserved(self):
        run = self.engine("deterministic").start("Memory", self.corpus)
        doc, = self.store.list_documents(run.run_id)
        chunk = self.store.list_evidence_chunks(run.run_id)[0]
        other = replace(doc, citation_key="other", document_id="doc_" + "a" * 32)
        claims = ClaimExtractor().extract(run.run_id,
            "Memory increased accuracy [memorypaper]. Memory decreased accuracy [other].",
            draft_version=1)
        chunks = [replace(chunk, text="Memory increased accuracy."),
                  replace(chunk, citation_key="other", document_id=other.document_id,
                          text="Memory decreased accuracy.", chunk_id="chunk_" + "a" * 32)]
        verifier = ClaimVerifier()
        results = verifier.verify(claims, [doc, other], chunks)
        self.assertEqual(len(results), 2)
        report = verifier.report(claims, results)
        self.assertEqual(report["metrics"]["conflict_count"], 2)
        self.assertFalse(report["accepted"])
        for item in results:
            self.assertTrue(item.blocking)
            self.assertEqual(item.status, Status.SUPPORTED)
            validate_decision("acknowledge_conflict", [item], {})
            with self.assertRaises(ValueError):
                validate_decision("accept_risk", [item], {})
        compact = _evidence_summary({"claim_verification": report, "human_review": {
            "status": "accepted_with_acknowledged_conflict", "reason": "private",
        }})
        self.assertNotIn("private", str(compact))
        self.assertNotIn("Memory increased", str(compact))
