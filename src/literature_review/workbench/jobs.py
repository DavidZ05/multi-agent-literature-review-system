from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import CancelledError, Executor, Future, ThreadPoolExecutor
import inspect
from dataclasses import dataclass, field, replace
import json
import logging
import os
from pathlib import Path
import re
import shlex
import threading
from typing import Any, Protocol
from uuid import uuid4

from src.literature_review import runtime
from src.literature_review.activity import (
    ActivityCoordinator,
    ActivityReservation,
    RunBusy,
    RunDeletionBusy,
    WorkbenchInstanceGuard,
)
from src.literature_review.discovery.budget import ResearchBudget
from src.literature_review.job_state import ACTIVE_JOB_STATUSES, WorkflowJob
from src.literature_review.models import (
    ResearchRun,
    RunStatus,
    WorkflowStage,
    utc_now_iso,
)
from src.literature_review.planning import resolve_plan_corpus
from src.literature_review.plugins import build_provider_registry
from src.literature_review.profiles import ReviewProfile
from src.literature_review.runtime import (
    build_engine,
    load_resume_budget,
    load_resume_full_text,
    load_resume_profile,
    load_resume_query_texts,
    load_resume_settings,
    load_resume_verification_mode,
    retry_discovery,
)
from src.literature_review.storage import (
    LocalArtifactStore,
    RunNotFoundError,
    SQLiteWorkflowStore,
)
from src.literature_review.verification.settings import VerificationSettings
from src.literature_review.workbench.discovery_service import (
    PendingCandidatesError,
    require_discovery_ready,
)
from src.literature_review.workbench.evidence_service import resolve_verification_mode
from src.literature_review.workbench.research_service import (
    EMPTY_SEED,
    ResearchApprovalRequired,
    enabled_budget,
    require_idle,
    require_initial_discovery,
    require_research_ready,
)


_COMMAND_PREFIX = ("python3", "-m", "src.memory_review_pipeline")
_LOGGER = logging.getLogger(__name__)
_PROVIDER_ID = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_MAX_AUTOMATIC_RECOVERIES = 3
_RESUME_PROGRESS_EVENTS = frozenset({
    "run_resumed",
    "stage_started",
    "stage_checkpoint_reused",
    "stage_completed",
    "stage_transition",
    "stage_failed",
    "stage_retry_wait",
    "run_waiting",
})


class WorkflowEngine(Protocol):
    def start(
        self,
        topic: str,
        corpus_path: Path,
        *,
        run: ResearchRun | None = None,
    ) -> ResearchRun: ...

    def resume(self, run_id: str) -> ResearchRun: ...


EngineBuilder = Callable[..., WorkflowEngine]
ResumeSettingsLoader = Callable[
    [LocalArtifactStore, str],
    tuple[bool, tuple[str, ...], int],
]
ResumeQueryLoader = Callable[[LocalArtifactStore, str], tuple[str, ...]]
ResumeFullTextLoader = Callable[[LocalArtifactStore, str], bool]
ResumeProfileLoader = Callable[[LocalArtifactStore, str], ReviewProfile | None]
ResumeBudgetLoader = Callable[[LocalArtifactStore, str], ResearchBudget | None]


def request_budget(request: Mapping[str, object]) -> ResearchBudget | None:
    if "research_budget" not in request:
        return None
    return ResearchBudget.from_dict(request["research_budget"])


def approved_plan(request: Mapping[str, object]) -> ReviewProfile | None:
    if "research_plan" not in request and "plan_approved" not in request:
        return None
    value = request.get("research_plan")
    if request.get("plan_approved") is not True or not isinstance(value, dict):
        raise ValueError("research_plan requires explicit approval")
    return ReviewProfile.from_dict(value)


@dataclass(frozen=True)
class StartRunRequest:
    topic: str
    corpus_path: Path | None
    discovery_enabled: bool = False
    full_text_enabled: bool = False
    providers: tuple[str, ...] = ("arxiv", "semantic_scholar")
    max_results: int = 10
    query_texts: tuple[str, ...] = ()
    research_plan: ReviewProfile | None = None
    research_budget: ResearchBudget | None = None
    verification_mode: str | None = None
    ocr_language: str | None = None
    verification_pin: str | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.topic, str):
            raise TypeError("topic must be a string")
        topic = self.topic.strip()
        if not topic:
            raise ValueError("topic must be nonblank")

        if not isinstance(self.discovery_enabled, bool):
            raise TypeError("discovery_enabled must be a boolean")
        if not isinstance(self.full_text_enabled, bool):
            raise TypeError("full_text_enabled must be a boolean")
        if self.ocr_language is not None:
            from src.literature_review.documents.options import validate_ocr
            validate_ocr(self.ocr_language, self.full_text_enabled)
        if self.full_text_enabled:
            settings = VerificationSettings.from_env(dict(os.environ), self.verification_mode)
            mode = settings.mode
            object.__setattr__(self, "verification_pin", settings.public_pin())
        else:
            mode = resolve_verification_mode(False, self.verification_mode)
        budget = enabled_budget(self.research_budget, self.discovery_enabled)

        providers = self._normalize_providers(self.providers)
        invalid = [provider for provider in providers if not _PROVIDER_ID.fullmatch(provider)]
        if invalid:
            raise ValueError(f"invalid provider id: {invalid[0]}")
        if self.discovery_enabled and not providers:
            raise ValueError("providers must be nonempty when discovery is enabled")

        if isinstance(self.max_results, bool) or not isinstance(self.max_results, int):
            raise TypeError("max_results must be an integer")
        if not 1 <= self.max_results <= 50:
            raise ValueError("max_results must be between 1 and 50")
        plan = self.research_plan
        if plan is not None:
            if not isinstance(plan, ReviewProfile) or topic != plan.topic:
                raise ValueError("research_plan must match the run topic")
            if not isinstance(self.query_texts, (list, tuple)):
                raise TypeError("queries must be a list of strings")
            if self.query_texts and tuple(self.query_texts) != plan.queries:
                raise ValueError("queries must match the approved research plan")
            query_texts = plan.queries if self.discovery_enabled else ()
        else:
            query_texts = self._normalize_queries(self.query_texts)

        try:
            corpus_path = self.corpus_path
            if corpus_path is None and budget is not None:
                corpus_path = EMPTY_SEED
            if corpus_path is not None:
                corpus_path = Path(corpus_path).expanduser().resolve()
            if plan is not None:
                corpus_path = resolve_plan_corpus(plan, corpus_path, self.discovery_enabled)
        except (OSError, RuntimeError, AttributeError) as exc:
            raise ValueError("invalid corpus_path or corpus data") from exc
        if corpus_path is None or not corpus_path.is_file():
            raise ValueError("corpus_path must be an existing file")

        object.__setattr__(self, "topic", topic)
        object.__setattr__(self, "corpus_path", corpus_path)
        object.__setattr__(self, "providers", providers)
        object.__setattr__(self, "query_texts", query_texts)
        object.__setattr__(self, "research_budget", budget)
        object.__setattr__(self, "verification_mode", mode)

    def check_verification(self) -> VerificationSettings | None:
        if not self.full_text_enabled:
            return None
        settings = VerificationSettings.from_env(dict(os.environ), self.verification_mode)
        if settings.public_pin() != self.verification_pin:
            raise ValueError("start requires the original verification configuration")
        return settings

    @staticmethod
    def _normalize_providers(providers: Iterable[str]) -> tuple[str, ...]:
        if isinstance(providers, str):
            raise TypeError("providers must be an iterable of provider names")
        normalized: list[str] = []
        for provider in providers:
            if not isinstance(provider, str):
                raise TypeError("providers must contain strings")
            value = provider.strip().lower()
            if value not in normalized:
                normalized.append(value)
        return tuple(normalized)

    @staticmethod
    def _normalize_queries(query_texts: Iterable[str]) -> tuple[str, ...]:
        if isinstance(query_texts, str):
            raise TypeError("query_texts must be an iterable of strings")
        normalized: list[str] = []
        for query in query_texts:
            if not isinstance(query, str):
                raise TypeError("query_texts must contain strings")
            value = " ".join(query.split())
            if not value:
                continue
            if len(value) > 300:
                raise ValueError("each query must be at most 300 characters")
            if value not in normalized:
                normalized.append(value)
        if len(normalized) > 8:
            raise ValueError("at most 8 custom queries are allowed")
        return tuple(normalized)


@dataclass(frozen=True)
class RetryDiscoveryRequest:
    run_id: str
    providers: tuple[str, ...]
    max_results: int
    query_texts: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        providers = StartRunRequest._normalize_providers(self.providers)
        if not providers:
            raise ValueError("providers must be nonempty")
        invalid = [provider for provider in providers if not _PROVIDER_ID.fullmatch(provider)]
        if invalid:
            raise ValueError(f"invalid provider id: {invalid[0]}")
        if isinstance(self.max_results, bool) or not isinstance(self.max_results, int):
            raise TypeError("max_results must be an integer")
        if not 1 <= self.max_results <= 50:
            raise ValueError("max_results must be between 1 and 50")
        object.__setattr__(self, "providers", providers)
        object.__setattr__(
            self,
            "query_texts",
            StartRunRequest._normalize_queries(self.query_texts),
        )


class DuplicateResumeJobError(RuntimeError):
    def __init__(self, run_id: str, existing_job_id: str) -> None:
        self.run_id = run_id
        self.existing_job_id = existing_job_id
        super().__init__(
            f"resume job {existing_job_id} is already active for run {run_id}"
        )


class JobNotFoundError(KeyError):
    pass


@dataclass
class _JobRecord:
    job_id: str
    kind: str
    status: str
    equivalent_command: str
    run_id: str | None = None
    result: dict[str, Any] | None = None
    error: dict[str, str] | None = None
    request: dict[str, Any] | None = None
    recovery_count: int = 0
    reservation: ActivityReservation | None = None
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict[str, object]:
        result_run_id = (self.result or {}).get("run_id")
        reserved_run_id = (self.result or {}).get("reserved_run_id")
        payload: dict[str, object] = {
            "job_id": self.job_id,
            "kind": self.kind,
            "status": self.status,
            "run_id": self.run_id or result_run_id or reserved_run_id,
            "equivalent_command": self.equivalent_command,
            "result": None if self.result is None else dict(self.result),
            "error": None if self.error is None else dict(self.error),
        }
        if self.recovery_count:
            payload["recovery_count"] = self.recovery_count
        return payload

    def to_stored_job(self) -> WorkflowJob:
        return WorkflowJob(
            job_id=self.job_id,
            kind=self.kind,
            status=self.status,
            equivalent_command=self.equivalent_command,
            run_id=self.run_id,
            result=None if self.result is None else dict(self.result),
            error=None if self.error is None else dict(self.error),
            request=None if self.request is None else dict(self.request),
            recovery_count=self.recovery_count,
            created_at=self.created_at,
            updated_at=self.updated_at,
        )

    @classmethod
    def from_stored_job(cls, job: WorkflowJob) -> _JobRecord:
        return cls(
            job_id=job.job_id,
            kind=job.kind,
            status=job.status,
            equivalent_command=job.equivalent_command,
            run_id=job.run_id,
            result=None if job.result is None else dict(job.result),
            error=None if job.error is None else dict(job.error),
            request=None if job.request is None else dict(job.request),
            recovery_count=job.recovery_count,
            created_at=job.created_at,
            updated_at=job.updated_at,
        )


class WorkflowJobManager:
    def __init__(
        self,
        store: SQLiteWorkflowStore,
        artifact_root: Path,
        *,
        engine_builder: EngineBuilder = build_engine,
        resume_settings_loader: ResumeSettingsLoader = load_resume_settings,
        resume_query_loader: ResumeQueryLoader = load_resume_query_texts,
        resume_full_text_loader: ResumeFullTextLoader = load_resume_full_text,
        resume_profile_loader: ResumeProfileLoader = load_resume_profile,
        resume_budget_loader: ResumeBudgetLoader = load_resume_budget,
        executor: Executor | None = None,
        max_workers: int = 2,
        max_retained_jobs: int = 200,
        provider_options: tuple[dict[str, object], ...] | None = None,
    ) -> None:
        if isinstance(max_retained_jobs, bool) or max_retained_jobs < 1:
            raise ValueError("max_retained_jobs must be a positive integer")
        self.store = store
        self.store.path = self.store.path.expanduser().resolve()
        self.store.initialize()
        self.artifact_root = Path(artifact_root).expanduser().resolve()
        self._engine_builder = engine_builder
        self._resume_settings_loader = resume_settings_loader
        self._resume_query_loader = resume_query_loader
        self._resume_full_text_loader = resume_full_text_loader
        self._resume_profile_loader = resume_profile_loader
        self._resume_budget_loader = resume_budget_loader
        options = (
            build_provider_registry().options()
            if provider_options is None
            else provider_options
        )
        self.provider_options = tuple(dict(option) for option in options)
        self.provider_names = tuple(option["id"] for option in self.provider_options)
        if not self.provider_names:
            raise ValueError("at least one literature provider must be registered")
        self._instance_guard = WorkbenchInstanceGuard(self.store.path)
        self._activity = ActivityCoordinator.for_artifact_root(self.artifact_root)
        self._executor = (
            executor
            if executor is not None
            else ThreadPoolExecutor(
                max_workers=max_workers,
                thread_name_prefix="workflow-job",
            )
        )
        self._lock = threading.Lock()
        self.store.interrupt_active_jobs()
        self.store.interrupt_active_discovery_attempts()
        stored_jobs = self.store.list_jobs()
        self.store.prune_workbench_events()
        self._recover_interrupted_discovery_retries(stored_jobs)
        self._pause_interrupted_runs(stored_jobs)
        self._jobs: dict[str, _JobRecord] = {
            job.job_id: _JobRecord.from_stored_job(job) for job in stored_jobs
        }
        self._active_resume_jobs: dict[str, str] = {}
        self._futures: set[Future[Any]] = set()
        self._max_retained_jobs = max_retained_jobs
        with self._lock:
            self._prune_terminal_jobs_locked()
        self._recover_durable_jobs()

    def _recover_interrupted_discovery_retries(
        self,
        jobs: Iterable[WorkflowJob],
    ) -> None:
        for job in jobs:
            if (
                job.kind != "discovery_retry"
                or job.status != "interrupted"
                or job.run_id is None
            ):
                continue
            run = self.store.get_run(job.run_id)
            if (
                run.status != RunStatus.ACTIVE
                or run.current_stage != WorkflowStage.DISCOVERING
            ):
                continue
            return_status = RunStatus.WAITING
            return_stage = WorkflowStage.AWAITING_CORPUS_APPROVAL
            for event in reversed(self.store.list_events(run.run_id)):
                if event.event_type != "discovery_retry_started":
                    continue
                if (
                    event.payload.get("return_status") == RunStatus.RETRY_WAIT.value
                    and event.payload.get("return_stage")
                    == WorkflowStage.DISCOVERING.value
                ):
                    return_status = RunStatus.RETRY_WAIT
                    return_stage = WorkflowStage.DISCOVERING
                break
            recovered = replace(
                run,
                status=return_status,
                current_stage=return_stage,
                updated_at=utc_now_iso(),
            )
            if not self.store.compare_and_update_run(
                recovered,
                expected_status=RunStatus.ACTIVE,
                expected_stage=WorkflowStage.DISCOVERING,
            ):
                continue
            self.store.append_event(
                run.run_id,
                "discovery_retry_interrupted",
                {
                    "job_id": job.job_id,
                    "return_status": return_status.value,
                    "return_stage": return_stage.value,
                },
                return_stage,
            )

    def _pause_interrupted_runs(self, jobs: Iterable[WorkflowJob]) -> None:
        interrupted_run_ids: set[str] = set()
        for job in jobs:
            if job.status != "interrupted":
                continue
            if job.run_id is not None:
                interrupted_run_ids.add(job.run_id)
                continue
            reserved_run_id = (job.result or {}).get("reserved_run_id")
            if isinstance(reserved_run_id, str):
                interrupted_run_ids.add(reserved_run_id)
        for run_id in interrupted_run_ids:
            try:
                run = self.store.get_run(run_id)
            except RunNotFoundError:
                continue
            if run.status != RunStatus.ACTIVE:
                continue
            paused = replace(
                run,
                status=RunStatus.PAUSED,
                updated_at=utc_now_iso(),
            )
            if not self.store.compare_and_update_run(
                paused,
                expected_status=RunStatus.ACTIVE,
                expected_stage=run.current_stage,
            ):
                continue
            self.store.append_event(
                run.run_id,
                "run_interrupted",
                {
                    "reason": "backend_restarted",
                    "resume_stage": run.current_stage.value,
                },
                run.current_stage,
            )

    def submit_start(self, request: StartRunRequest) -> dict[str, object]:
        if not isinstance(request, StartRunRequest):
            raise TypeError("request must be a StartRunRequest")
        if request.corpus_path is None or not request.corpus_path.is_file():
            raise ValueError("corpus_path must be an existing file")
        unknown = set(request.providers) - set(self.provider_names)
        if unknown:
            raise ValueError(f"unknown provider: {sorted(unknown)[0]}")
        request.check_verification()
        reservation = self._activity.reserve_start()
        try:
            command = self._start_command(request)
            prepared_run = ResearchRun.create(request.topic)
            stored_request = {
                "topic": request.topic,
                "corpus_path": str(request.corpus_path),
                "discovery_enabled": request.discovery_enabled,
                "full_text_enabled": request.full_text_enabled,
                "providers": list(request.providers),
                "max_results": request.max_results,
                "query_texts": list(request.query_texts),
                "prepared_run_id": prepared_run.run_id,
            }
            if request.research_plan is not None:
                stored_request["research_plan"] = request.research_plan.to_dict()
                stored_request["plan_approved"] = True
            if request.research_budget is not None:
                stored_request["research_budget"] = request.research_budget.to_dict()
            if request.ocr_language is not None:
                stored_request["ocr_language"] = request.ocr_language
            if request.verification_mode is not None:
                stored_request["verification_mode"] = request.verification_mode
            if request.verification_pin is not None:
                stored_request["verification_pin"] = request.verification_pin
            job = self._new_job(
                "start",
                command,
                result={"reserved_run_id": prepared_run.run_id},
                request=stored_request,
                reservation=reservation,
            )
            self._schedule(job, lambda: self._start(request, prepared_run))
        except BaseException:
            reservation.release()
            raise
        return self._accepted_payload(job)

    def submit_discovery_retry(
        self,
        request: RetryDiscoveryRequest,
    ) -> dict[str, object]:
        if not isinstance(request, RetryDiscoveryRequest):
            raise TypeError("request must be a RetryDiscoveryRequest")
        unknown = set(request.providers) - set(self.provider_names)
        if unknown:
            raise ValueError(f"unknown provider: {sorted(unknown)[0]}")
        reservation = self._activity.reserve_resume(request.run_id)
        try:
            require_idle(self.store, request.run_id)
            require_initial_discovery(self.store, self.store.get_run(request.run_id))
            command = self._retry_discovery_command(request)
            job = self._new_job(
                "discovery_retry",
                command,
                run_id=request.run_id,
                request={
                    "run_id": request.run_id,
                    "providers": list(request.providers),
                    "max_results": request.max_results,
                    "query_texts": list(request.query_texts),
                },
                reservation=reservation,
            )
            self._schedule(
                job,
                lambda: retry_discovery(
                    self.store,
                    self.artifact_root,
                    request.run_id,
                    providers=request.providers,
                    max_results=request.max_results,
                    query_texts=request.query_texts,
                ),
            )
        except BaseException:
            reservation.release()
            raise
        return self._accepted_payload(job)

    def submit_resume(self, run_id: str) -> dict[str, object]:
        with self._lock:
            existing_job_id = self._active_resume_jobs.get(run_id)
        if existing_job_id is not None:
            raise DuplicateResumeJobError(run_id, existing_job_id)

        reservation = self._activity.reserve_resume(run_id)
        try:
            run = self.store.get_run(run_id)
            require_idle(self.store, run_id)
            require_research_ready(self.store, run)
            if run.current_stage == WorkflowStage.AWAITING_CORPUS_APPROVAL:
                require_discovery_ready(self.store, self.artifact_root, run_id)
            mode = self._resume_mode(LocalArtifactStore(self.artifact_root), run_id)
            command = self._equivalent_command("resume", run_id)
            job = self._new_job(
                "resume",
                command,
                run_id=run_id,
                request={"run_id": run_id},
                reservation=reservation,
            )
            self._schedule(job, lambda: self._resume(run_id, mode))
        except BaseException:
            reservation.release()
            raise
        return self._accepted_payload(job)

    def get_job(self, job_id: str) -> dict[str, object]:
        with self._lock:
            try:
                return self._jobs[job_id].to_dict()
            except KeyError as exc:
                raise JobNotFoundError(job_id) from exc

    def list_jobs(self, *, active_only: bool = False) -> list[dict[str, object]]:
        with self._lock:
            jobs = list(self._jobs.values())
            if active_only:
                jobs = [job for job in jobs if job.status in ACTIVE_JOB_STATUSES]
            return [job.to_dict() for job in jobs]

    def shutdown(self, wait: bool = True) -> None:
        try:
            self._executor.shutdown(wait=wait)
        finally:
            self._instance_guard.release()

    def _start(self, request: StartRunRequest, prepared: ResearchRun) -> ResearchRun:
        settings = request.check_verification()
        kwargs: dict[str, object] = {}
        if request.ocr_language is not None:
            kwargs["ocr_language"] = request.ocr_language
        if request.verification_mode is not None:
            kwargs["verification_mode"] = request.verification_mode
        if request.research_plan is not None:
            kwargs["review_profile"] = request.research_plan
        if request.research_budget is not None:
            kwargs["research_budget"] = request.research_budget
        engine = self._engine_builder(
            self.store,
            self.artifact_root,
            discovery_enabled=request.discovery_enabled,
            full_text_enabled=request.full_text_enabled,
            providers=request.providers,
            max_results=request.max_results,
            query_texts=request.query_texts,
            **kwargs,
        )
        # The production builder resolves its own environment and packaged prompts.
        config = getattr(engine, "runtime_config", None)
        if (settings is not None and isinstance(config, Mapping)
                and config.get("verification") != settings.public_dict()):
            raise ValueError("start requires the original verification configuration")
        return _start_prepared_run(engine, request, prepared)

    def _resume_mode(self, artifacts: LocalArtifactStore, run_id: str) -> str | None:
        if not self._resume_full_text_loader(artifacts, run_id):
            return None
        saved = load_resume_verification_mode(artifacts, run_id) or "deterministic"
        return resolve_verification_mode(True, saved)

    def _resume(self, run_id: str, mode: str | None) -> ResearchRun:
        require_research_ready(self.store, self.store.get_run(run_id))
        artifact_store = LocalArtifactStore(self.artifact_root)
        enabled, providers, max_results = self._resume_settings_loader(
            artifact_store,
            run_id,
        )
        query_texts = self._resume_query_loader(artifact_store, run_id)
        profile = self._resume_profile_loader(artifact_store, run_id)
        budget = enabled_budget(self._resume_budget_loader(artifact_store, run_id), enabled)
        kwargs: dict[str, object] = {
            "discovery_enabled": enabled,
            "providers": providers,
            "max_results": max_results,
        }
        if mode is not None:
            kwargs["full_text_enabled"] = True
            kwargs["verification_mode"] = mode
            language = runtime.load_resume_ocr_language(artifact_store, run_id)
            if language is not None:
                kwargs["ocr_language"] = language
        if profile is not None:
            kwargs["review_profile"] = profile
        if budget is not None:
            kwargs["research_budget"] = budget
        if query_texts:
            kwargs["query_texts"] = query_texts
        engine = self._engine_builder(self.store, self.artifact_root, **kwargs)
        return engine.resume(run_id)

    def _new_job(
        self,
        kind: str,
        equivalent_command: str,
        *,
        run_id: str | None = None,
        result: dict[str, Any] | None = None,
        request: dict[str, Any] | None = None,
        reservation: ActivityReservation | None = None,
    ) -> _JobRecord:
        with self._lock:
            if run_id is not None:
                existing_job_id = self._active_resume_jobs.get(run_id)
                if existing_job_id is not None:
                    raise DuplicateResumeJobError(run_id, existing_job_id)
            job = _JobRecord(
                job_id=f"job_{uuid4().hex}",
                kind=kind,
                status="queued",
                equivalent_command=equivalent_command,
                run_id=run_id,
                result=None if result is None else dict(result),
                request=None if request is None else dict(request),
                reservation=reservation,
            )
            stored = job.to_stored_job()
            job.created_at = stored.created_at
            job.updated_at = stored.updated_at
            self.store.put_job(job.to_stored_job())
            self._jobs[job.job_id] = job
            if run_id is not None:
                self._active_resume_jobs[run_id] = job.job_id
            return job

    def _schedule(
        self,
        job: _JobRecord,
        operation: Callable[[], ResearchRun],
        *,
        preserve_on_failure: bool = False,
    ) -> None:
        try:
            future = self._executor.submit(self._run_job, job.job_id, operation)
        except BaseException:
            with self._lock:
                if preserve_on_failure:
                    job.status = "interrupted"
                    job.error = {
                        "type": "recovery_schedule_failed",
                        "message": "Automatic recovery could not be scheduled.",
                    }
                    self._persist_job_locked(job)
                else:
                    self._jobs.pop(job.job_id, None)
                    self.store.delete_job(job.job_id)
                if job.run_id is not None:
                    self._active_resume_jobs.pop(job.run_id, None)
                if job.reservation is not None:
                    job.reservation.release()
            raise
        with self._lock:
            self._futures.add(future)
        future.add_done_callback(
            lambda completed: self._observe_future(job.job_id, completed)
        )

    def _run_job(
        self,
        job_id: str,
        operation: Callable[[], ResearchRun],
    ) -> None:
        with self._lock:
            job = self._jobs[job_id]
            job.status = "running"
            self._persist_job_locked(job)
        try:
            if job.reservation is None:
                run = operation()
            else:
                with job.reservation.activate():
                    run = operation()
            # Recovery can observe a persisted failure after losing the exception.
            if run.status == RunStatus.FAILED:
                raise RuntimeError("Workflow run failed before job completion.")
            result = run.to_dict()
        except BaseException as exc:
            with self._lock:
                job.status = "failed"
                job.error = self._public_error(exc)
                self._persist_job_locked(job)
            _LOGGER.exception("Workflow job %s failed", job_id)
            if not isinstance(exc, Exception):
                raise
        else:
            with self._lock:
                job.status = "succeeded"
                job.result = result
                self._persist_job_locked(job)
        finally:
            with self._lock:
                self._release_job(job)

    def _observe_future(
        self,
        job_id: str,
        future: Future[Any],
    ) -> None:
        try:
            failure = future.exception()
        except CancelledError as exc:
            failure = exc
        finally:
            with self._lock:
                self._futures.discard(future)

        if failure is None:
            return
        _LOGGER.error(
            "Workflow job %s worker terminated",
            job_id,
            exc_info=(type(failure), failure, failure.__traceback__),
        )
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None and job.status in ACTIVE_JOB_STATUSES:
                if job.status == "queued":
                    job.status = "failed"
                    job.error = self._public_error(failure)
                    self._persist_job_locked(job)
                    self._release_job(job)

    def _release_job(self, job: _JobRecord) -> None:
        if job.run_id is not None:
            self._active_resume_jobs.pop(job.run_id, None)
        if job.reservation is not None:
            job.reservation.release()
        self._prune_terminal_jobs_locked()

    def _prune_terminal_jobs_locked(self) -> None:
        terminal_ids = [
            job_id
            for job_id, stored in self._jobs.items()
            if stored.status in {"succeeded", "failed", "interrupted"}
        ]
        overflow = len(terminal_ids) - self._max_retained_jobs
        for job_id in terminal_ids[:max(0, overflow)]:
            self._jobs.pop(job_id, None)
            self.store.delete_job(job_id)

    def _persist_job_locked(self, job: _JobRecord) -> None:
        stored = job.to_stored_job().evolve()
        job.created_at = stored.created_at
        job.updated_at = stored.updated_at
        self.store.put_job(stored)

    def _recover_durable_jobs(self) -> None:
        recoverable = [
            job
            for job in self._jobs.values()
            if job.status == "interrupted"
            and job.request is not None
            and job.recovery_count < _MAX_AUTOMATIC_RECOVERIES
        ]
        for job in recoverable:
            try:
                operation, reservation = self._recovery_operation(job)
            except (
                KeyError,
                TypeError,
                ValueError,
                RunNotFoundError,
                RunBusy,
                RunDeletionBusy,
            ) as exc:
                _LOGGER.warning(
                    "Workflow job %s could not be recovered: %s",
                    job.job_id,
                    exc,
                )
                continue
            with self._lock:
                job.status = "queued"
                job.error = None
                job.recovery_count += 1
                job.reservation = reservation
                if job.run_id is not None:
                    self._active_resume_jobs[job.run_id] = job.job_id
                self._persist_job_locked(job)
            try:
                self._schedule(job, operation, preserve_on_failure=True)
            except BaseException as exc:
                _LOGGER.error(
                    "Workflow job %s recovery could not be scheduled",
                    job.job_id,
                    exc_info=(type(exc), exc, exc.__traceback__),
                )

    def _recovery_operation(
        self,
        job: _JobRecord,
    ) -> tuple[Callable[[], ResearchRun], ActivityReservation]:
        request = dict(job.request or {})
        if job.kind == "start":
            # A pre-mode job must not opt into a hybrid verifier after a restart.
            full_text = request.get("full_text_enabled", False)
            if "verification_mode" in request and not isinstance(request["verification_mode"], str):
                raise ValueError("stored verification_mode must be a string")
            if "ocr_language" in request and not isinstance(request["ocr_language"], str):
                raise ValueError("stored ocr_language must be a string")
            start_request = StartRunRequest(
                topic=request["topic"],
                corpus_path=Path(request["corpus_path"]),
                discovery_enabled=request["discovery_enabled"],
                full_text_enabled=full_text,
                ocr_language=request.get("ocr_language"),
                verification_mode=request.get(
                    "verification_mode", "deterministic" if full_text else None
                ),
                providers=request["providers"],
                max_results=request["max_results"],
                query_texts=request.get("query_texts", ()),
                research_plan=approved_plan(request),
                research_budget=request_budget(request),
            )
            prepared_run_id = str(request["prepared_run_id"])
            try:
                existing = self.store.get_run(prepared_run_id)
            except RunNotFoundError:
                # Legacy deterministic starts did not have a pin. Never recreate
                # a hybrid start using unconfirmed settings after a restart.
                hybrid = start_request.verification_mode in ("hybrid", "hybrid_adjudication")
                if (hybrid or "verification_pin" in request) and (
                    request.get("verification_pin") != start_request.verification_pin
                ):
                    raise ValueError("cannot recover start without matching verification settings")
                reservation = self._activity.reserve_start()
                prepared = ResearchRun.create(start_request.topic)
                prepared = replace(prepared, run_id=prepared_run_id)

                def operation() -> ResearchRun:
                    return self._start(start_request, prepared)
            else:
                reservation = self._activity.reserve_resume(prepared_run_id)
                job.run_id = prepared_run_id
                operation = (
                    (lambda: self.store.get_run(prepared_run_id))
                    if existing.status in {
                        RunStatus.WAITING,
                        RunStatus.RETRY_WAIT,
                        RunStatus.COMPLETED,
                        RunStatus.CANCELLED,
                        RunStatus.FAILED,
                    }
                    else (lambda: self._recover_resume(prepared_run_id))
                )
            return operation, reservation

        run_id = str(request["run_id"])
        if job.run_id != run_id:
            raise ValueError("persisted Job run_id does not match its request")
        reservation = self._activity.reserve_resume(run_id)
        try:
            return self._recover_run_operation(job, run_id, request), reservation
        except BaseException:
            reservation.release()
            raise

    def _recover_run_operation(
        self, job: _JobRecord, run_id: str, request: dict[str, Any]
    ) -> Callable[[], ResearchRun]:
        if job.kind == "resume":
            run = self.store.get_run(run_id)
            # These statuses can be either the reason for Resume or its outcome.
            reached_outcome = run.status in {
                RunStatus.WAITING,
                RunStatus.RETRY_WAIT,
                RunStatus.FAILED,
            } and any(
                event.created_at >= job.created_at
                and event.event_type in _RESUME_PROGRESS_EVENTS
                for event in self.store.list_events(run_id)
            )
            try:
                require_research_ready(self.store, run)
            except ResearchApprovalRequired:
                # A crash at the approval gate must never replay past the decision.
                reached_outcome = True
            return (
                (lambda: self.store.get_run(run_id))
                if reached_outcome or run.status in {
                    RunStatus.COMPLETED,
                    RunStatus.CANCELLED,
                }
                else (lambda: self._recover_resume(run_id))
            )
        if job.kind == "discovery_retry":
            retry_request = RetryDiscoveryRequest(
                run_id=run_id,
                providers=request["providers"],
                max_results=request["max_results"],
                query_texts=request.get("query_texts", ()),
            )
            require_initial_discovery(self.store, self.store.get_run(run_id))
            return lambda: retry_discovery(
                self.store,
                self.artifact_root,
                run_id,
                providers=retry_request.providers,
                max_results=retry_request.max_results,
                query_texts=retry_request.query_texts,
            )
        raise ValueError(f"unsupported recoverable Job kind: {job.kind}")

    def _recover_resume(self, run_id: str) -> ResearchRun:
        mode = self._resume_mode(LocalArtifactStore(self.artifact_root), run_id)
        return self._resume(run_id, mode)

    @staticmethod
    def _public_error(exc: BaseException) -> dict[str, str]:
        if isinstance(exc, (ValueError, TypeError, FileNotFoundError)):
            return {
                "type": "invalid_workflow_input",
                "message": "Workflow input is invalid.",
            }
        if isinstance(exc, DuplicateResumeJobError):
            return {
                "type": "resume_conflict",
                "message": "A resume job is already active for this run.",
            }
        if isinstance(exc, PendingCandidatesError):
            return {
                "type": "approval_required",
                "message": "Candidate approval is required before resuming.",
            }
        return {
            "type": "workflow_failed",
            "message": "Workflow execution failed.",
        }

    @staticmethod
    def _accepted_payload(job: _JobRecord) -> dict[str, object]:
        result = job.result or {}
        return {
            "job_id": job.job_id,
            "kind": job.kind,
            "status": "queued",
            "run_id": job.run_id or result.get("run_id") or result.get("reserved_run_id"),
            "equivalent_command": job.equivalent_command,
        }

    def _start_command(self, request: StartRunRequest) -> str:
        arguments = [
            "start",
            f"--topic={request.topic}",
            f"--corpus={request.corpus_path}",
        ]
        if request.discovery_enabled:
            arguments.append("--discover")
        if request.research_budget is not None:
            arguments.extend(
                f"--research-{key.replace('_', '-')}={value}"
                for key, value in request.research_budget.to_dict().items()
                if value is not None
            )
        if request.full_text_enabled:
            arguments.append("--full-text")
        if request.ocr_language is not None:
            arguments.extend(("--ocr", f"--ocr-language={request.ocr_language}"))
        if request.verification_mode is not None:
            arguments.append(f"--verification-mode={request.verification_mode}")
        arguments.extend(f"--providers={provider}" for provider in request.providers)
        arguments.append(f"--max-results={request.max_results}")
        if request.research_plan is None:
            arguments.extend(f"--query={query}" for query in request.query_texts)
        else:
            plan_json = json.dumps(request.research_plan.to_dict(), separators=(",", ":"))
            arguments.extend((f"--plan-json={plan_json}", "--approve-plan"))
        return self._equivalent_command(*arguments)

    def _retry_discovery_command(self, request: RetryDiscoveryRequest) -> str:
        arguments = ["retry-discovery", request.run_id]
        arguments.extend(f"--providers={provider}" for provider in request.providers)
        arguments.append(f"--max-results={request.max_results}")
        arguments.extend(f"--query={query}" for query in request.query_texts)
        return self._equivalent_command(*arguments)

    def _equivalent_command(self, *arguments: str) -> str:
        return shlex.join(
            [
                *_COMMAND_PREFIX,
                f"--db={self.store.path}",
                f"--artifacts={self.artifact_root}",
                *arguments,
            ]
        )


def _start_prepared_run(
    engine: WorkflowEngine,
    request: StartRunRequest,
    prepared_run: ResearchRun,
) -> ResearchRun:
    assert request.corpus_path is not None
    try:
        signature = inspect.signature(engine.start)
    except (TypeError, ValueError):
        signature = None
    accepts_run = signature is not None and (
        "run" in signature.parameters
        or any(
            parameter.kind == inspect.Parameter.VAR_KEYWORD
            for parameter in signature.parameters.values()
        )
    )
    if accepts_run:
        return engine.start(
            request.topic,
            request.corpus_path,
            run=prepared_run,
        )
    return engine.start(request.topic, request.corpus_path)


__all__ = [
    "DuplicateResumeJobError",
    "JobNotFoundError",
    "RetryDiscoveryRequest",
    "StartRunRequest",
    "WorkflowJobManager",
]
