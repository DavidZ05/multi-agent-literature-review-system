"""HTTP request checks that do not depend on a live Workbench server."""

from __future__ import annotations

import hmac
from http.client import HTTPMessage
import json
from typing import BinaryIO
from urllib.parse import parse_qs, unquote, urlsplit


class APIError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        **fields: object,
    ) -> None:
        self.status = status
        self.code = code
        self.message = message
        self.fields = fields
        super().__init__(message)

    def payload(self) -> dict[str, object]:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                **self.fields,
            }
        }


def has_allowed_host(headers: HTTPMessage, allowed_hosts: frozenset[str]) -> bool:
    hosts = headers.get_all("Host", [])
    return (
        len(hosts) == 1
        and hosts[0].isascii()
        and hosts[0].strip().lower() in allowed_hosts
    )


def require_mutation_access(
    headers: HTTPMessage,
    mutation_token: str,
    allowed_origins: frozenset[str],
) -> None:
    tokens = headers.get_all("X-Workbench-Token", [])
    if len(tokens) != 1 or not hmac.compare_digest(tokens[0], mutation_token):
        raise APIError(403, "forbidden", "Mutation access was denied.")

    origins = headers.get_all("Origin", [])
    if not origins:
        return
    if len(origins) != 1 or _normalize_origin(origins[0]) not in allowed_origins:
        raise APIError(403, "forbidden", "Mutation access was denied.")


def _normalize_origin(origin: str) -> str | None:
    try:
        parsed = urlsplit(origin)
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme.lower() != "http"
        or parsed.hostname is None
        or port is None
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
    ):
        return None
    return f"http://{parsed.hostname.lower()}:{port}"


def read_json_body(
    headers: HTTPMessage, stream: BinaryIO, *, max_bytes: int
) -> dict[str, object]:
    content_type = headers.get_content_type()
    if content_type != "application/json":
        raise APIError(
            415,
            "unsupported_media_type",
            "Content-Type must be application/json.",
        )
    if headers.get_all("Transfer-Encoding", []):
        raise APIError(400, "invalid_request", "Request body is invalid.")
    content_lengths = headers.get_all("Content-Length", [])
    if len(content_lengths) != 1:
        raise APIError(400, "invalid_request", "Request body is invalid.")
    content_length = content_lengths[0]
    if (
        not content_length
        or not content_length.isascii()
        or not content_length.isdigit()
        or (len(content_length) > 1 and content_length.startswith("0"))
    ):
        raise APIError(400, "invalid_request", "Request body is invalid.")
    length = int(content_length)
    if length > max_bytes:
        raise APIError(
            413,
            "payload_too_large",
            "Request body exceeds the 1 MiB limit.",
        )
    try:
        value = json.loads(stream.read(length).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise APIError(
            400,
            "invalid_json",
            "Request body must contain valid JSON.",
        ) from exc
    if not isinstance(value, dict):
        raise APIError(
            400,
            "invalid_request",
            "Request body must be a JSON object.",
        )
    return value


def require_empty_body(headers: HTTPMessage) -> None:
    if headers.get_all("Transfer-Encoding", []):
        raise APIError(400, "invalid_request", "Request body is invalid.")
    content_lengths = headers.get_all("Content-Length", [])
    if not content_lengths:
        return
    if len(content_lengths) != 1 or content_lengths[0] != "0":
        raise APIError(400, "invalid_request", "Request body is invalid.")


def request_target(path: str) -> tuple[list[str], dict[str, list[str]]]:
    parsed = urlsplit(path)
    try:
        segments = [
            unquote(segment, encoding="utf-8", errors="strict")
            for segment in parsed.path.split("/")
            if segment
        ]
    except UnicodeDecodeError as exc:
        raise APIError(
            400,
            "invalid_request",
            "Request target is invalid.",
        ) from exc
    return segments, parse_qs(parsed.query, keep_blank_values=True)


def event_stream_cursor(
    headers: HTTPMessage, query: dict[str, list[str]]
) -> int | None:
    if query and set(query) != {"after"}:
        raise APIError(400, "invalid_request", "Request validation failed.")
    values: list[str] = []
    if "after" in query:
        values.extend(query["after"])
    header_values = headers.get_all("Last-Event-ID", [])
    if len(header_values) > 1 or (values and header_values):
        raise APIError(400, "invalid_request", "Request validation failed.")
    values.extend(header_values)
    if not values:
        return None
    if len(values) != 1 or not values[0].isascii() or not values[0].isdigit():
        raise APIError(400, "invalid_request", "Request validation failed.")
    return int(values[0])
