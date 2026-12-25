"""Run-local usage accounting. Only numeric measurements and role IDs are stored."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
import json
import math
import os
import time
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from .summary import summarize_usage

if TYPE_CHECKING:
    from src.literature_review.models import WorkflowStage
    from src.literature_review.workflow.engine import WorkflowStore

__all__ = ["APIMeasurement", "summarize_usage", "track_agent", "track_api", "track_stage"]


def _price(model: str, inputs: int | None, outputs: int | None) -> float | None:
    if inputs is None or outputs is None:
        return None
    try:
        table = json.loads(os.environ.get("LITERATURE_REVIEW_PRICING_JSON", "{}"))
        rates = table[model]
        incoming, outgoing = rates["input"], rates["output"]
        for rate in (incoming, outgoing):
            if type(rate) not in (float, int) or not math.isfinite(rate) or rate < 0:
                return None
        cost = (inputs * incoming + outputs * outgoing) / 1_000_000
        return cost if math.isfinite(cost) else None
    except (TypeError, KeyError, ValueError, OverflowError, RecursionError):
        # Optional pricing must not invalidate an otherwise useful model response.
        return None


def _token_count(value: object) -> int | None:
    return value if type(value) is int and 0 <= value <= 2**63 - 1 else None


@dataclass
class APIMeasurement:
    retries: int = 0
    uncertain_dispatch: bool = False
    input_tokens: int | None = None
    output_tokens: int | None = None

    def record_usage(self, usage: object) -> None:
        # A response after a transport failure cannot account for the earlier
        # request, which may have reached the provider despite the timeout.
        if not isinstance(usage, dict) or self.uncertain_dispatch:
            return
        self.input_tokens = _token_count(
            usage.get("prompt_tokens", usage.get("input_tokens"))
        )
        self.output_tokens = _token_count(
            usage.get("completion_tokens", usage.get("output_tokens"))
        )


@dataclass(frozen=True)
class _Scope:
    store: WorkflowStore
    run_id: str
    stage: WorkflowStage
    agent_id: str | None = None
    span_id: str | None = None
    api: APIMeasurement | None = None

    def emit(self, kind: str, **payload: Any) -> None:
        self.store.append_event(self.run_id, kind, payload, self.stage)


_scope: ContextVar[_Scope | None] = ContextVar("usage_scope", default=None)


def _elapsed(start: int) -> int:
    return (time.monotonic_ns() - start) // 1_000_000


@contextmanager
def track_stage(store: WorkflowStore, run_id: str, stage: WorkflowStage) -> Iterator[None]:
    scope = _Scope(store, run_id, stage)
    token = _scope.set(scope)
    start = time.monotonic_ns()
    try:
        yield
    except BaseException:
        # Only successful handlers get a matching stage_completed timestamp.
        scope.emit("stage_duration", duration_ms=_elapsed(start))
        raise
    finally:
        _scope.reset(token)


@contextmanager
def track_agent(agent_id: str, *, reused: bool = False) -> Iterator[None]:
    scope = _scope.get()
    if scope is None:
        yield
        return
    span_id = uuid4().hex
    token = _scope.set(replace(scope, agent_id=agent_id, span_id=span_id, api=None))
    start = time.monotonic_ns()
    failed = True
    try:
        yield
        failed = False
    finally:
        _scope.reset(token)
        scope.emit(
            "agent_usage", span_id=span_id, agent_id=agent_id,
            duration_ms=_elapsed(start), failed=failed, reused=reused,
        )


@contextmanager
def track_api(agent_id: str, model: str) -> Iterator[APIMeasurement]:
    scope = _scope.get()
    if scope is None:
        yield APIMeasurement()
        return
    # RuntimeAwareAgent also wraps injected clients, which may expose no usage.
    # The built-in client enriches that same measurement or works standalone.
    if scope.api is not None:
        yield scope.api
        return
    measurement = APIMeasurement()
    call_id = uuid4().hex
    identity = {
        "agent_id": scope.agent_id or agent_id,
        "span_id": scope.span_id or call_id,
        "call_id": call_id,
    }
    # A process killed after dispatch must not look like a zero-cost call.
    scope.emit("api_call_started", **identity)
    token = _scope.set(replace(scope, api=measurement))
    start = time.monotonic_ns()
    failed = True
    try:
        yield measurement
        failed = False
    finally:
        _scope.reset(token)
        scope.emit(
            "api_usage", **identity, duration_ms=_elapsed(start), failed=failed,
            retries=measurement.retries, input_tokens=measurement.input_tokens,
            output_tokens=measurement.output_tokens,
            cost_usd=_price(model, measurement.input_tokens, measurement.output_tokens),
        )
