from concurrent.futures import Executor, Future
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import shlex
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from src.literature_review import cli
from src.literature_review.models import ResearchRun, WorkflowStage
from src.literature_review.planning import ResearchPlanner
from src.literature_review.profiles import ReviewProfile
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore
from src.literature_review.workbench import (
    WorkbenchHTTPServer,
    WorkbenchRequestHandler,
    WorkbenchService,
    WorkflowJobManager,
)


class InlineExecutor(Executor):
    def submit(self, fn, /, *args, **kwargs):
        future = Future()
        future.set_result(fn(*args, **kwargs))
        return future


class WorkbenchProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.store = SQLiteWorkflowStore(root / "workflow.db")
        self.artifacts = LocalArtifactStore(root / "artifacts")
        self.corpus = root / "test corpus.json"
        self.corpus.write_text("[]", encoding="utf-8")
        self.topic = "A planner's study of urban heat"
        self.plan = ResearchPlanner().plan(self.topic, profile="custom")
        self.builder = Mock()
        self.builder.return_value.start.side_effect = lambda topic, path, *, run: run
        self.builder.return_value.resume.side_effect = self.store.get_run
        self.start_manager()
        self.service = WorkbenchService(self.store, artifact_root=self.artifacts.root)
        # Exercise HTTP parsing, access checks and serialization without opening a socket.
        with patch.object(ThreadingHTTPServer, "__init__", return_value=None):
            self.server = WorkbenchHTTPServer(
                self.service, self.manager, mutation_token="token",
                default_corpus_path=self.corpus,
            )
        self.server.server_address = ("127.0.0.1", 1234)

    def start_manager(self):
        self.manager = WorkflowJobManager(
            self.store, self.artifacts.root, engine_builder=self.builder,
            executor=InlineExecutor(), provider_options=({"id": "arxiv"},),
        )
        self.addCleanup(self.manager.shutdown)

    def request(self, path, body=None, token="token"):
        method = "GET" if body is None else "POST"
        data = b"" if body is None else json.dumps(body).encode()
        headers = (
            f"{method} {path} HTTP/1.0\r\nHost: localhost\r\n"
            f"X-Workbench-Token: {token}\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(data)}\r\n\r\n"
        )
        connection = Mock()
        connection.makefile.return_value = BytesIO(headers.encode() + data)
        response = BytesIO()
        connection.sendall.side_effect = response.write
        WorkbenchRequestHandler(connection, ("127.0.0.1", 1), self.server)
        head, payload = response.getvalue().split(b"\r\n\r\n", 1)
        return int(head.split()[1]), json.loads(payload)

    def start_body(self, **changes):
        return {
            "topic": self.topic, "corpus_path": str(self.corpus),
            "discover": True, "providers": ["arxiv"], "max_results": 4,
            **changes,
        }

    def save_plan(self, run, fingerprint=None):
        record = self.artifacts.write_json(run.run_id, "inputs/research_request.json", {
            "topic": run.topic,
            "runtime_config": {
                "research_plan": self.plan.to_dict(),
                "plan_sha256": fingerprint or self.plan.fingerprint,
                "discovery_enabled": True,
                "discovery_providers": ["arxiv"],
                "discovery_query_texts": list(self.plan.queries),
                "api_key": "never-return-this",
            },
        })
        if fingerprint is None:
            self.store.append_event(run.run_id, "run_created", {
                "request_sha256": record.sha256, "plan_sha256": self.plan.fingerprint,
            }, WorkflowStage.CREATED)

    def test_preview_is_authenticated_strict_and_does_not_start_jobs(self):
        body = {"topic": self.topic, "profile": "general"}
        self.assertEqual(self.request("/api/plan", body, token="wrong")[0], 403)
        for profile in ("general", "custom", "memory"):
            response = self.request("/api/plan", dict(body, profile=profile))
            self.assertEqual(response, (200, ResearchPlanner().plan(self.topic, profile).to_dict()))
        for invalid in (
            {"topic": self.topic}, dict(body, topic=" "), dict(body, topic="x" * 251),
            dict(body, profile="unknown"), dict(body, plan_approved=True),
        ):
            with self.subTest(invalid=invalid):
                status, error = self.request("/api/plan", invalid)
                self.assertEqual((status, error["error"]["code"]), (400, "invalid_request"))
        self.assertEqual(self.store.list_jobs(), [])

    def test_invalid_approval_topic_queries_and_corpus_are_rejected_before_queue(self):
        plan = self.plan.to_dict()
        approved = {"research_plan": plan, "plan_approved": True}
        for fields in (
            {"research_plan": plan}, {"plan_approved": True},
            dict(approved, plan_approved=False), dict(approved, plan_approved=1),
            dict(approved, research_plan=None), dict(approved, topic="other"),
            dict(approved, queries=["other"]), dict(approved, queries={}),
            dict(approved, research_plan=dict(plan, version=True)),
            dict(approved, research_plan=dict(plan, queries=["x"] * 9)),
            dict(approved, research_plan=dict(plan, sections=["Abstract", "References"])),
            dict(approved, research_plan=dict(plan, api_key="unexpected")),
            dict(approved, corpus_path="", discover=False),
            dict(approved, corpus_path=None), dict(approved, discover="true"),
        ):
            with self.subTest(fields=fields):
                status, payload = self.request("/api/runs", self.start_body(**fields))
                self.assertEqual((status, payload["error"]["code"]), (400, "invalid_request"))
        self.assertEqual(self.store.list_jobs(), [])
        self.builder.assert_not_called()

    def test_blank_discovery_uses_managed_seed_and_replays_edited_plan(self):
        empty = self.corpus.with_name("empty.json")
        empty.write_text("[]", encoding="utf-8")
        edited = dict(self.plan.to_dict(), queries=["urban cooling", "city heat"])
        plan = ReviewProfile.from_dict(edited)
        with patch("src.literature_review.workbench.jobs.resolve_plan_corpus",
                   return_value=empty) as resolve:
            status, accepted = self.request("/api/runs", self.start_body(
                corpus_path=" ", research_plan=edited, plan_approved=True, queries=[],
            ))
        self.assertEqual(status, 202)
        resolve.assert_called_once_with(plan, None, True)
        self.assertEqual(self.builder.return_value.start.call_args.args, (self.topic, empty))
        args = shlex.split(accepted["equivalent_command"])
        parsed = cli._parser().parse_args(args[3:])
        self.assertEqual(cli._approved_plan(parsed), plan)
        self.assertTrue(parsed.approve_plan)
        self.assertFalse(parsed.query)
        job = self.store.get_job(accepted["job_id"])
        self.assertEqual(job.request["research_plan"], edited)
        self.assertIs(job.request["plan_approved"], True)
        self.assertEqual(self.builder.call_args.kwargs["review_profile"], plan)

        # A restart before create_run must use the original reserved ID and edited plan.
        self.manager.shutdown()
        self.store.put_job(job.evolve(
            status="queued", result={"reserved_run_id": accepted["run_id"]},
        ))
        self.builder.reset_mock()
        self.start_manager()
        self.assertEqual(self.manager.get_job(job.job_id)["status"], "succeeded")
        self.assertEqual(self.builder.call_args.kwargs["review_profile"], plan)
        self.assertEqual(self.builder.call_args.kwargs["query_texts"], plan.queries)
        prepared = self.builder.return_value.start.call_args.kwargs["run"]
        self.assertEqual(prepared.run_id, accepted["run_id"])

    def test_general_start_with_explicit_corpus_and_no_discovery(self):
        self.corpus.write_text(json.dumps([{
            "citation_key": "study2025", "title": "Urban heat", "authors": ["A. Doe"],
            "year": 2025, "venue": "Test", "url": "https://example.test/study",
            "category": "climate", "contribution": "Observations", "evidence": "data",
            "tags": ["urban"],
        }]), encoding="utf-8")
        plan = ResearchPlanner().plan(self.topic, profile="general")
        status, accepted = self.request("/api/runs", self.start_body(
            discover=False, research_plan=plan.to_dict(), plan_approved=True,
        ))
        self.assertEqual(status, 202)
        self.assertEqual(self.builder.call_args.kwargs["review_profile"], plan)
        self.assertFalse(self.builder.call_args.kwargs["discovery_enabled"])
        self.assertEqual(self.builder.return_value.start.call_args.args[1], self.corpus.resolve())
        self.assertNotIn("--discover", shlex.split(accepted["equivalent_command"]))

    def test_recovered_start_resumes_existing_run_with_saved_profile(self):
        status, accepted = self.request("/api/runs", self.start_body(
            research_plan=self.plan.to_dict(), plan_approved=True,
        ))
        self.assertEqual(status, 202)
        run = self.builder.return_value.start.call_args.kwargs["run"]
        self.store.create_run(run)
        self.save_plan(run)
        job = self.store.get_job(accepted["job_id"])
        self.manager.shutdown()
        self.store.put_job(job.evolve(
            status="running", result={"reserved_run_id": run.run_id},
        ))
        self.builder.reset_mock()
        self.start_manager()
        self.assertEqual(self.manager.get_job(job.job_id)["status"], "succeeded")
        self.assertEqual(self.builder.call_args.kwargs["review_profile"], self.plan)
        self.builder.return_value.start.assert_not_called()
        self.builder.return_value.resume.assert_called_once_with(run.run_id)

    def test_legacy_and_explicit_memory_start(self):
        status, legacy = self.request("/api/runs", self.start_body(queries=["legacy"]))
        self.assertEqual(status, 202)
        self.assertNotIn("review_profile", self.builder.call_args.kwargs)
        self.assertIn("--query=legacy", shlex.split(legacy["equivalent_command"]))
        self.assertNotIn("research_plan", self.store.get_job(legacy["job_id"]).request)
        memory = ResearchPlanner().plan(self.topic, profile="memory")
        status, _ = self.request("/api/runs", self.start_body(
            corpus_path="", research_plan=memory.to_dict(), plan_approved=True,
            queries=list(memory.queries),
        ))
        self.assertEqual(status, 202)
        self.assertEqual(self.builder.call_args.kwargs["review_profile"], memory)
        self.assertEqual(self.builder.return_value.start.call_args.args[1], self.corpus.resolve())

    def test_run_detail_exposes_only_verified_plan_and_ordered_agent_events(self):
        run = ResearchRun.create(self.topic)
        self.store.create_run(run)
        path = f"/api/runs/{run.run_id}"
        status, legacy = self.request(path)
        self.assertEqual(status, 200)
        self.assertIsNone(legacy["research_plan"])
        self.assertEqual(legacy["agent_timeline"], [])
        self.save_plan(run)
        self.store.append_event(run.run_id, "agent_stage_completed", {})
        expected = []
        for kind in ("agent_started", "agent_completed", "agent_reused", "agent_failed"):
            payload = {"agent_id": "writer", "iteration": 2}
            event = self.store.append_event(run.run_id, kind, payload, WorkflowStage.DRAFTING)
            expected.append({
                "event_type": kind, "created_at": event.created_at,
                "stage": "drafting", "payload": payload,
            })
        status, detail = self.request(path)
        self.assertEqual(status, 200)
        self.assertEqual(detail["research_plan"], self.plan.to_dict())
        self.assertEqual(detail["agent_timeline"], expected)
        self.assertEqual(detail["discovery_summary"]["suggested_queries"], list(self.plan.queries))
        self.assertNotIn("never-return-this", json.dumps(detail))
        self.assertEqual(self.request(path + "/resume", {"research_plan": {}})[0], 400)
        self.save_plan(run, fingerprint="corrupt")
        self.assertIsNone(self.request(path)[1]["research_plan"])

    def test_resume_and_recovered_resume_load_approved_profile(self):
        run = ResearchRun.create(self.topic)
        self.store.create_run(run)
        self.save_plan(run)
        status, accepted = self.request(f"/api/runs/{run.run_id}/resume", {})
        self.assertEqual(status, 202)
        self.assertEqual(self.builder.call_args.kwargs["review_profile"], self.plan)
        job = self.store.get_job(accepted["job_id"])
        self.manager.shutdown()
        self.store.put_job(job.evolve(status="running", result=None))
        self.builder.reset_mock()
        self.start_manager()
        self.assertEqual(self.manager.get_job(job.job_id)["status"], "succeeded")
        self.assertEqual(self.builder.call_args.kwargs["review_profile"], self.plan)
        self.builder.return_value.resume.assert_called_once_with(run.run_id)
