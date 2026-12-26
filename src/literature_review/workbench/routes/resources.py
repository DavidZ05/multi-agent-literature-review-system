"""Serve allowlisted static assets, fixed run downloads and event streams."""

from __future__ import annotations

import json
import sqlite3
import time
from typing import TYPE_CHECKING

from src.literature_review.storage import LocalArtifactStore, RunNotFoundError

from .. import request_validation as validation
from ..request_validation import APIError

if TYPE_CHECKING:
    from ..server import WorkbenchRequestHandler


STATIC_ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
}
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; "
    "connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; "
    "frame-ancestors 'none'"
)
CONFIG_MARKER = b"__WORKBENCH_CONFIG__"


def serve_event_stream(handler: WorkbenchRequestHandler) -> None:
    try:
        cursor = handler._event_stream_cursor()
    except APIError as exc:
        handler._send_json(exc.status, exc.payload())
        return
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Connection", "keep-alive")
    handler.send_header("X-Accel-Buffering", "no")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    heartbeat_at = time.monotonic() + 5.0
    try:
        handler.wfile.write(b": connected\nretry: 2000\n\n")
        handler.wfile.flush()
        while True:
            events = handler.server.workbench_service.store.list_workbench_events(
                after_id=cursor,
                limit=100,
            )
            if events:
                for event in events:
                    cursor = int(event["event_id"])
                    body = json.dumps(
                        event,
                        ensure_ascii=True,
                        separators=(",", ":"),
                    )
                    handler.wfile.write(
                        (
                            f"id: {cursor}\n"
                            "event: change\n"
                            f"data: {body}\n\n"
                        ).encode("ascii")
                    )
                handler.wfile.flush()
                heartbeat_at = time.monotonic() + 5.0
                continue
            if time.monotonic() >= heartbeat_at:
                handler.wfile.write(b": heartbeat\n\n")
                handler.wfile.flush()
                heartbeat_at = time.monotonic() + 5.0
            time.sleep(0.2)
    except (OSError, sqlite3.Error, ValueError):
        return


def event_stream_cursor(handler: WorkbenchRequestHandler) -> int:
    segments, query = handler._request_target()
    if segments != ["api", "stream"]:
        raise APIError(404, "not_found", "The requested resource was not found.")
    cursor = validation.event_stream_cursor(handler.headers, query)
    if cursor is None:
        return handler.server.workbench_service.store.latest_workbench_event_id()
    return cursor


def serve_static(handler: WorkbenchRequestHandler, request_path: str) -> None:
    filename, content_type = STATIC_ASSETS[request_path]
    try:
        body = (handler.server.static_root / filename).read_bytes()
        if request_path == "/":
            body = handler._inject_workbench_config(body)
    except (OSError, ValueError):
        handler._send_not_found()
        return

    handler.send_response(200)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Content-Security-Policy", CONTENT_SECURITY_POLICY)
    handler.send_header("X-Frame-Options", "DENY")
    handler.end_headers()
    handler.wfile.write(body)


def serve_run_download(handler: WorkbenchRequestHandler) -> bool:
    try:
        segments, query = handler._request_target()
    except APIError:
        return False
    if (
        len(segments) != 5
        or segments[:2] != ["api", "runs"]
        or segments[3] != "download"
        or query
        or segments[4] not in {"survey", "audit"}
    ):
        return False
    run_id = segments[2]
    try:
        handler.server.workbench_service.store.get_run(run_id)
        artifact_store = LocalArtifactStore(
            handler.server.workbench_service.artifact_root
        )
        if segments[4] == "survey":
            path = artifact_store.path_for(run_id, "final/survey.md")
            content_type = "text/markdown; charset=utf-8"
            filename = f"{run_id}-survey.md"
        else:
            path = artifact_store.path_for(
                run_id,
                f"exports/{run_id}-audit.zip",
            )
            content_type = "application/zip"
            filename = f"{run_id}-audit.zip"
        body = path.read_bytes()
    except (FileNotFoundError, RunNotFoundError, ValueError):
        handler._send_not_found()
        return True
    handler.send_response(200)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Disposition", f'attachment; filename="{filename}"')
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    handler.wfile.write(body)
    return True


def inject_workbench_config(handler: WorkbenchRequestHandler, template: bytes) -> bytes:
    if template.count(CONFIG_MARKER) != 1:
        raise ValueError("index template must contain one config marker")
    config = json.dumps(
        {
            "mutationToken": handler.server.mutation_token,
            "defaultCorpusPath": handler.server.default_corpus_path,
            "databasePath": handler.server.database_path,
            "artifactRoot": handler.server.artifact_root,
            "providers": list(handler.server.job_manager.provider_options),
        },
        ensure_ascii=True,
        separators=(",", ":"),
    )
    safe_config = (
        config.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    return template.replace(CONFIG_MARKER, safe_config.encode("ascii"))
