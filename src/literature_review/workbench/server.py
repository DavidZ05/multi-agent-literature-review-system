from __future__ import annotations

from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
from typing import Any
from urllib.parse import urlsplit

from src.literature_review.activity import RunBusy, RunDeletionBusy
from src.literature_review.models import CandidateStatus
from src.literature_review.storage import (
    CandidateDecisionNotAllowedError,
    CandidateNotFoundError,
    RunNotFoundError,
)
from src.literature_review.workbench import request_validation as validation
from src.literature_review.workbench.discovery_service import EmptyCorpusError
from src.literature_review.workbench.jobs import (
    DuplicateResumeJobError,
    JobNotFoundError,
    WorkflowJobManager,
)
from src.literature_review.workbench.request_validation import APIError as _APIError
from src.literature_review.workbench.research_service import ResearchApprovalRequired
from src.literature_review.workbench.routes import actions, dispatch, resources
from src.literature_review.workbench.service import (
    PendingCandidatesError,
    RunDeletionConflictError,
    RunNotDeletableError,
    WorkbenchService,
)


MAX_JSON_BODY_BYTES = 1024 * 1024
_DEFAULT_STATIC_ROOT = Path(__file__).with_name("static")
_STATIC_ASSETS = resources.STATIC_ASSETS
_CONTENT_SECURITY_POLICY = resources.CONTENT_SECURITY_POLICY
_CONFIG_MARKER = resources.CONFIG_MARKER


class WorkbenchHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        service: WorkbenchService,
        job_manager: WorkflowJobManager,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        mutation_token: str | None = None,
        static_root: Path | None = None,
        default_corpus_path: Path | None = None,
    ) -> None:
        if not isinstance(host, str) or host.lower() not in {
            "127.0.0.1",
            "localhost",
        }:
            raise ValueError("host must be a loopback hostname or address")
        host = host.lower()
        service_artifact_root = Path(service.artifact_root).expanduser().resolve()
        manager_artifact_root = Path(job_manager.artifact_root).expanduser().resolve()
        if service_artifact_root != manager_artifact_root:
            raise ValueError(
                "workbench service and job manager artifact roots must match"
            )
        self.workbench_service = service
        # HTTP always advertises the plan fields, even on pre-plan runs.
        self.workbench_service.include_empty_plan_details = True
        self.job_manager = job_manager
        self.mutation_token = (
            secrets.token_urlsafe() if mutation_token is None else mutation_token
        )
        if not isinstance(self.mutation_token, str) or not self.mutation_token:
            raise ValueError("mutation_token must be a nonempty string")
        self.static_root = (
            _DEFAULT_STATIC_ROOT if static_root is None else Path(static_root)
        )
        self.default_corpus_path = (
            None
            if default_corpus_path is None
            else str(Path(default_corpus_path))
        )
        self.database_path = str(service.store.path.expanduser().resolve())
        self.artifact_root = str(manager_artifact_root)
        super().__init__((host, port), WorkbenchRequestHandler)

    @property
    def allowed_origins(self) -> frozenset[str]:
        port = self.server_address[1]
        return frozenset(
            {
                f"http://127.0.0.1:{port}",
                f"http://localhost:{port}",
            }
        )

    @property
    def allowed_hosts(self) -> frozenset[str]:
        port = self.server_address[1]
        return frozenset(
            {
                "127.0.0.1",
                "localhost",
                f"127.0.0.1:{port}",
                f"localhost:{port}",
            }
        )


class WorkbenchRequestHandler(BaseHTTPRequestHandler):
    server: WorkbenchHTTPServer

    def do_GET(self) -> None:
        if not self._require_allowed_host():
            return
        request_path = urlsplit(self.path).path
        if request_path == "/api/stream":
            self._serve_event_stream()
            return
        if request_path in _STATIC_ASSETS:
            self._serve_static(request_path)
            return
        if self._serve_run_download():
            return
        self._handle(self._dispatch_get)

    def do_POST(self) -> None:
        if not self._require_allowed_host():
            return
        self._handle(self._dispatch_post)

    def do_DELETE(self) -> None:
        if not self._require_allowed_host():
            return
        self._handle(self._dispatch_delete)

    def do_HEAD(self) -> None:
        if not self._require_allowed_host(include_body=False):
            return
        self._send_not_found(include_body=False)

    def do_OPTIONS(self) -> None:
        if not self._require_allowed_host():
            return
        self._send_not_found()

    def do_PATCH(self) -> None:
        if not self._require_allowed_host():
            return
        self._send_not_found()

    def do_PUT(self) -> None:
        if not self._require_allowed_host():
            return
        self._send_not_found()

    def do_TRACE(self) -> None:
        if not self._require_allowed_host():
            return
        self._send_not_found()

    def send_error(
        self,
        code: int,
        message: str | None = None,
        explain: str | None = None,
    ) -> None:
        include_body = self.command != "HEAD"
        if int(code) == 501:
            self._send_error(
                501,
                "unsupported_method",
                "The requested method is not supported.",
                include_body=include_body,
            )
            return
        self._send_error(
            int(code),
            "http_error",
            "The HTTP request could not be processed.",
            include_body=include_body,
        )

    def log_message(self, format: str, *args: object) -> None:
        return

    def _handle(self, operation: Any) -> None:
        try:
            status, payload = operation()
        except _APIError as exc:
            self._send_json(exc.status, exc.payload())
        except (RunNotFoundError, CandidateNotFoundError, JobNotFoundError):
            self._send_error(404, "not_found", "The requested resource was not found.")
        except PendingCandidatesError as exc:
            self._send_error(
                409,
                "pending_candidates",
                "Pending candidates must be resolved first.",
                pending_count=exc.pending_count,
            )
        except EmptyCorpusError as exc:
            self._send_error(409, "empty_corpus", str(exc), run_id=exc.run_id)
        except ResearchApprovalRequired as exc:
            self._send_error(409, "research_approval_required", str(exc), run_id=exc.run_id)
        except CandidateDecisionNotAllowedError as exc:
            self._send_error(
                409,
                "approval_not_allowed",
                "Candidate decisions are only allowed at the approval gate.",
                run_id=exc.run_id,
                candidate_id=exc.candidate_id,
            )
        except RunNotDeletableError as exc:
            self._send_error(
                409,
                "run_not_deletable",
                "The run cannot be deleted in its current state.",
                run_id=exc.run_id,
                run_status=exc.status.value,
            )
        except RunDeletionConflictError as exc:
            self._send_error(
                409,
                "run_deletion_conflict",
                "The run changed state during deletion.",
                run_id=exc.run_id,
                expected_status=exc.expected_status.value,
                actual_status=exc.actual_status.value,
            )
        except RunBusy as exc:
            self._send_error(
                409,
                "run_busy",
                "The run has workflow activity in progress.",
                run_id=exc.run_id,
            )
        except RunDeletionBusy as exc:
            self._send_error(
                409,
                "run_deletion_busy",
                "Artifact deletion is in progress.",
                run_id=exc.run_id,
            )
        except DuplicateResumeJobError as exc:
            self._send_error(
                409,
                "duplicate_resume_job",
                "A resume job is already active for this run.",
                existing_job_id=exc.existing_job_id,
            )
        except (KeyError, TypeError, ValueError):
            self._send_error(400, "invalid_request", "Request validation failed.")
        except Exception:
            self._send_error(
                500,
                "internal_error",
                "An internal server error occurred.",
            )
        else:
            self._send_json(status, payload)

    def _dispatch_get(self) -> tuple[int, object]:
        return dispatch.dispatch_get(self)

    def _dispatch_post(self) -> tuple[int, object]:
        return dispatch.dispatch_post(self)

    def _dispatch_delete(self) -> tuple[int, object]:
        return dispatch.dispatch_delete(self)

    def _start_run(self, body: Mapping[str, object]) -> dict[str, object]:
        return actions.start_run(self, body)

    def _run_action(
        self,
        run_id: str,
        action: str,
        body: Mapping[str, object],
    ) -> tuple[int, object]:
        return actions.run_action(self, run_id, action, body)

    def _candidate_action(
        self,
        run_id: str,
        candidate_id: str,
        action: str,
        body: Mapping[str, object],
    ) -> tuple[int, object]:
        return actions.candidate_action(self, run_id, candidate_id, action, body)

    def _require_mutation_access(self) -> None:
        validation.require_mutation_access(
            self.headers, self.server.mutation_token, self.server.allowed_origins
        )

    def _require_allowed_host(self, *, include_body: bool = True) -> bool:
        if validation.has_allowed_host(self.headers, self.server.allowed_hosts):
            return True
        self._send_error(
            421,
            "misdirected_request",
            "The request Host is not accepted by this local Workbench.",
            include_body=include_body,
        )
        return False

    def _read_json_body(self) -> Mapping[str, object]:
        return validation.read_json_body(
            self.headers, self.rfile, max_bytes=MAX_JSON_BODY_BYTES
        )

    def _require_empty_body(self) -> None:
        validation.require_empty_body(self.headers)

    def _request_target(self) -> tuple[list[str], dict[str, list[str]]]:
        return validation.request_target(self.path)

    @staticmethod
    def _candidate_status(
        query: dict[str, list[str]],
    ) -> CandidateStatus | None:
        if not query:
            return None
        if set(query) != {"status"} or len(query["status"]) != 1:
            raise _APIError(400, "invalid_request", "Request validation failed.")
        try:
            return CandidateStatus(query["status"][0])
        except ValueError as exc:
            raise _APIError(
                400,
                "invalid_request",
                "Request validation failed.",
            ) from exc

    @staticmethod
    def _require_fields(
        body: Mapping[str, object],
        expected: set[str],
    ) -> None:
        if set(body) != expected:
            raise _APIError(400, "invalid_request", "Request validation failed.")

    @staticmethod
    def _string_field(body: Mapping[str, object], name: str) -> str:
        value = body[name]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} must be a nonblank string")
        return value

    def _send_not_found(self, *, include_body: bool = True) -> None:
        self._send_error(
            404,
            "not_found",
            "The requested resource was not found.",
            include_body=include_body,
        )

    def _send_error(
        self,
        status: int,
        code: str,
        message: str,
        *,
        include_body: bool = True,
        **fields: object,
    ) -> None:
        self._send_json(
            status,
            {"error": {"code": code, "message": message, **fields}},
            include_body=include_body,
        )

    def _send_json(
        self,
        status: int,
        payload: object,
        *,
        include_body: bool = True,
    ) -> None:
        body = json.dumps(
            payload,
            ensure_ascii=True,
            separators=(",", ":"),
        ).encode("utf-8")
        self.send_response(status)
        if status == 503:
            self.send_header("Retry-After", "1")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if include_body:
            self.wfile.write(body)

    def _serve_event_stream(self) -> None:
        return resources.serve_event_stream(self)

    def _event_stream_cursor(self) -> int:
        return resources.event_stream_cursor(self)

    def _serve_static(self, request_path: str) -> None:
        return resources.serve_static(self, request_path)

    def _serve_run_download(self) -> bool:
        return resources.serve_run_download(self)

    def _inject_workbench_config(self, template: bytes) -> bytes:
        return resources.inject_workbench_config(self, template)


def create_workbench_server(
    service: WorkbenchService,
    job_manager: WorkflowJobManager,
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    mutation_token: str | None = None,
    static_root: Path | None = None,
    default_corpus_path: Path | None = None,
) -> WorkbenchHTTPServer:
    return WorkbenchHTTPServer(
        service,
        job_manager,
        host=host,
        port=port,
        mutation_token=mutation_token,
        static_root=static_root,
        default_corpus_path=default_corpus_path,
    )


__all__ = [
    "MAX_JSON_BODY_BYTES",
    "WorkbenchHTTPServer",
    "WorkbenchRequestHandler",
    "create_workbench_server",
]
