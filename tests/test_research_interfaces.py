from concurrent.futures import Executor, Future
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from http.server import ThreadingHTTPServer
from io import BytesIO, StringIO
import json
from pathlib import Path
import shlex
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from src.literature_review import cli
from src.literature_review.activity import ActivityCoordinator
from src.literature_review.discovery.budget import ResearchBudget
from src.literature_review.job_state import WorkflowJob
from src.literature_review.models import ResearchRun, RunStatus, WorkflowStage
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore
from src.literature_review.workbench import (
    WorkbenchHTTPServer, WorkbenchRequestHandler, WorkbenchService, WorkflowJobManager,
)
from src.literature_review.workflow.research_loop import research_progress


class InlineExecutor(Executor):
    def submit(self, fn, /, *args, **kwargs):
        future = Future()
        future.set_result(fn(*args, **kwargs))
        return future


class ResearchInterfaceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "test research"
        self.store = SQLiteWorkflowStore(root / "workflow.db")
        self.artifacts = LocalArtifactStore(root / "artifacts")
        self.builder = Mock()
        self.builder.return_value.start.side_effect = (
            lambda topic, path, *, run=None: run or ResearchRun.create(topic)
        )
        self.builder.return_value.resume.side_effect = self.store.get_run
        engine = patch.object(cli, "build_engine", self.builder)
        engine.start()
        self.addCleanup(engine.stop)
        self.restart()
        self.budget = ResearchBudget(
            mode="manual", max_rounds=4, max_queries=7, max_results=21,
            max_revisions=0, timeout_minutes=12, max_cost_usd=1.25,
        )
        self.body = {
            "topic": "Heat transport", "corpus_path": "", "discover": True,
            "providers": ["arxiv"], "max_results": 5,
            "research_budget": self.budget.to_dict(),
        }

    def restart(self):
        if hasattr(self, "manager"):
            self.manager.shutdown()
            self.builder.reset_mock()
        self.manager = WorkflowJobManager(
            self.store, self.artifacts.root, engine_builder=self.builder,
            executor=InlineExecutor(), provider_options=({"id": "arxiv"},),
        )
        self.addCleanup(self.manager.shutdown)
        service = WorkbenchService(self.store, artifact_root=self.artifacts.root)
        with patch.object(ThreadingHTTPServer, "__init__", return_value=None):
            self.server = WorkbenchHTTPServer(
                service, self.manager, mutation_token="token",
                default_corpus_path=cli._default_corpus_path(),
            )
        self.server.server_address = ("127.0.0.1", 1234)

    def http(self, path, body=None, token="token", origin="http://localhost:1234"):
        data = b"" if body is None else json.dumps(body).encode()
        method = "GET" if body is None else "POST"
        headers = (
            f"{method} /api/runs{path} HTTP/1.0\r\nHost: localhost\r\n"
            f"X-Workbench-Token: {token}\r\nOrigin: {origin}\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(data)}\r\n\r\n"
        )
        connection, response = Mock(), BytesIO()
        connection.makefile.return_value = BytesIO(headers.encode() + data)
        connection.sendall.side_effect = response.write
        WorkbenchRequestHandler(connection, ("127.0.0.1", 1), self.server)
        head, payload = response.getvalue().split(b"\r\n\r\n", 1)
        return int(head.split()[1]), json.loads(payload)

    def invoke(self, *args, expected=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main([
                "--db", str(self.store.path), "--artifacts", str(self.artifacts.root),
                *args,
            ])
        self.assertEqual(code, expected, err.getvalue())
        return json.loads((err if code else out).getvalue())

    def waiting(self):
        run = replace(
            ResearchRun.create(self.body["topic"]), status=RunStatus.WAITING,
            current_stage=WorkflowStage.AWAITING_RESEARCH_APPROVAL,
        )
        self.store.create_run(run)
        self.artifacts.write_json(run.run_id, "inputs/research_request.json", {
            "topic": run.topic, "runtime_config": {
                "research_budget": self.budget.to_dict(), "discovery_enabled": True,
                "discovery_providers": ["arxiv"], "discovery_max_results": 5,
            },
        })
        self.store.append_event(run.run_id, "run_created", {
            "research_budget": self.budget.to_dict(),
        }, WorkflowStage.CREATED)
        self.store.append_event(run.run_id, "research_proposed", {
            "round": 1, "plan_id": "plan-1", "queries": ["heat storage"],
            "gaps": [{"kind": "evidence", "area": "storage"}],
        }, run.current_stage)
        return run

    def test_start_replay_seedless_and_recovery_before_run_creation(self):
        status, accepted = self.http("", self.body)
        self.assertEqual(status, 202)
        job = self.store.get_job(accepted["job_id"])
        self.assertEqual(job.request["research_budget"], self.budget.to_dict())
        self.assertEqual(json.loads(Path(job.request["corpus_path"]).read_text()), [])
        self.assertEqual(self.builder.call_args.kwargs["research_budget"], self.budget)
        command = shlex.split(accepted["equivalent_command"])[3:]
        self.builder.reset_mock()
        with redirect_stdout(StringIO()):
            self.assertEqual(cli.main(command), 0)
        self.assertEqual(self.builder.call_args.kwargs["research_budget"], self.budget)
        self.assertEqual(self.builder.call_args.kwargs["max_results"], 5)
        self.store.put_job(job.evolve(status="queued"))
        self.restart()
        self.assertEqual(self.builder.call_args.kwargs["research_budget"], self.budget)
        self.assertEqual(self.builder.return_value.start.call_args.kwargs["run"].run_id,
                         accepted["run_id"])

    def test_off_preserves_defaults_and_auto_allows_seedless(self):
        self.invoke("start", "--topic", "legacy")
        self.assertNotIn("research_budget", self.builder.call_args.kwargs)
        self.assertEqual(self.builder.return_value.start.call_args.args[1],
                         cli._default_corpus_path())
        self.invoke("start", "--topic", "new", "--discover", "--research-mode", "auto")
        self.assertEqual(self.builder.call_args.kwargs["research_budget"],
                         ResearchBudget(mode="auto"))
        self.assertEqual(json.loads(self.builder.return_value.start.call_args.args[1].read_text()), [])
        run = ResearchRun.create("legacy")
        self.store.create_run(run)
        self.assertEqual(self.http("/" + run.run_id)[1]["research_progress"]["budget"]["mode"],
                         "off")

    def test_recovered_start_after_run_creation_reads_resume_budget(self):
        status, accepted = self.http("", self.body)
        self.assertEqual(status, 202)
        job = self.store.get_job(accepted["job_id"])
        run = self.builder.return_value.start.call_args.kwargs["run"]
        self.store.create_run(replace(run, current_stage=WorkflowStage.SUPPLEMENTAL_DISCOVERY))
        self.artifacts.write_json(run.run_id, "inputs/research_request.json", {
            "topic": run.topic, "runtime_config": {
                "discovery_enabled": True, "research_budget": self.budget.to_dict(),
                "discovery_max_results": 9,
            },
        })
        self.store.put_job(job.evolve(status="running"))
        self.restart()
        self.builder.return_value.start.assert_not_called()
        self.builder.return_value.resume.assert_called_once_with(run.run_id)
        self.assertEqual(self.builder.call_args.kwargs["research_budget"], self.budget)
        self.assertEqual(self.builder.call_args.kwargs["max_results"], 9)

    def test_malformed_durable_budget_never_replays_as_legacy_start(self):
        status, accepted = self.http("", self.body)
        self.assertEqual(status, 202)
        job = self.store.get_job(accepted["job_id"])
        self.store.put_job(job.evolve(
            status="queued", request=dict(job.request, research_budget=None),
        ))
        with self.assertLogs("src.literature_review.workbench.jobs", "WARNING"):
            self.restart()
        self.builder.assert_not_called()
        self.assertEqual(self.store.get_job(job.job_id).status, "interrupted")

    def test_rejects_invalid_budget_or_missing_discovery_before_queue(self):
        for value in (
            None, [], {"mode": "invalid"}, {"unknown": True}, {"max_rounds": True},
            {"max_queries": 9}, {"max_results": 0}, {"max_revisions": -1},
            {"timeout_minutes": 241}, {"max_cost_usd": False}, {"max_cost_usd": 0},
        ):
            with self.subTest(value=value):
                self.assertEqual(self.http("", dict(self.body, research_budget=value))[0], 400)
        self.assertEqual(self.http("", dict(self.body, discover=False))[0], 400)
        for flags in (
            ["--research-mode", "manual"], ["--discover", "--research-max-rounds", "6"],
            ["--discover", "--research-max-cost-usd", "nan"],
        ):
            result = self.invoke("start", "--topic", "invalid", *flags, expected=2)
            self.assertEqual(result["error"], "invalid_request")
        self.builder.assert_not_called()
        self.assertEqual(self.store.list_jobs(), [])

    def test_manual_gate_requires_explicit_decision_then_separate_resume(self):
        run_id = self.waiting().run_id
        path = "/" + run_id
        detail = self.http(path)[1]
        progress = self.invoke("research-progress", run_id)
        self.assertEqual(detail["research_progress"]["pending_plan"], progress["pending_plan"])
        self.assertEqual(progress["pending_plan"]["plan_id"], "plan-1")
        self.assertIn("usage", progress)
        self.assertEqual(self.invoke("resume", run_id, expected=3)["error"],
                         "research_approval_required")
        self.assertEqual(self.http(path + "/resume", {})[0], 409)
        decision = {"action": "approve", "plan_id": "plan-1"}
        endpoint = path + "/research-decision"
        self.assertEqual(self.http(endpoint, decision, token="wrong")[0], 403)
        self.assertEqual(self.http(endpoint, decision, origin="http://external:1234")[0], 403)
        for body in (
            {}, dict(decision, resume=True), dict(decision, action="yes"),
            dict(decision, plan_id="stale"), dict(decision, plan_id=" "),
            dict(decision, plan_id=1),
        ):
            self.assertEqual(self.http(endpoint, body)[0], 400)
        status, saved = self.http(endpoint, decision)
        self.assertEqual(status, 200)
        self.assertEqual(saved["decision"]["action"], "approve")
        self.assertIsNone(saved["research_progress"]["pending_plan"])
        parsed = cli._parser().parse_args(shlex.split(saved["equivalent_command"])[3:])
        self.assertEqual((parsed.command, parsed.plan_id, parsed.action, parsed.db),
                         ("research-decide", "plan-1", "approve", self.store.path))
        self.assertEqual(self.http(endpoint, decision)[0], 400)
        self.assertEqual(self.store.list_jobs(), [])
        self.builder.assert_not_called()
        self.assertEqual(self.http(path + "/resume", {"research_budget": {}})[0], 400)
        status, accepted = self.http(path + "/resume", {})
        self.assertEqual(status, 202)
        self.assertEqual(self.builder.call_args.kwargs["research_budget"], self.budget)
        self.builder.return_value.resume.assert_called_once_with(run_id)
        job = self.store.get_job(accepted["job_id"])
        self.store.put_job(job.evolve(status="running"))
        self.restart()
        self.builder.return_value.resume.assert_called_once_with(run_id)
        self.assertEqual(self.builder.call_args.kwargs["research_budget"], self.budget)

    def test_cli_decline_and_resume_load_saved_budget(self):
        run_id = self.waiting().run_id
        result = self.invoke("research-decide", run_id, "--plan-id", "plan-1",
                             "--action", "decline")
        self.assertEqual(result["action"], "decline")
        self.assertEqual(self.store.list_jobs(), [])
        self.builder.assert_not_called()
        self.invoke("resume", run_id)
        self.assertEqual(self.builder.call_args.kwargs["research_budget"], self.budget)
        self.builder.return_value.resume.assert_called_once_with(run_id)

    def test_decision_checks_reserved_start_jobs_run_locks_and_waiting_state(self):
        run = self.waiting()
        path = "/" + run.run_id + "/research-decision"
        body = {"action": "approve", "plan_id": "plan-1"}
        self.store.put_job(WorkflowJob(
            job_id="job_reserved", kind="start", status="running",
            equivalent_command="start", result={"reserved_run_id": run.run_id},
        ))
        self.assertEqual(self.http(path, body)[1]["error"]["code"], "run_busy")
        self.store.delete_job("job_reserved")
        activity = ActivityCoordinator.for_artifact_root(self.artifacts.root)
        with activity.reserve_resume(run.run_id):
            result = self.invoke("research-decide", run.run_id, "--plan-id", "plan-1",
                                 "--action", "approve", expected=3)
            self.assertEqual(result["error"], "run_busy")
        self.store.update_run(replace(run, status=RunStatus.PAUSED))
        self.assertEqual(self.http(path, body)[0], 400)
        self.store.update_run(replace(run, current_stage=WorkflowStage.AWAITING_CORPUS_APPROVAL))
        self.assertEqual(self.http(path, body)[0], 400)
        self.assertEqual(research_progress(self.store, run.run_id)["rounds"][0]["status"],
                         "pending")

    def test_recovery_never_resumes_pending_proposal(self):
        run_id = self.waiting().run_id
        self.store.put_job(WorkflowJob(
            job_id="job_resume", kind="resume", status="running", run_id=run_id,
            equivalent_command="resume", request={"run_id": run_id},
        ))
        self.restart()
        self.builder.assert_not_called()
        self.assertEqual(self.store.get_run(run_id).status, RunStatus.WAITING)
        self.assertEqual(self.manager.list_jobs(active_only=True), [])

    def test_supplemental_gate_rejects_retry_including_recovery(self):
        run = self.waiting()
        self.store.append_event(run.run_id, "research_decided",
                                {"action": "approve", "plan_id": "plan-1"})
        self.store.append_event(run.run_id, "research_screened", {"added_candidates": 1})
        self.store.update_run(replace(run, current_stage=WorkflowStage.AWAITING_CORPUS_APPROVAL))
        with patch.object(cli, "retry_discovery") as retry, patch(
            "src.literature_review.workbench.jobs.retry_discovery"
        ) as worker:
            self.invoke("retry-discovery", run.run_id, expected=2)
            status, _ = self.http("/" + run.run_id + "/retry-discovery", {
                "queries": ["bypass"], "providers": ["arxiv"], "max_results": 5,
            })
            self.assertEqual(status, 400)
            self.assertEqual(self.store.list_jobs(), [])
            self.store.put_job(WorkflowJob(
                job_id="job_retry", kind="discovery_retry", status="queued",
                run_id=run.run_id, equivalent_command="retry-discovery",
                request={"run_id": run.run_id, "providers": ["arxiv"], "max_results": 5},
            ))
            with self.assertLogs("src.literature_review.workbench.jobs", "WARNING"):
                self.restart()
            retry.assert_not_called()
            worker.assert_not_called()
            activity = ActivityCoordinator.for_artifact_root(self.artifacts.root)
            with activity.reserve_resume(run.run_id):
                self.assertEqual(self.manager.list_jobs(active_only=True), [])
