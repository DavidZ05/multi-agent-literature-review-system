"""Project the ordered workflow journal into run and per-role measurements."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import math
from typing import Any

from src.literature_review.models import WorkflowEvent

_START = {"stage_started", "discovery_retry_started"}
_INTERRUPTED = {"run_interrupted", "discovery_retry_interrupted"}
_RESTART_BOUNDARIES = _START | _INTERRUPTED
_WAIT = {
    *_INTERRUPTED, "run_waiting", "run_paused", "stage_retry_wait",
    "stage_failed", "discovery_retry_wait", "discovery_retry_completed",
}
_STOP = {"run_cancelled", "run_completed"}
_MILLISECOND = timedelta(milliseconds=1)


def _times(events: list[WorkflowEvent]) -> tuple[int, int]:
    active = waiting = timedelta()
    started = paused = None
    previous = None
    saw_start = False
    for event in events:
        kind = event.event_type
        stamp = datetime.fromisoformat(event.created_at)
        if paused is not None and (kind in _START or kind in _STOP or kind == "run_resumed"):
            waiting += max(timedelta(), stamp - paused)
            paused = None
        # Restart markers are written by the new process, not at the crash.
        if started is not None and previous is not None and kind in _RESTART_BOUNDARIES:
            active += max(timedelta(), previous - started)
            started = None
        if kind in _START:
            saw_start = True
            started = stamp
        elif kind in _WAIT or kind in _STOP or kind in {"stage_completed", "stage_duration"}:
            if started is not None:
                active += max(timedelta(), stamp - started)
                started = None
            elif kind == "stage_duration" and not saw_start:
                # Standalone handler scopes have no engine start timestamp.
                duration = event.payload.get("duration_ms")
                if type(duration) is int and 0 <= duration <= 2**53:
                    active += timedelta(milliseconds=duration)
            if kind in _WAIT and paused is None:
                paused = stamp
            if kind in _STOP:
                break
        previous = stamp

    now = datetime.now(timezone.utc)
    if started is not None:
        active += max(timedelta(), now - started)
    if paused is not None:
        waiting += max(timedelta(), now - paused)
    return active // _MILLISECOND, waiting // _MILLISECOND


_COUNTS = ("calls", "retries", "failures", "reused")
_MEASURES = ("input_tokens", "output_tokens", "cost_usd")


def _total(rows: list[Mapping[str, Any]], key: str) -> int | float | None:
    # Never silently substitute a partial sum for an unknown budget amount.
    values = [row.get(key) for row in rows]
    if key == "cost_usd":
        try:
            if all(type(n) in (float, int) and n >= 0 and math.isfinite(n) for n in values):
                return math.fsum(values)
        except OverflowError:
            pass
        return None
    if all(type(n) is int and n >= 0 for n in values):
        return sum(values)
    return None


@dataclass
class _Invocation:
    role: Mapping[str, Any] | None = None
    requests: dict[str, Mapping[str, Any]] = field(default_factory=dict)

    def metrics(self) -> dict[str, Any]:
        role = self.role or {}
        reused = int(role.get("reused") is True)
        requests = list(self.requests.values())
        # An API-backed role is not a second call or a second failure. Its
        # inclusive duration already contains request latency and backoff.
        return {
            "calls": len(requests) or 1 - reused,
            "retries": _total(requests, "retries"),
            "failures": max(
                int(role.get("failed") is True),
                sum(r.get("failed") is True for r in requests),
            ),
            "reused": reused,
            "duration_ms": role.get("duration_ms") if role else _total(requests, "duration_ms"),
            **{key: _total(requests, key) for key in _MEASURES},
        }


def summarize_usage(events: list[WorkflowEvent]) -> dict[str, Any]:
    """Count logical calls, separating additional HTTP attempts from failures."""
    invocations: dict[tuple[str, str], _Invocation] = {}
    incomplete = False
    pending_start = False
    for event in events:
        # Modern agents emit usage before completion. Work predating the
        # first measurement cannot be priced by a later, instrumented resume.
        if not invocations:
            if event.event_type in {"agent_completed", "agent_failed", "agent_stage_completed"}:
                incomplete = True
            if pending_start and event.event_type in _RESTART_BOUNDARIES:
                incomplete = True
            if event.event_type == "agent_started":
                incomplete |= pending_start
                pending_start = True
        if event.event_type not in {"api_call_started", "api_usage", "agent_usage"}:
            continue
        data = event.payload
        agent_id, span_id = data.get("agent_id"), data.get("span_id")
        if not all(isinstance(s, str) and s for s in (agent_id, span_id)):
            incomplete = True
            continue
        call_id = data.get("call_id")
        if event.event_type != "agent_usage" and (not isinstance(call_id, str) or not call_id):
            incomplete = True
            continue
        span = invocations.setdefault((agent_id, span_id), _Invocation())
        if event.event_type == "agent_usage":
            span.role = data
        else:
            # An unfinished request has no usage or duration. Its final event
            # replaces the provisional record, including on failure.
            span.requests[call_id] = data

    by_agent: dict[str, list[Mapping[str, Any]]] = {}
    for (agent_id, _), span in invocations.items():
        by_agent.setdefault(agent_id, []).append(span.metrics())
    agents = [
        {
            "agent_id": agent_id,
            **{key: _total(rows, key) for key in (*_COUNTS, "duration_ms", *_MEASURES)},
        }
        for agent_id, rows in by_agent.items()
    ]
    active_ms, waiting_ms = _times(events)
    totals = {key: _total(agents, key) for key in (*_COUNTS, *_MEASURES)}
    if incomplete or (pending_start and not invocations):
        totals.update(dict.fromkeys(_MEASURES))
    if totals["input_tokens"] is None or totals["output_tokens"] is None:
        totals["cost_usd"] = None
    return {
        "agents": agents, "active_ms": active_ms, "waiting_ms": waiting_ms,
        **totals,
    }
