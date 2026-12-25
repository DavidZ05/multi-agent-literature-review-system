from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from src.literature_review import cli
from src.literature_review.models import CandidateStatus, ResearchRun, RunStatus, WorkflowStage
from src.literature_review.planning import ResearchPlanner, resolve_plan_corpus
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore
from src.literature_review.workbench.jobs import WorkflowJobManager
from src.literature_review.workbench.server import WorkbenchRequestHandler
from src.literature_review.workbench.service import WorkbenchService
from tests.test_workbench_service import candidate


class SeedlessDiscoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = SQLiteWorkflowStore(self.root / "test.db")
        self.store.initialize()
        self.run = replace(
            ResearchRun.create("城市降温"),
            current_stage=WorkflowStage.AWAITING_CORPUS_APPROVAL,
            status=RunStatus.WAITING,
        )
        self.rid = self.run.run_id
        self.store.create_run(self.run)
        self.store.append_event(self.rid, "query_completed", {}, WorkflowStage.DISCOVERING)
        self.artifacts = LocalArtifactStore(self.root / "artifacts")
        self.seed = self.root / "seed.json"
        self.seed.write_text("[]", encoding="utf-8")
        self.artifacts.write_json(
            self.rid, "inputs/research_request.json",
            {"topic": self.run.topic, "corpus_path": str(self.seed)},
        )
        self.service = WorkbenchService(self.store, artifact_root=self.artifacts.root)

    def invoke(self, command, expected):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main([
                "--db", str(self.store.path), "--artifacts", str(self.artifacts.root),
                command, self.rid,
            ])
        self.assertEqual(code, expected, stderr.getvalue())
        return json.loads((stderr if expected else stdout).getvalue())

    def summary(self):
        return self.service.get_run_detail(self.rid)["discovery_summary"]

    def test_empty_seed_blocks_cli_without_running_engine(self):
        with patch.object(cli, "build_engine") as build:
            for command in ("close-discovery", "resume"):
                error = self.invoke(command, 3)
                self.assertEqual(error["error"], "empty_corpus")
                self.assertIn("retry", error["message"])
            build.assert_not_called()
        self.assertEqual(self.store.get_run(self.rid), self.run)
        summary = self.summary()
        self.assertEqual(summary["corpus_alignment"]["status"], "empty")
        self.assertNotIn("continue_with_seed_corpus", summary["recommendations"])
        self.assertNotIn("review_seed_corpus", summary["recommendations"])
        self.assertIn("approve_or_retry", summary["recommendations"])

    def test_workbench_conflicts_before_enqueue_and_releases_reservation(self):
        plan = ResearchPlanner().plan(self.run.topic, profile="custom")
        managed = resolve_plan_corpus(plan, None, discover=True)
        self.artifacts.write_json(
            self.rid, "inputs/research_request.json",
            {"topic": self.run.topic, "corpus_path": str(managed)},
        )
        executor = Mock()
        jobs = WorkflowJobManager(
            self.store, self.artifacts.root, executor=executor,
            provider_options=({"id": "fixture"},),
        )
        self.addCleanup(jobs.shutdown)
        handler = object.__new__(WorkbenchRequestHandler)
        handler.server = Mock(workbench_service=self.service, job_manager=jobs)
        handler._send_error = Mock()
        handler._send_json = Mock()
        for action in ("resume", "close-discovery", "resume"):
            handler._send_error.reset_mock()
            handler._handle(lambda: handler._run_action(self.rid, action, {}))
            handler._send_error.assert_called_once()
            self.assertEqual(handler._send_error.call_args.args[:2], (409, "empty_corpus"))
        self.assertEqual(jobs.list_jobs(), [])
        executor.submit.assert_not_called()
        self.assertEqual(self.store.get_run(self.rid), self.run)

    def test_pending_then_approved(self):
        paper = candidate("cand_test", CandidateStatus.PENDING)
        self.store.upsert_candidate(self.rid, paper)
        self.assertEqual(self.invoke("resume", 3)["error"], "approval_required")
        self.service.approve_candidate(
            self.rid, paper.candidate_id, "Relevant", "Methods", "Field study", ["heat"],
        )
        self.assertNotIn("approve_or_retry", self.summary()["recommendations"])
        self.assertEqual(self.service.close_discovery(self.rid)["status"], "ready_to_resume")
        with patch.object(cli, "build_engine") as build:
            build.return_value.resume.return_value = self.run
            self.invoke("resume", 0)
            build.return_value.resume.assert_called_once_with(self.rid)

    def test_rejected_and_deferred_do_not_count_as_approvals(self):
        self.store.upsert_candidate(self.rid, candidate("cand_test", CandidateStatus.PENDING))
        self.service.reject_candidate(self.rid, "cand_test", "Duplicate")
        self.assertEqual(self.invoke("close-discovery", 3)["error"], "empty_corpus")
        self.assertEqual(self.summary()["issue"], "empty_corpus")
        self.assertIn("approve_or_retry", self.summary()["recommendations"])
        self.store.upsert_candidate(self.rid, candidate("cand_next", CandidateStatus.PENDING))
        self.service.defer_candidate(self.rid, "cand_next", "Review later")
        self.assertEqual(self.invoke("resume", 3)["error"], "empty_corpus")

    def test_seeded_zero_results_can_continue(self):
        self.seed.write_text(json.dumps([{
            "citation_key": "lee2025", "title": "Urban heat", "authors": ["Lee"],
            "year": 2025, "venue": "Test", "url": "https://example.test/paper",
            "category": "Methods", "contribution": "Field study", "tags": ["heat"],
            "evidence": "Metadata",
        }]), encoding="utf-8")
        self.assertIn("continue_with_seed_corpus", self.summary()["recommendations"])
        self.assertEqual(self.invoke("close-discovery", 0)["status"], "ready_to_resume")
        self.assertEqual(self.service.close_discovery(self.rid)["status"], "ready_to_resume")
