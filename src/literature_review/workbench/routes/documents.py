"""Read a rendered page by identifier only; rendering belongs to the service."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from ..pages import ViewerBusy
from ..request_validation import APIError

if TYPE_CHECKING:
    from ..server import WorkbenchRequestHandler


_IDENTIFIER = re.compile(r"[A-Za-z0-9_-]+")


def document_page(
    handler: WorkbenchRequestHandler,
    segments: list[str],
    query: dict[str, list[str]],
) -> tuple[int, object]:
    target = urlsplit(handler.path)
    if target.fragment or target.path != "/" + "/".join(segments):
        raise APIError(404, "not_found", "The requested resource was not found.")
    run_id, document_id, number = segments[2], segments[4], segments[6]
    if not _IDENTIFIER.fullmatch(run_id) or not _IDENTIFIER.fullmatch(document_id):
        raise ValueError("invalid identifier")
    if not re.fullmatch(r"[1-9][0-9]{0,8}", number):
        raise ValueError("invalid page number")
    chunk_id = None
    if query:
        if set(query) != {"chunk_id"} or len(query["chunk_id"]) != 1:
            raise ValueError("expected a single chunk_id")
        chunk_id = query["chunk_id"][0]
        if not _IDENTIFIER.fullmatch(chunk_id):
            raise ValueError("invalid chunk_id")
    try:
        page = handler.server.workbench_service.document_page(
            run_id, document_id, int(number), chunk_id=chunk_id
        )
    except ViewerBusy as exc:
        raise APIError(503, "pdf_viewer_busy", "PDF viewer busy; retry shortly.") from exc
    except FileNotFoundError as exc:
        raise APIError(404, "not_found", "The requested resource was not found.") from exc
    return 200, page
