"""Evidence gate crash boundaries, using only a temporary workflow store."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.literature_review.models import (
    ResearchRun, RunStatus, StageCheckpoint, WorkflowStage as Stage, utc_now_iso,
)
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore
from src.literature_review.workflow import PersistentWorkflowEngine


class EvidenceTransitionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.store = SQLiteWorkflowStore(root / "workflow.db")
        self.artifacts = LocalArtifactStore(root / "artifacts")
        self.engine = PersistentWorkflowEngine(self.store, self.artifacts, {})
        self.corpus = root / "seed.json"
        self.corpus.write_text("[]", encoding="utf-8")

    def gate(self, ids, *, revision=False):
        run = replace(ResearchRun.create("Memory"), current_stage=Stage.AWAITING_EVIDENCE_REVIEW)
        self.store.create_run(run)
        self.artifacts.write_json(run.run_id, "inputs/research_request.json", {
            "corpus_path": str(self.corpus),
        })
        self.artifacts.write_json(run.run_id, "evidence/revision_feedback.json", {
            "revision_request_ids": ids, "requires_revision": revision,
        })
        return run

    def propose(self, run, ids):
        self.store.append_event(run.run_id, "research_proposed", {
            "plan_id": "proposal", "decision_ids": ids, "round": 1,
        }, run.current_stage)

    def checkpoint(self, run, destination):
        path = "evidence/revision_feedback.json"
        self.store.put_checkpoint(StageCheckpoint(
            run.run_id, run.current_stage, self.engine._input_fingerprint(run),
            {path: self.artifacts.hash_file(run.run_id, path)}, "completed",
            utc_now_iso(), destination,
        ))

    def test_interrupt_after_event_insert_rolls_back_run_and_both_journals(self):
        for fail_at in ("stage_transition", "run_waiting"):
            with self.subTest(fail_at=fail_at):
                ids = ["revision", "search"]
                run = self.gate(ids, revision=True)
                self.propose(run, ids)
                self.checkpoint(run, Stage.AWAITING_RESEARCH_APPROVAL)
                before = self.store.latest_workbench_event_id()
                insert = self.store._insert_event

                def interrupt(connection, run_id, kind, payload, stage):
                    event = insert(connection, run_id, kind, payload, stage)
                    if kind == fail_at:
                        raise KeyboardInterrupt
                    return event

                with patch.object(self.store, "_insert_event", side_effect=interrupt):
                    with self.assertRaises(KeyboardInterrupt):
                        self.engine._advance(run, Stage.AWAITING_RESEARCH_APPROVAL)

                reopened = SQLiteWorkflowStore(self.store.path)
                self.assertEqual(reopened.get_run(run.run_id), run)
                self.assertEqual(reopened.latest_workbench_event_id(), before)
                self.assertEqual([e.event_type for e in reopened.list_events(run.run_id)],
                                 ["research_proposed"])
                restarted = PersistentWorkflowEngine(reopened, self.artifacts, {})
                result = restarted.resume(run.run_id)
                self.assertEqual(result.current_stage, Stage.AWAITING_RESEARCH_APPROVAL)
                self.assertEqual(result.status, RunStatus.WAITING)
                self.assertEqual(result.revision_count, 1)
                events = reopened.list_events(run.run_id)
                self.assertEqual([e.event_type for e in events[-3:]],
                                 ["stage_checkpoint_reused", "stage_transition", "run_waiting"])
                self.assertEqual(events[-2].payload["consumed_evidence_decisions"], ids)

    def test_revision_exit_cannot_commit_twice(self):
        run = self.gate(["revision"], revision=True)
        advanced = self.engine._advance(run, Stage.DRAFTING)
        self.assertEqual(self.engine._advance(run, Stage.DRAFTING), advanced)
        self.assertEqual(advanced.revision_count, 1)
        transition, = self.store.list_events(run.run_id)
        self.assertEqual(transition.payload["consumed_evidence_decisions"], ["revision"])

    def test_cancelled_gate_does_not_consume_decisions(self):
        run = self.gate(["revision"], revision=True)
        cancelled = self.engine.cancel(run.run_id)
        self.assertEqual(self.engine._advance(run, Stage.DRAFTING), cancelled)
        self.assertEqual([e.event_type for e in self.store.list_events(run.run_id)],
                         ["run_cancelled"])

    def test_open_auto_proposal_advances_without_revision(self):
        run = self.gate(["search"])
        self.propose(run, ["search"])
        result = self.engine._advance(run, Stage.SUPPLEMENTAL_DISCOVERY)
        self.assertEqual(result.current_stage, Stage.SUPPLEMENTAL_DISCOVERY)
        self.assertEqual(result.status, RunStatus.ACTIVE)
        self.assertEqual(result.revision_count, 0)
        receipt = self.store.list_events(run.run_id)[-1]
        self.assertEqual(receipt.payload["consumed_evidence_decisions"], ["search"])

    def test_mismatched_proposal_never_consumes_an_unrelated_request(self):
        run = self.gate(["other"])
        self.propose(run, ["search"])
        result = self.engine._advance(run, Stage.SUPPLEMENTAL_DISCOVERY)
        self.assertEqual(result.current_stage, Stage.AWAITING_EVIDENCE_REVIEW)
        self.assertEqual(result.status, RunStatus.WAITING)
        self.assertEqual([e.event_type for e in self.store.list_events(run.run_id)],
                         ["research_proposed", "run_waiting"])

    def test_already_consumed_proposal_does_not_get_a_second_receipt(self):
        run = self.gate(["search"])
        self.propose(run, ["search"])
        self.engine._advance(run, Stage.SUPPLEMENTAL_DISCOVERY)
        # A later identical draft reaches review with a stale outbound checkpoint.
        returned = replace(run, updated_at=utc_now_iso())
        self.store.update_run(returned)
        self.checkpoint(returned, Stage.SUPPLEMENTAL_DISCOVERY)
        result = self.engine.resume(run.run_id)
        self.assertEqual(result.current_stage, Stage.AWAITING_EVIDENCE_REVIEW)
        self.assertEqual(result.status, RunStatus.WAITING)
        transitions = [e for e in self.store.list_events(run.run_id)
                       if e.event_type == "stage_transition"]
        self.assertEqual(len(transitions), 1)

    def test_closed_legacy_proposal_cannot_reopen_from_checkpoint(self):
        for kind, action, destination in (
            ("research_decided", "approve", Stage.AWAITING_RESEARCH_APPROVAL),
            ("research_decided", "decline", Stage.AWAITING_RESEARCH_APPROVAL),
            ("research_stopped", "timeout", Stage.SUPPLEMENTAL_DISCOVERY),
            ("research_search_started", "started", Stage.SUPPLEMENTAL_DISCOVERY),
        ):
            with self.subTest(kind=kind, action=action):
                ids = ["revision", "search"]
                run = self.gate(ids, revision=True)
                self.propose(run, ids)
                self.store.append_event(run.run_id, kind, {
                    "plan_id": "proposal", "action": action, "reason": action,
                }, destination)
                self.checkpoint(run, destination)
                result = self.engine.resume(run.run_id)
                self.assertEqual(result.status, RunStatus.WAITING)
                self.assertEqual(result.current_stage, Stage.AWAITING_EVIDENCE_REVIEW)
                self.assertEqual(result.revision_count, run.revision_count)
                self.assertIsNone(self.store.get_checkpoint(run.run_id, run.current_stage))
                receipt, waiting = self.store.list_events(run.run_id)[-2:]
                self.assertTrue(receipt.payload["recovered"])
                self.assertEqual(receipt.payload["consumed_evidence_decisions"], ids)
                self.assertNotIn("revision_count", receipt.payload)
                self.assertEqual(waiting.stage, Stage.AWAITING_EVIDENCE_REVIEW)
