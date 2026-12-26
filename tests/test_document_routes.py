"""Exercise the Workbench HTTP facade without sockets, SQLite or live providers."""

from concurrent.futures import Executor, Future
from http.client import HTTPResponse
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import shlex
import unittest
from unittest.mock import Mock, patch

from src.literature_review.models import ResearchRun
from src.literature_review.storage import LocalArtifactStore, RunNotFoundError
from src.literature_review.workbench import jobs
from src.literature_review.workbench.server import WorkbenchHTTPServer, WorkbenchRequestHandler


class InlineExecutor(Executor):
    def submit(self, fn, /, *args, **kwargs):
        future = Future()
        future.set_result(fn(*args, **kwargs))
        return future


class DocumentRouteTests(unittest.TestCase):
    page = "/api/runs/run_1/documents/doc_2/pages/3"

    def setUp(self):
        root = Path(__file__).resolve().parent
        self.service = Mock(artifact_root=root)
        self.store = self.service.store
        self.store.path = root / "unused.db"
        self.store.list_jobs.return_value = []
        manager = Mock(artifact_root=root, provider_options=())
        with patch.object(ThreadingHTTPServer, "__init__", return_value=None):
            self.server = WorkbenchHTTPServer(
                self.service, manager, mutation_token="token", default_corpus_path=Path(__file__)
            )
        self.server.server_address = ("127.0.0.1", 1234)

    def request(self, target, method="GET", body=None, host="localhost", token=""):
        data = b"" if body is None else json.dumps(body).encode()
        headers = (
            f"{method} {target} HTTP/1.0\r\nHost: {host}\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(data)}\r\n"
            f"X-Workbench-Token: {token}\r\n\r\n"
        )
        connection = Mock()
        connection.makefile.return_value = BytesIO(headers.encode() + data)
        output = BytesIO()
        connection.sendall.side_effect = output.write
        WorkbenchRequestHandler(connection, ("127.0.0.1", 1), self.server)
        connection.makefile.return_value = BytesIO(output.getvalue())
        response = HTTPResponse(connection, method=method)
        response.begin()
        return response.status, response.headers, response.read()

    def test_page_returns_only_service_json_with_or_without_chunk(self):
        for source, chunk, quality in (
            ("native", "chunk_3", None), ("ocr", "chunk_4", 0.91), ("unavailable", None, None)
        ):
            with self.subTest(source=source):
                payload = {
                    "document_id": "doc_2", "page_number": 3, "page_count": 7,
                    "image": "data:image/png;base64,iVBORw0KGgo=",
                    "highlights": [[0.1, 0.2, 0.3, 0.4]] if chunk else [],
                    "source": source, "quality": quality, "precise": bool(chunk),
                }
                self.service.document_page.return_value = payload
                status, headers, data = self.request(
                    self.page + (f"?chunk_id={chunk}" if chunk else "")
                )
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(data), payload)
                self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
                self.assertEqual(headers["Cache-Control"], "no-store")
                self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
                self.assertNotIn("Content-Disposition", headers)
                self.service.document_page.assert_called_with("run_1", "doc_2", 3, chunk_id=chunk)

    def test_page_rejects_invalid_input_before_service(self):
        for suffix in (
            "0", "-1", "+1", "1.2", "03", "999999999999", "3?chunk_id=",
            "3?chunk_id=%20", "3?chunk_id=a&chunk_id=b", "3?chunk_id=..%2Ffile",
            "3?path=paper.pdf", "3?chunk_id=a&file=b",
        ):
            with self.subTest(suffix=suffix):
                status, _, data = self.request(self.page[:-1] + suffix)
                self.assertEqual((status, json.loads(data)["error"]["code"]), (400, "invalid_request"))
        for path in (
            self.page.replace("doc_2", ".."), self.page.replace("run_1", "%2Ftmp"),
            self.page.replace("doc_2", "x%2Ffile.pdf"), self.page + "/file.pdf",
            self.page.replace("/pages/3", "/download"), self.page.replace("/pages/", "//pages/"),
        ):
            with self.subTest(path=path):
                self.assertIn(self.request(path)[0], (400, 404))
        self.assertEqual(self.request(self.page, host="foreign.test")[0], 421)
        for method in ("POST", "DELETE", "PUT", "HEAD"):
            self.assertEqual(self.request(self.page, method, token="token")[0], 404)
        self.service.document_page.assert_not_called()

    def test_busy_viewer_is_retryable_and_redacted(self):
        from src.literature_review.workbench.pages import ViewerBusy

        self.service.document_page.side_effect = ViewerBusy("/private/paper.pdf")
        status, headers, data = self.request(self.page)
        self.assertEqual(status, 503)
        self.assertEqual(headers["Retry-After"], "1")
        self.assertEqual(json.loads(data)["error"]["code"], "pdf_viewer_busy")
        self.assertNotIn(b"paper.pdf", data)

    def test_page_errors_are_redacted(self):
        for error, status in (
            (FileNotFoundError, 404), (RunNotFoundError, 404), (ValueError, 400), (RuntimeError, 500)
        ):
            with self.subTest(error=error):
                self.service.document_page.side_effect = error("/private/paper.pdf")
                actual, _, data = self.request(self.page)
                self.assertEqual(actual, status)
                self.assertIn("error", json.loads(data))
                self.assertNotIn(b"paper.pdf", data)

    def test_existing_routes_keep_headers_access_checks_and_dispatch(self):
        status, headers, _ = self.request("/")
        self.assertEqual(status, 200)
        policy = headers["Content-Security-Policy"]
        self.assertIn("img-src 'self' data:;", policy)
        self.assertIn("script-src 'self';", policy)
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.service.get_run_detail.return_value = {"events": [{"event_id": 1}]}
        self.assertEqual(json.loads(self.request("/api/runs/r/events")[2]), [{"event_id": 1}])
        target = "/api/runs/r/candidates/c/reject"
        self.assertEqual(self.request(target, "POST", {})[0], 403)
        self.service.reject_candidate.return_value = {"status": "rejected"}
        self.assertEqual(self.request(target, "POST", {"reason": "x"}, token="token")[0], 200)
        self.service.reject_candidate.assert_called_once_with("r", "c", "x")
        self.service.delete_run.return_value = {}
        self.assertEqual(self.request("/api/runs/r", "DELETE", token="token")[0], 200)
        self.service.delete_run.assert_called_once_with("r")

    def test_event_stream_keeps_cursor_and_framing(self):
        self.store.list_workbench_events.side_effect = [
            [{"event_id": 8, "run_id": "run_1"}], OSError("disconnected"),
        ]
        status, headers, data = self.request("/api/stream?after=7")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/event-stream; charset=utf-8")
        self.assertEqual(headers["X-Accel-Buffering"], "no")
        self.assertEqual(data, (
            b": connected\nretry: 2000\n\n"
            b'id: 8\nevent: change\ndata: {"event_id":8,"run_id":"run_1"}\n\n'
        ))
        calls = self.store.list_workbench_events.call_args_list
        self.assertEqual([call.kwargs["after_id"] for call in calls], [7, 8])

    def test_download_still_uses_only_fixed_artifacts(self):
        with patch.object(LocalArtifactStore, "path_for") as path_for:
            path_for.return_value.read_bytes.return_value = b"# Survey"
            status, headers, data = self.request("/api/runs/run_1/download/survey")
            self.assertEqual((status, data), (200, b"# Survey"))
            self.assertEqual(headers["Content-Type"], "text/markdown; charset=utf-8")
            self.assertEqual(headers["Content-Disposition"], 'attachment; filename="run_1-survey.md"')
            self.assertEqual(self.request("/api/runs/run_1/download/paper.pdf")[0], 404)
            path_for.assert_called_once_with("run_1", "final/survey.md")

    def start(self, **options):
        body = {
            "topic": "Sample", "corpus_path": "", "providers": ["arxiv"],
            "discover": False, "max_results": 2, "full_text": True,
            **options,
        }
        if body["full_text"]:
            body["verification_mode"] = "deterministic"
        status, _, data = self.request("/api/runs", "POST", body, token="token")
        return status, json.loads(data)

    def test_invalid_ocr_never_queues(self):
        for fields in (
            {"ocr": 1}, {"ocr": "true"}, {"ocr": None}, {"ocr_language": "eng"},
            {"ocr": False, "ocr_language": "eng"}, {"ocr": True, "full_text": False},
            {"ocr": True, "ocr_language": None}, {"ocr": True, "ocr_language": "fra"},
            {"ocr": True, "ocr_language": ["eng"]},
        ):
            with self.subTest(fields=fields):
                status, data = self.start(**fields)
                self.assertEqual((status, data["error"]["code"]), (400, "invalid_request"))
        self.server.job_manager.submit_start.assert_not_called()

    def manager(self, **options):
        builder = Mock()
        builder.return_value.start.side_effect = lambda topic, path, *, run: run
        builder.return_value.resume.return_value = ResearchRun.create("Sample")
        with patch.object(jobs, "WorkbenchInstanceGuard"), patch.object(jobs, "ActivityCoordinator"):
            manager = jobs.WorkflowJobManager(
                self.store, self.service.artifact_root, engine_builder=builder,
                executor=InlineExecutor(), provider_options=({"id": "arxiv"},), **options,
            )
        self.addCleanup(manager.shutdown)
        self.server.job_manager = manager
        return builder

    def test_ocr_command_storage_builder_and_interrupted_start_recovery(self):
        self.store.get_run.side_effect = RunNotFoundError("not created")
        for fields, language in (
            ({}, None), ({"ocr": False}, None), ({"ocr": True}, "eng"),
            ({"ocr": True, "ocr_language": "chi_sim"}, "chi_sim"),
            ({"ocr": True, "ocr_language": "eng+chi_sim"}, "eng+chi_sim"),
        ):
            with self.subTest(fields=fields):
                self.store.list_jobs.return_value = []
                builder = self.manager()
                status, job = self.start(**fields)
                self.assertEqual(status, 202)
                stored = self.store.put_job.call_args.args[0]
                self.assertEqual(stored.status, "succeeded")
                command = shlex.split(job["equivalent_command"])
                flags = [arg for arg in command if arg.startswith("--ocr")]
                self.assertEqual(flags, ["--ocr", f"--ocr-language={language}"] if language else [])
                self.store.list_jobs.return_value = [stored.evolve(status="interrupted")]
                recovered = self.manager()
                for mapping in (stored.request, builder.call_args.kwargs, recovered.call_args.kwargs):
                    if language:
                        self.assertEqual(mapping["ocr_language"], language)
                    else:
                        self.assertNotIn("ocr_language", mapping)
                prepared = recovered.return_value.start.call_args.kwargs["run"]
                self.assertEqual(prepared.run_id, job["run_id"])

    def test_resume_restores_only_saved_ocr(self):
        run = ResearchRun.create("Sample")
        self.store.get_run.return_value = run
        for language in ("eng+chi_sim", None):
            with self.subTest(language=language):
                builder = self.manager(
                    resume_settings_loader=lambda *_: (False, ("arxiv",), 2),
                    resume_full_text_loader=lambda *_: True,
                    resume_query_loader=lambda *_: (),
                    resume_budget_loader=lambda *_: None,
                    resume_profile_loader=lambda *_: None,
                )
                with patch.object(jobs, "load_resume_verification_mode", return_value="deterministic"), \
                        patch.object(jobs.runtime, "load_resume_ocr_language", return_value=language) as load:
                    status, _, _ = self.request(
                        f"/api/runs/{run.run_id}/resume", "POST", {}, token="token"
                    )
                self.assertEqual(status, 202)
                self.assertEqual(load.call_args.args[1], run.run_id)
                if language:
                    self.assertEqual(builder.call_args.kwargs["ocr_language"], language)
                else:
                    self.assertNotIn("ocr_language", builder.call_args.kwargs)
