"""Validate new requests and restore pinned settings under the resume lock."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from src.literature_review import runtime
from src.literature_review.activity import ActivityCoordinator
from src.literature_review.commands.plans import _approved_plan, _start_corpus
from src.literature_review.discovery.budget import ResearchBudget
from src.literature_review.models import ResearchRun, WorkflowStage
from src.literature_review.profiles import ReviewProfile
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore
from src.literature_review.workbench.discovery_service import require_discovery_ready
from src.literature_review.workbench.evidence_service import resolve_verification_mode
from src.literature_review.workbench.research_service import (
    enabled_budget,
    require_idle,
    require_initial_discovery,
    require_research_ready,
)
from src.literature_review.workflow import PersistentWorkflowEngine


@dataclass(frozen=True)
class StartSettings:
    corpus: Path
    profile: ReviewProfile | None
    verification_mode: str | None
    ocr_language: str | None
    budget: ResearchBudget | None


def prepare_start(args: argparse.Namespace) -> StartSettings:
    if args.ocr and not args.full_text:
        raise ValueError("--ocr requires --full-text")
    if args.ocr_language is not None and not args.ocr:
        raise ValueError("--ocr-language requires --ocr")
    language = (args.ocr_language or "eng") if args.ocr else None
    mode = resolve_verification_mode(args.full_text, args.verification_mode)
    budget = enabled_budget(
        ResearchBudget.from_dict({
            key.removeprefix("research_"): value
            for key, value in vars(args).items()
            if key.startswith("research_") and value is not None
        }),
        args.discover,
    )
    profile = _approved_plan(args)
    return StartSettings(_start_corpus(args, profile), profile, mode, language, budget)


def _optional_settings(
    mode: str | None, language: str | None, budget: ResearchBudget | None
) -> dict[str, Any]:
    # Older engines and saved requests omit disabled options entirely.
    options: dict[str, Any] = {}
    if mode:
        options["verification_mode"] = mode
    if language is not None:
        options["ocr_language"] = language
    if budget:
        options["research_budget"] = budget
    return options


def _queries(args: argparse.Namespace) -> tuple[str, ...]:
    if len(args.query) > 8:
        raise ValueError("at most 8 queries are allowed")
    return tuple(args.query)


def start_run(
    args: argparse.Namespace,
    store: SQLiteWorkflowStore,
    settings: StartSettings,
    build_engine: Callable[..., PersistentWorkflowEngine],
) -> ResearchRun:
    engine = build_engine(
        store,
        args.artifacts,
        discovery_enabled=args.discover,
        full_text_enabled=args.full_text,
        providers=tuple(args.providers),
        max_results=args.max_results,
        query_texts=_queries(args),
        review_profile=settings.profile,
        **_optional_settings(settings.verification_mode, settings.ocr_language, settings.budget),
    )
    return engine.start(args.topic, settings.corpus)


def resume_run(
    args: argparse.Namespace,
    store: SQLiteWorkflowStore,
    build_engine: Callable[..., PersistentWorkflowEngine],
) -> ResearchRun:
    activity = ActivityCoordinator.for_artifact_root(args.artifacts)
    run_id = args.run_id
    with activity.reserve_resume(run_id) as reservation, reservation.activate():
        stored_run = store.get_run(run_id)
        require_idle(store, run_id)
        require_research_ready(store, stored_run)
        if stored_run.current_stage == WorkflowStage.AWAITING_CORPUS_APPROVAL:
            require_discovery_ready(store, args.artifacts, run_id)

        artifacts = LocalArtifactStore(args.artifacts)
        enabled, providers, max_results = runtime.load_resume_settings(artifacts, run_id)
        queries = runtime.load_resume_query_texts(artifacts, run_id)
        mode = runtime.load_resume_verification_mode(artifacts, run_id)
        language = runtime.load_resume_ocr_language(artifacts, run_id)
        profile = runtime.load_resume_profile(artifacts, run_id)
        budget = enabled_budget(runtime.load_resume_budget(artifacts, run_id), enabled)
        engine = build_engine(
            store,
            args.artifacts,
            discovery_enabled=enabled,
            providers=providers,
            max_results=max_results,
            query_texts=queries,
            full_text_enabled=mode is not None,
            review_profile=profile,
            **_optional_settings(mode, language, budget),
        )
        return engine.resume(run_id)


def retry_run(
    args: argparse.Namespace,
    store: SQLiteWorkflowStore,
    retry_discovery: Callable[..., ResearchRun],
) -> ResearchRun:
    queries = _queries(args)
    activity = ActivityCoordinator.for_artifact_root(args.artifacts)
    with activity.reserve_resume(args.run_id) as reservation, reservation.activate():
        require_idle(store, args.run_id)
        require_initial_discovery(store, store.get_run(args.run_id))
        return retry_discovery(
            store, args.artifacts, args.run_id,
            providers=tuple(args.providers),
            max_results=args.max_results,
            query_texts=queries,
        )
