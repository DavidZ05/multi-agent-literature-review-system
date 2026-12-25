"""Exercise supplemental discovery with the real scheduler and an offline provider."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.literature_review.discovery import ApprovalService
from src.literature_review.discovery.budget import ResearchBudget
from src.literature_review.models import CandidateStatus, RunStatus, WorkflowStage
from src.literature_review.planning import ResearchPlanner, resolve_plan_corpus
from src.literature_review.plugins import ProviderRegistry
from src.literature_review.runtime import build_engine, load_resume_budget, retry_discovery
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore
from src.literature_review.workflow.research_loop import decide_research, research_progress
from src.literature_review.workflow.engine import PersistentWorkflowEngine
from tests.test_profile_workflow import TopicProvider


class RoundProvider(TopicProvider):
    def search(self, query):
        result = super().search(query)
        n = len(self.queries)
        if n <= 1 or self.scenario == "duplicate":
            return result
        if self.scenario == "failure":
            raise RuntimeError("no network")
        title = "Salinity" if self.scenario == "resolve" else "Additional irrigation trials"
        paper = replace(
            result.papers[0], provider_id=str(10 + n), title=f"{title} fieldwork {n}",
            doi=f"10.1000/field.{n}", source_url=f"https://example.test/new/{n}",
        )
        return replace(result, papers=(paper,))


class ResearchLoopTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = SQLiteWorkflowStore(Path(tmp.name) / "db")
        self.artifacts = LocalArtifactStore(Path(tmp.name) / "artifacts")
        self.profile = replace(
            ResearchPlanner().plan("Irrigation"), queries=("Irrigation",),
            keywords=("salinity",), questions=("Irrigation salinity?",),
        )
        self.seed = resolve_plan_corpus(self.profile, None, True)
        self.provider = RoundProvider(self.profile.topic)
        self.provider.scenario = "resolve"
        self.registry = ProviderRegistry()
        self.registry.register("fixture", lambda ctx: self.provider)
        self.budget = ResearchBudget(mode="manual", max_queries=1)

    def engine(self):
        return build_engine(
            self.store, self.artifacts.root, environment={}, discovery_enabled=True,
            review_profile=self.profile, research_budget=self.budget,
            provider_registry=self.registry, providers=("fixture",),
        )

    def progress(self):
        return research_progress(self.store, self.rid)

    def approve_all(self, reject=False):
        service = ApprovalService(self.store)
        for paper in self.store.list_candidates(self.rid, status=CandidateStatus.PENDING):
            if reject:
                service.reject(self.rid, paper.candidate_id, reason="Out of scope")
            else:
                service.approve(
                    self.rid, paper.candidate_id, reason="On topic", category="Fieldwork",
                    contribution="Reports field irrigation measurements.", tags=("field",),
                )

    def start(self):
        run = self.engine().start(self.profile.topic, self.seed)
        self.rid = run.run_id
        self.assertEqual(run.current_stage, WorkflowStage.AWAITING_CORPUS_APPROVAL)
        self.approve_all()
        return self.engine().resume(self.rid)

    def decide(self, action):
        proposal = self.progress()["pending_plan"]
        decide_research(self.store, self.rid, plan_id=proposal["plan_id"], action=action)

    def test_manual_resume_distinct_gates_and_real_draft(self):
        self.assertEqual(self.start().current_stage, WorkflowStage.AWAITING_RESEARCH_APPROVAL)
        self.assertEqual(load_resume_budget(self.artifacts, self.rid), self.budget)
        pending = self.progress()["pending_plan"]
        self.assertEqual(pending["round"], 1)
        self.assertEqual(self.engine().resume(self.rid).status, RunStatus.WAITING)
        self.assertEqual(self.provider.queries, ["Irrigation"])
        with self.assertRaises(ValueError):
            decide_research(self.store, self.rid, plan_id="stale", action="approve")
        self.decide("approve")
        with self.assertRaises(ValueError):
            decide_research(self.store, self.rid, plan_id=pending["plan_id"], action="decline")
        self.assertEqual(self.engine().resume(self.rid).current_stage, WorkflowStage.AWAITING_CORPUS_APPROVAL)
        self.assertEqual(self.provider.queries[1:], pending["queries"])
        self.assertFalse(self.artifacts.exists(self.rid, "final/survey.md"))
        with self.assertRaisesRegex(ValueError, "supplemental"):
            retry_discovery(self.store, self.artifacts.root, self.rid,
                            providers=("fixture",), max_results=5, provider_registry=self.registry)
        self.approve_all()
        done = self.engine().resume(self.rid)
        self.assertEqual(done.status, RunStatus.COMPLETED)
        self.assertEqual((done.corpus_version, done.revision_count), (2, 0))
        body = self.artifacts.read_text(self.rid, "final/survey.md").split("## References")[0]
        self.assertIn("Salinity fieldwork", body)
        state = self.progress()
        self.assertEqual(state["rounds"][0]["added_papers"], 1)
        self.assertIn("salinity", state["rounds"][0]["resolved_gaps"])
        self.assertGreater(state["usage"]["calls"], 0)
        self.assertEqual(state["usage"]["cost_usd"], 0)
        self.assertEqual(self.engine().resume(self.rid), done)
        self.assertEqual(len(self.provider.queries), 2)

    def test_decline_stays_on_current_corpus(self):
        self.start()
        self.decide("decline")
        done = self.engine().resume(self.rid)
        self.assertEqual(done.status, RunStatus.COMPLETED)
        self.assertEqual(self.progress()["stop_reason"], "declined")
        self.assertEqual(len(self.provider.queries), 1)
        self.assertTrue(self.artifacts.exists(self.rid, "research/summary.json"))

    def interrupt_after_event(self, event_name):
        original = self.store.append_event

        def append(rid, name, payload, stage=None):
            event = original(rid, name, payload, stage)
            if name == event_name:
                raise KeyboardInterrupt
            return event

        with patch.object(self.store, "append_event", side_effect=append):
            with self.assertRaises(KeyboardInterrupt):
                self.start()

    def test_proposal_recovery_never_repeats_writer_or_cycles_on_decline(self):
        self.interrupt_after_event("research_proposed")
        with patch("src.literature_review.orchestrator.Orchestrator.run",
                   side_effect=AssertionError("should reuse the proposal")):
            self.assertEqual(self.engine().resume(self.rid).current_stage,
                             WorkflowStage.AWAITING_RESEARCH_APPROVAL)
        self.decide("decline")
        self.assertEqual(self.engine().resume(self.rid).status, RunStatus.COMPLETED)
        self.assertEqual(len(self.progress()["rounds"]), 1)

    def test_auto_proposal_recovery_exits_duplicate_only_round(self):
        self.budget = replace(self.budget, mode="auto")
        self.provider.scenario = "duplicate"
        self.interrupt_after_event("research_proposed")
        advance = PersistentWorkflowEngine._advance
        seen = []

        def bounded(engine, run, stage, *args):
            seen.append(stage)
            if len(seen) > 4:
                raise AssertionError("research checkpoint cycle")
            return advance(engine, run, stage, *args)

        with patch.object(PersistentWorkflowEngine, "_advance", bounded):
            self.assertEqual(self.engine().resume(self.rid).status, RunStatus.COMPLETED)
        self.assertEqual(self.progress()["stop_reason"], "no_new_evidence")

    def test_screening_receipt_preserves_original_artifacts_on_interrupt(self):
        self.budget = replace(self.budget, mode="auto")
        self.interrupt_after_event("research_screened")
        receipt = next(e.payload for e in self.store.list_events(self.rid)
                       if e.event_type == "research_screened")
        current = self.engine().resume(self.rid)
        self.assertEqual(current.current_stage, WorkflowStage.AWAITING_CORPUS_APPROVAL)
        self.assertEqual(len(self.provider.queries), 2)
        checkpoint = self.store.get_checkpoint(self.rid, WorkflowStage.SUPPLEMENTAL_DISCOVERY)
        self.assertEqual(dict(checkpoint.output_artifact_hashes), receipt["outputs"])
        self.assertIn("discovery/screening_summary.json", receipt["outputs"])
        self.assertTrue(any("attempts/" in p for p in receipt["outputs"]))

    def test_seed_is_pinned_during_supplemental_research(self):
        self.seed = self.artifacts.root.parent / "seed.json"
        self.seed.write_text("[]", encoding="utf-8")
        self.start()
        self.seed.write_text("[ ]", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "seed corpus changed"):
            self.engine().resume(self.rid)

    def test_analysis_replay_preserves_evidence_improvement(self):
        self.budget = replace(self.budget, mode="auto")
        self.start()
        self.approve_all()
        original = self.store.append_event

        def interrupt(rid, name, payload, stage=None):
            event = original(rid, name, payload, stage)
            if name == "research_analysis":
                raise KeyboardInterrupt
            return event

        with patch.object(self.store, "append_event", side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.engine().resume(self.rid)
        improvement = self.progress()["rounds"][-1]["resolved_gaps"]
        self.assertIn("salinity", improvement)
        self.engine().resume(self.rid)
        self.assertEqual(self.progress()["rounds"][-1]["resolved_gaps"], improvement)

    def test_providers_normalized_before_budget_is_persisted(self):
        engine = build_engine(
            self.store, self.artifacts.root, environment={}, discovery_enabled=True,
            review_profile=self.profile, research_budget=self.budget,
            provider_registry=self.registry, providers=("fixture", "fixture"),
        )
        self.assertEqual(engine.runtime_config["discovery_providers"], ["fixture"])

    def test_rejected_audit_cannot_request_research(self):
        from src.literature_review.workflow import StageExecutionError
        from src.literature_review.writing import WriterAgent

        def uncited(writer, report, review_feedback=None):
            return "# Uncited\n" + "\n".join(
                f"## {title}\nNo empirical conclusion." for title in self.profile.sections
            )

        with patch.object(WriterAgent, "run", uncited):
            with self.assertRaises(StageExecutionError):
                self.start()
        self.assertEqual(self.progress()["rounds"], [])
        self.assertEqual(self.provider.queries, ["Irrigation"])

    def test_writing_gaps_return_to_writer_not_to_discovery(self):
        gaps = [{"kind": "writing", "area": "field irrigation measurements"}]
        with patch("src.literature_review.discovery.gap_analysis.GapAnalysisAgent.analyze",
                   return_value={"gaps": gaps, "queries": []}):
            self.assertEqual(self.start().status, RunStatus.COMPLETED)
        log = self.artifacts.read_json(self.rid, "final/revision_log.json")
        self.assertEqual(log["writer_revision_count"], 1)
        self.assertEqual(self.provider.queries, ["Irrigation"])
        self.assertEqual(self.progress()["rounds"], [])

    def test_auto_never_approves_on_behalf_of_user(self):
        self.budget = replace(self.budget, mode="auto")
        self.assertEqual(self.start().current_stage, WorkflowStage.AWAITING_CORPUS_APPROVAL)
        self.approve_all(reject=True)
        self.assertEqual(self.engine().resume(self.rid).status, RunStatus.COMPLETED)
        self.assertEqual(self.progress()["stop_reason"], "no_new_evidence")
        self.assertNotIn("Salinity fieldwork", self.artifacts.read_text(self.rid, "final/survey.md"))

    def test_research_stops_after_two_rounds_without_gain(self):
        self.budget = replace(self.budget, mode="auto", max_rounds=4)
        self.provider.scenario = "unrelated"
        current = self.start()
        for _ in range(2):
            self.assertEqual(current.current_stage, WorkflowStage.AWAITING_CORPUS_APPROVAL)
            self.approve_all()
            current = self.engine().resume(self.rid)
        self.assertEqual(current.status, RunStatus.COMPLETED)
        self.assertEqual(current.corpus_version, 3)
        self.assertEqual(len(set(self.provider.queries)), 3)
        self.assertEqual(self.progress()["stop_reason"], "no_improvement")

    def test_provider_failure_or_duplicate_terminates_without_retrying_forever(self):
        self.budget = replace(self.budget, mode="auto")
        for scenario, reason in (("duplicate", "no_new_evidence"), ("failure", "provider_failure")):
            self.provider.queries.clear()
            self.provider.scenario = scenario
            self.assertEqual(self.start().status, RunStatus.COMPLETED)
            self.assertEqual(self.progress()["stop_reason"], reason)
            self.assertEqual(len(self.provider.queries), 2)

    def test_resume_cannot_change_budget(self):
        self.start()
        self.budget = replace(self.budget, mode="auto")
        with self.assertRaisesRegex(ValueError, "budget"):
            self.engine().resume(self.rid)

    def test_budget_stops_before_dispatch_even_after_approval(self):
        self.start()
        self.decide("approve")
        with patch.object(ResearchBudget, "exhausted", return_value="timeout"):
            self.assertEqual(self.engine().resume(self.rid).status, RunStatus.COMPLETED)
        self.assertEqual(self.progress()["stop_reason"], "timeout")
        self.assertEqual(self.provider.queries, ["Irrigation"])

    def test_invalid_budgets_and_unreported_charges(self):
        for values in ({"mode": "yes"}, {"max_queries": 0}, {"max_results": True},
                       {"max_rounds": 6}, {"timeout_minutes": 0}, {"max_cost_usd": float("nan")},
                       {"max_cost_usd": -1}, {"max_revisions": -1}, {"rogue": 0}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                ResearchBudget.from_dict(values)
        b = replace(self.budget, max_cost_usd=1)
        for cost, reason in ((1, "cost_limit"), (None, "cost_unknown"), (0.5, None)):
            self.assertEqual(b.exhausted({"active_ms": 0, "cost_usd": cost}), reason)
        self.assertEqual(b.exhausted({"active_ms": 1800000, "cost_usd": 0}), "timeout")
