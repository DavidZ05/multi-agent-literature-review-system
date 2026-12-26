"""Route JSON requests after the handler has checked the Host header."""

from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from ..request_validation import APIError
from . import actions
from .documents import document_page

if TYPE_CHECKING:
    from ..server import WorkbenchRequestHandler


def dispatch_get(handler: WorkbenchRequestHandler) -> tuple[int, object]:
    segments, query = handler._request_target()
    service = handler.server.workbench_service
    manager = handler.server.job_manager

    if (
        len(segments) == 7
        and segments[:2] == ["api", "runs"]
        and segments[3] == "documents"
        and segments[5] == "pages"
    ):
        return document_page(handler, segments, query)
    if segments == ["api", "runs"] and not query:
        return 200, service.list_runs()
    if len(segments) == 3 and segments[:2] == ["api", "runs"] and not query:
        return 200, service.get_run_detail(segments[2])
    if (
        len(segments) == 4
        and segments[:2] == ["api", "runs"]
        and segments[3] == "events"
        and not query
    ):
        return 200, service.get_run_detail(segments[2])["events"]
    if (
        len(segments) == 4
        and segments[:2] == ["api", "runs"]
        and segments[3] == "candidates"
    ):
        status = handler._candidate_status(query)
        return 200, service.list_candidates(segments[2], status)
    if (
        len(segments) == 3
        and segments[:2] == ["api", "jobs"]
        and not query
    ):
        return 200, manager.get_job(segments[2])
    if segments == ["api", "jobs"]:
        if query == {"status": ["active"]}:
            return 200, manager.list_jobs(active_only=True)
        if not query:
            return 200, manager.list_jobs()
        raise APIError(400, "invalid_request", "Request validation failed.")
    raise APIError(404, "not_found", "The requested resource was not found.")


def dispatch_post(handler: WorkbenchRequestHandler) -> tuple[int, object]:
    handler._require_mutation_access()
    segments, query = handler._request_target()
    if query:
        raise APIError(400, "invalid_request", "Request validation failed.")

    if segments == ["api", "plan"]:
        return actions.preview_plan(handler)
    if segments == ["api", "runs"]:
        body = handler._read_json_body()
        return 202, handler._start_run(body)
    if (
        len(segments) == 4
        and segments[:2] == ["api", "runs"]
        and segments[3]
        in {
            "resume",
            "cancel",
            "close-discovery",
            "retry-discovery",
            "research-decision",
            "evidence-decision",
            "import-pdf",
            "export",
        }
    ):
        body = handler._read_json_body()
        return handler._run_action(segments[2], segments[3], body)
    if (
        len(segments) == 6
        and segments[:2] == ["api", "runs"]
        and segments[3] == "candidates"
        and segments[5] in {"approve", "reject", "defer"}
    ):
        body = handler._read_json_body()
        return handler._candidate_action(
            segments[2],
            segments[4],
            segments[5],
            body,
        )
    raise APIError(404, "not_found", "The requested resource was not found.")


def dispatch_delete(handler: WorkbenchRequestHandler) -> tuple[int, object]:
    segments, query = handler._request_target()
    parsed = urlsplit(handler.path)
    if (
        len(segments) == 3
        and segments[:2] == ["api", "runs"]
        and not query
        and not parsed.fragment
        and parsed.path == f"/api/runs/{segments[2]}"
    ):
        handler._require_mutation_access()
        handler._require_empty_body()
        return 200, handler.server.workbench_service.delete_run(segments[2])
    raise APIError(404, "not_found", "The requested resource was not found.")
