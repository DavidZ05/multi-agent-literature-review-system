"""Run the real persistent pipeline with local, synthetic literature only."""
from dataclasses import replace
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.literature_review.discovery import ApprovalService
from src.literature_review.models import ProviderPaper, ProviderSearchResult, ResearchRun, RunStatus, WorkflowStage
from src.literature_review.planning import ResearchPlanner, resolve_plan_corpus
from src.literature_review.plugins import ProviderRegistry
from src.literature_review.profiles import ReviewProfile
from src.literature_review.review import ReviewSynthesizerAgent
from src.literature_review.runtime import build_engine, load_resume_profile, retry_discovery
from src.literature_review.storage import LocalArtifactStore, RunAlreadyExistsError, SQLiteWorkflowStore
from src.literature_review.workflow import PlanningHandler
from src.literature_review.workflow.checkpoints import fingerprint_inputs


class TopicProvider:
    provider_id = "fixture"
    artifact_extension = "json"

    def __init__(self, topic):
        self.topic = topic
        self.queries = []

    def search(self, query):
        self.queries.append(query.text)
        papers = tuple(ProviderPaper(
            provider="fixture", provider_id=str(i), title=f"{self.topic}: {category}",
            authors=(author,), year=2023 + i, venue="Test fixture", abstract=self.topic,
            doi=f"10.1000/example.{i}", arxiv_id=None, semantic_scholar_id=None,
            source_url=f"https://example.test/article/{i}", open_access_pdf_url=None,
        ) for i, (category, author) in enumerate([
            ("Methods", "Test Lee"), ("Benchmark evaluation", "Test Smith")
        ]))
        return ProviderSearchResult(
            provider="fixture", query_id=query.query_id, request_url="https://example.test",
            papers=papers, raw_body=b"{}", response_headers={},
        )

    def fetch_details(self, provider_id):
        return None


class ProfileWorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.store = SQLiteWorkflowStore(root / "db")
        self.artifacts = LocalArtifactStore(root / "artifacts")
        self.planner = ResearchPlanner()

    def engine(self, profile, registry=None, *, temperature=0.2):
        return build_engine(
            self.store, self.artifacts.root, environment={"AGENT_TEMPERATURE": str(temperature)},
            review_profile=profile,
            provider_registry=registry, discovery_enabled=registry is not None,
            providers=("fixture",) if registry else (),
        )

    def discover(self, profile):
        provider = TopicProvider(profile.topic)
        registry = ProviderRegistry()
        registry.register("fixture", lambda ctx: provider)
        seed = resolve_plan_corpus(profile, None, True)
        run = self.engine(profile, registry).start(profile.topic, seed)
        self.assertEqual(run.status, RunStatus.WAITING)
        self.assertEqual(run.current_stage, WorkflowStage.AWAITING_CORPUS_APPROVAL)
        self.assertEqual(provider.queries, list(profile.queries))
        self.assertEqual(load_resume_profile(self.artifacts, run.run_id), profile)
        return run, registry, provider

    def test_memory_and_three_new_domains_end_to_end(self):
        memory = self.planner.plan("Memory-Augmented LLM Agents", "memory")
        seed = Path(__file__).parents[1] / "data/papers.json"
        run = self.engine(memory).start(memory.topic, seed)
        self.assertEqual(run.status, RunStatus.COMPLETED)
        self.assertIn("Taxonomy of Agent Memory", self.artifacts.read_text(run.run_id, "final/survey.md"))

        for topic in (
            "Reinforcement Learning for Robotics",
            "Retrieval-Augmented Generation",
            "Graph Neural Networks for Recommendation",
        ):
            with self.subTest(topic=topic):
                profile = self.planner.plan(topic)
                if topic.startswith("Graph"):
                    profile = replace(profile, profile="custom", queries=("graph recommendation",),
                                      sections=("Abstract", "Graph models", "Limitations", "References"))
                waiting, registry, _ = self.discover(profile)
                rid = waiting.run_id
                candidates = self.store.list_candidates(rid)
                self.assertEqual(len(candidates), 2)
                for candidate in candidates:
                    ApprovalService(self.store).approve(
                        rid, candidate.candidate_id, reason="Fixture for integration",
                        category=candidate.title.split(": ")[-1],
                        contribution=f"Examines {topic} under controlled conditions.",
                        tags=(topic,),
                    )
                completed = self.engine(load_resume_profile(self.artifacts, rid), registry).resume(rid)
                self.assertEqual(completed.status, RunStatus.COMPLETED)
                survey = self.artifacts.read_text(rid, "final/survey.md")
                self.assertIn(topic, survey)
                self.assertNotIn("memory", survey.lower())
                outline = tuple(line[3:] for line in survey.splitlines() if line.startswith("## "))
                self.assertEqual(outline, profile.sections)
                corpus = self.artifacts.read_json(rid, "discovery/approved_corpus.json")
                for paper in corpus:
                    self.assertIn(f"[{paper['citation_key']}]", survey.split("## References")[0])
                report = self.artifacts.read_json(rid, "final/review_report.json")
                self.assertNotIn("memory", str(report).lower())
                inputs = next(e.payload["input_reports"] for e in self.store.list_events(rid)
                              if e.event_type == "agent_started" and e.payload["agent_id"] == "review_synthesizer")
                self.assertEqual(inputs, {k: fingerprint_inputs(v) for k, v in report["expert_panel"].items()})

    def test_empty_discovery_seed_requires_at_least_one_approval_and_retry_keeps_plan(self):
        profile = replace(self.planner.plan("Ocean circulation"), queries=("ocean currents",))
        waiting, registry, provider = self.discover(profile)
        for candidate in self.store.list_candidates(waiting.run_id):
            ApprovalService(self.store).reject(waiting.run_id, candidate.candidate_id, reason="Out of scope")
        result = self.engine(profile, registry).resume(waiting.run_id)
        self.assertEqual(result.status, RunStatus.WAITING)
        self.assertFalse(self.artifacts.exists(waiting.run_id, "final/survey.md"))
        retry_discovery(self.store, self.artifacts.root, waiting.run_id, providers=("fixture",),
                        max_results=4, provider_registry=registry, environment={})
        self.assertEqual(provider.queries, ["ocean currents"] * 2)

    def test_creation_failure_rolls_back_and_reserved_id_can_be_replayed(self):
        profile = self.planner.plan("Ocean circulation")
        registry = ProviderRegistry()
        registry.register("fixture", lambda ctx: TopicProvider(profile.topic))
        seed = resolve_plan_corpus(profile, None, True)
        prepared = ResearchRun.create(profile.topic)
        engine = self.engine(profile, registry)
        with self.store._connection() as db, db:
            db.execute("""CREATE TRIGGER interrupt_creation BEFORE INSERT ON workbench_events
                          BEGIN SELECT RAISE(ABORT, 'interrupted creation'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "interrupted creation"):
            engine.start(profile.topic, seed, run=prepared)
        self.assertEqual(self.store.list_runs(), [])
        self.assertEqual(load_resume_profile(self.artifacts, prepared.run_id), profile)
        with self.store._connection() as db, db:
            db.execute("DROP TRIGGER interrupt_creation")
        run = engine.start(profile.topic, seed, run=prepared)
        created, = [e for e in self.store.list_events(run.run_id) if e.event_type == "run_created"]
        self.assertEqual(created.payload["plan_sha256"], profile.fingerprint)
        with self.assertRaises(RunAlreadyExistsError):
            self.engine(profile, registry, temperature=0.7).start(profile.topic, seed, run=prepared)
        self.assertEqual(self.artifacts.hash_file(run.run_id, "inputs/research_request.json"),
                         created.payload["request_sha256"])

    def test_planning_replay_preserves_pinned_request_after_runtime_change(self):
        profile = self.planner.plan("Ocean circulation")
        registry = ProviderRegistry()
        registry.register("fixture", lambda ctx: TopicProvider(profile.topic))
        seed = resolve_plan_corpus(profile, None, True)
        with patch.object(PlanningHandler, "__call__", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.engine(profile, registry).start(profile.topic, seed)
        run, = self.store.list_runs()
        path = "inputs/research_request.json"
        pinned = self.store.list_events(run.run_id)[0].payload["request_sha256"]
        waiting = self.engine(profile, registry, temperature=0.7).resume(run.run_id)
        self.assertEqual(waiting.current_stage, WorkflowStage.AWAITING_CORPUS_APPROVAL)
        self.assertEqual(self.artifacts.hash_file(run.run_id, path), pinned)
        checkpoint = self.store.get_checkpoint(run.run_id, WorkflowStage.PLANNING)
        self.assertEqual(checkpoint.output_artifact_hashes[path], pinned)
        retry_discovery(self.store, self.artifacts.root, run.run_id, providers=("fixture",),
                        max_results=4, provider_registry=registry, environment={})

    def test_resume_refuses_replaced_or_missing_approval(self):
        profile = self.planner.plan("Irrigation research")
        waiting, registry, _ = self.discover(profile)
        rid = waiting.run_id
        altered = replace(profile, questions=("A new research question?",))
        for replacement in (altered, None):
            with self.assertRaisesRegex(ValueError, "approved research plan"):
                self.engine(replacement, registry).resume(rid)
        self.artifacts.write_json(rid, "inputs/research_plan.json", altered.to_dict())
        with self.assertRaisesRegex(ValueError, "artifact has changed"):
            self.engine(profile, registry).resume(rid)
        self.assertEqual(self.store.get_run(rid).status, RunStatus.WAITING)

    def test_interrupted_synthesis_restores_writer_in_new_attempt(self):
        profile = self.planner.plan("Memory-Augmented LLM Agents", "memory")
        seed = Path(__file__).parents[1] / "data/papers.json"
        with patch.object(ReviewSynthesizerAgent, "synthesize", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.engine(profile).start(profile.topic, seed)
        run, = self.store.list_runs()
        result = self.engine(profile).resume(run.run_id)
        self.assertEqual(result.status, RunStatus.COMPLETED)
        reused = {e.payload["agent_id"] for e in self.store.list_events(run.run_id)
                  if e.event_type == "agent_reused"}
        self.assertEqual(reused, {"writer", "domain_expert", "structure_mentor"})

    def test_strict_versioned_contract(self):
        profile = self.planner.plan("Crop yield")
        self.assertEqual(ReviewProfile.from_dict(profile.to_dict()), profile)
        for invalid in ({"version": True}, {"version": 2}, {"token": "x"},
                        {"sections": ["Abstract", "Methods", "methods", "References"]},
                        {"queries": ["x"] * 9}, {"queries": "x"}, {"rubric": []},
                        {"questions": ["bad\n## References"]}, {"topic": "[fake]"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                ReviewProfile.from_dict({**profile.to_dict(), **invalid})
        with self.assertRaises(ValueError):
            resolve_plan_corpus(profile, Path(__file__).parents[1] / "data/papers.json", True)
