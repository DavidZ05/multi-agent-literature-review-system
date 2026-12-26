from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
import hashlib
from pathlib import Path
from types import MappingProxyType
from typing import Any, Protocol

from src.literature_review.activity import ActivityCoordinator
from src.literature_review.models import (
    ResearchRun,
    RunStatus,
    StageCheckpoint,
    WorkflowEvent,
    WorkflowStage,
    utc_now_iso,
)
from src.literature_review.storage import LocalArtifactStore
from src.literature_review.profiles import ReviewProfile
from src.literature_review.workflow.checkpoints import fingerprint_inputs
from src.literature_review.workflow.state import require_transition


class WorkflowStore(Protocol):
    def initialize(self) -> None: ...

    def create_run(self, run: ResearchRun) -> None: ...

    def get_run(self, run_id: str) -> ResearchRun: ...

    def list_events(self, run_id: str) -> list[WorkflowEvent]: ...

    def update_run(self, run: ResearchRun) -> None: ...

    def compare_and_update_run(
        self,
        run: ResearchRun,
        *,
        expected_status: RunStatus,
        expected_stage: WorkflowStage,
    ) -> bool: ...

    def commit_evidence_transition(
        self,
        previous: ResearchRun,
        advanced: ResearchRun,
        payload: dict[str, object],
        waiting_reason: str | None,
    ) -> ResearchRun: ...

    def append_event(
        self,
        run_id: str,
        event_type: str,
        payload: dict[str, object],
        stage: WorkflowStage | None = None,
    ) -> WorkflowEvent: ...

    def put_checkpoint(self, checkpoint: StageCheckpoint) -> None: ...

    def get_checkpoint(
        self,
        run_id: str,
        stage: WorkflowStage,
    ) -> StageCheckpoint | None: ...


def verify_approved_plan(
    store: WorkflowStore,
    artifacts: LocalArtifactStore,
    run: ResearchRun,
    profile: ReviewProfile | None,
) -> None:
    # Pin approval to the SQLite event: deleting a plan on disk must not
    # silently downgrade a run to the legacy profile.
    created = next((event.payload for event in store.list_events(run.run_id)
                    if event.event_type == "run_created"), {})
    expected = created.get("plan_sha256")
    if expected is None and profile is None:
        return
    if profile is None or profile.fingerprint != expected or profile.topic != run.topic:
        raise ValueError("resume requires the originally approved research plan")
    if artifacts.hash_file(run.run_id, "inputs/research_request.json") != created.get("request_sha256"):
        raise ValueError("approved research request has changed")
    if run.current_stage not in {WorkflowStage.CREATED, WorkflowStage.PLANNING}:
        saved = artifacts.read_json(run.run_id, "inputs/research_plan.json")
        if ReviewProfile.from_dict(saved) != profile:
            raise ValueError("approved research plan artifact has changed")


@dataclass(frozen=True)
class StageContext:
    run: ResearchRun
    artifact_store: LocalArtifactStore
    workflow_store: WorkflowStore
    corpus_path: Path
    runtime_config: Mapping[str, Any]
    _cancellation_check: Callable[[], bool]

    def is_cancelled(self) -> bool:
        return self._cancellation_check()

    @property
    def review_profile(self) -> ReviewProfile | None:
        if "research_plan" not in self.runtime_config:
            return None
        return ReviewProfile.from_dict(self.runtime_config["research_plan"])


@dataclass(frozen=True)
class StageResult:
    next_stage: WorkflowStage
    output_artifacts: Mapping[str, Any]
    waiting_reason: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.next_stage, WorkflowStage):
            raise TypeError("next_stage must be a WorkflowStage")
        object.__setattr__(
            self,
            "output_artifacts",
            MappingProxyType(dict(self.output_artifacts)),
        )


class StageHandler(Protocol):
    def __call__(self, context: StageContext) -> StageResult: ...


class StageExecutionError(RuntimeError):
    pass


class RetryableStageError(RuntimeError):
    pass


class StageWaitingError(RuntimeError):
    pass


class PersistentWorkflowEngine:
    _TERMINAL_STATUSES = frozenset({RunStatus.COMPLETED, RunStatus.CANCELLED})

    def __init__(
        self,
        workflow_store: WorkflowStore,
        artifact_store: LocalArtifactStore,
        handlers: Mapping[WorkflowStage, StageHandler],
        *,
        runtime_config: Mapping[str, Any] | None = None,
    ) -> None:
        self.workflow_store = workflow_store
        self.artifact_store = artifact_store
        self.handlers = MappingProxyType(dict(handlers))
        self.runtime_config = MappingProxyType(dict(runtime_config or {}))
        self.review_profile = (
            ReviewProfile.from_dict(self.runtime_config["research_plan"])
            if "research_plan" in self.runtime_config else None
        )
        self.activity = ActivityCoordinator.for_artifact_root(
            self.artifact_store.root
        )
        self.workflow_store.initialize()

    def start(
        self,
        topic: str,
        corpus_path: Path,
        *,
        run: ResearchRun | None = None,
    ) -> ResearchRun:
        resolved_corpus = Path(corpus_path).resolve()
        if not resolved_corpus.is_file():
            raise FileNotFoundError(resolved_corpus)
        run = ResearchRun.create(topic) if run is None else run
        if run.topic != topic.strip():
            raise ValueError("prepared run topic does not match start topic")
        if run.status != RunStatus.ACTIVE or run.current_stage != WorkflowStage.CREATED:
            raise ValueError("prepared run must be active at the created stage")
        with self.activity.start_execution():
            with self.activity.resume_execution(run.run_id):
                return self._start(run, resolved_corpus)

    def _start(self, run: ResearchRun, resolved_corpus: Path) -> ResearchRun:
        if self.review_profile is not None and self.review_profile.topic != run.topic:
            raise ValueError("topic must match the approved research plan")

        def prepare_request() -> dict[str, object]:
            request = {
                "topic": run.topic,
                "corpus_path": str(resolved_corpus),
                "runtime_config": dict(self.runtime_config),
            }
            record = self.artifact_store.write_json(
                run.run_id, "inputs/research_request.json", request
            )
            return {
                "topic": run.topic,
                "request_artifact": record.relative_path,
                "request_sha256": record.sha256,
                **({"ocr_language": self.runtime_config["ocr_language"]}
                   if "ocr_language" in self.runtime_config else {}),
                **({"verification": self.runtime_config["verification"]}
                   if "verification" in self.runtime_config else {}),
                **({"research_budget": self.runtime_config["research_budget"],
                    "seed_sha256": self._hash_path(resolved_corpus)}
                   if "research_budget" in self.runtime_config else {}),
                **({"plan_sha256": self.review_profile.fingerprint} if self.review_profile else {}),
            }

        create_with_event = getattr(self.workflow_store, "create_run_with_event", None)
        if (self.review_profile is not None or "research_budget" in self.runtime_config
                or "verification" in self.runtime_config) and callable(create_with_event):
            create_with_event(run, prepare_request)
        else:
            self.workflow_store.create_run(run)
            self.workflow_store.append_event(
                run.run_id, "run_created", prepare_request(), WorkflowStage.CREATED
            )
        return self._resume(run.run_id)

    def resume(self, run_id: str) -> ResearchRun:
        with self.activity.resume_execution(run_id):
            from src.literature_review.documents.service import recover_import
            recover_import(self.workflow_store, self.artifact_store, run_id)
            return self._resume(run_id)

    def _resume(self, run_id: str) -> ResearchRun:
        run = self.workflow_store.get_run(run_id)
        if run.status in self._TERMINAL_STATUSES:
            return run
        self._check_survey(run)
        verify_approved_plan(self.workflow_store, self.artifact_store, run, self.review_profile)
        created = next((event.payload for event in self.workflow_store.list_events(run_id)
                        if event.event_type == "run_created"), {})
        budget = created.get("research_budget")
        if created.get("ocr_language") != self.runtime_config.get("ocr_language"):
            raise ValueError("resume requires the original OCR settings")
        if "verification" in created or "verification" in self.runtime_config:
            from src.literature_review.verification.factory import pinned_settings
            pinned = pinned_settings(self.workflow_store, self.artifact_store, run_id, created)
            current = self.runtime_config.get("verification", {})
            if (pinned is not None and current != pinned) or (
                pinned is None and current.get("mode") != "deterministic"
            ):
                raise ValueError("resume requires the original verification configuration")
        if budget != self.runtime_config.get("research_budget"):
            raise ValueError("resume requires the original research budget")
        if budget:
            if self._hash_path(self._corpus_path(run_id)) != created.get("seed_sha256"):
                raise ValueError("seed corpus changed during research; restore it or start a new run")
            saved = self._request(run_id)["runtime_config"]
            if (self.artifact_store.hash_file(run_id, "inputs/research_request.json")
                    != created.get("request_sha256")
                    or any(self.runtime_config.get(k) != saved.get(k) for k in (
                        "discovery_providers", "discovery_enabled", "full_text_enabled",
                    ))):
                raise ValueError("approved research request has changed")
        if run.status in {
            RunStatus.PAUSED,
            RunStatus.WAITING,
            RunStatus.FAILED,
            RunStatus.RETRY_WAIT,
        }:
            previous = run
            run = replace(
                run,
                status=RunStatus.ACTIVE,
                updated_at=utc_now_iso(),
            )
            if not self.workflow_store.compare_and_update_run(
                run,
                expected_status=previous.status,
                expected_stage=previous.current_stage,
            ):
                return self.workflow_store.get_run(run_id)
            self.workflow_store.append_event(
                run_id,
                "run_resumed",
                {"stage": run.current_stage.value},
                run.current_stage,
            )
        if run.current_stage == WorkflowStage.CREATED:
            run = self._advance(run, WorkflowStage.PLANNING)

        while run.status == RunStatus.ACTIVE:
            run = self.workflow_store.get_run(run_id)
            if run.status != RunStatus.ACTIVE:
                return run
            if run.current_stage == WorkflowStage.COMPLETED:
                return self._complete(run)

            stage = run.current_stage
            input_fingerprint = self._input_fingerprint(run)
            checkpoint = self.workflow_store.get_checkpoint(run_id, stage)
            if self._checkpoint_is_reusable(checkpoint, input_fingerprint):
                assert checkpoint is not None
                assert checkpoint.next_stage is not None
                self.workflow_store.append_event(
                    run_id,
                    "stage_checkpoint_reused",
                    {"input_fingerprint": input_fingerprint},
                    stage,
                )
                run = self._advance(run, checkpoint.next_stage)
                continue

            handler = self.handlers.get(stage)
            if handler is None:
                error = StageExecutionError(f"no handler registered for {stage.value}")
                self._fail(run, error)
                raise error

            self.workflow_store.append_event(
                run_id,
                "stage_started",
                {"input_fingerprint": input_fingerprint},
                stage,
            )
            context = StageContext(
                run=run,
                artifact_store=self.artifact_store,
                workflow_store=self.workflow_store,
                corpus_path=self._corpus_path(run_id),
                runtime_config=self.runtime_config,
                _cancellation_check=lambda: self._is_cancelled(run_id),
            )
            try:
                from src.literature_review.observability import track_stage
                with track_stage(self.workflow_store, run_id, stage):
                    result = handler(context)
                require_transition(stage, result.next_stage)
                if self._is_cancelled(run_id):
                    return self.workflow_store.get_run(run_id)
                output_hashes = self._write_outputs(run_id, result.output_artifacts)
                if self._is_cancelled(run_id):
                    return self.workflow_store.get_run(run_id)
                checkpoint = StageCheckpoint(
                    run_id=run_id,
                    stage=stage,
                    input_fingerprint=input_fingerprint,
                    output_artifact_hashes=output_hashes,
                    status="completed",
                    created_at=utc_now_iso(),
                    next_stage=result.next_stage,
                )
                self.workflow_store.put_checkpoint(checkpoint)
                if self._is_cancelled(run_id):
                    return self.workflow_store.get_run(run_id)
            except KeyboardInterrupt:
                self.pause(run_id)
                raise
            except RetryableStageError as exc:
                retrying = replace(
                    run,
                    status=RunStatus.RETRY_WAIT,
                    updated_at=utc_now_iso(),
                )
                if not self.workflow_store.compare_and_update_run(
                    retrying,
                    expected_status=run.status,
                    expected_stage=run.current_stage,
                ):
                    return self.workflow_store.get_run(run_id)
                self.workflow_store.append_event(
                    run_id,
                    "stage_retry_wait",
                    {
                        "error_type": type(exc).__name__,
                        "message": str(exc),
                    },
                    stage,
                )
                return retrying
            except StageWaitingError as exc:
                waiting = replace(
                    run,
                    status=RunStatus.WAITING,
                    updated_at=utc_now_iso(),
                )
                if not self.workflow_store.compare_and_update_run(
                    waiting,
                    expected_status=run.status,
                    expected_stage=run.current_stage,
                ):
                    return self.workflow_store.get_run(run_id)
                self.workflow_store.append_event(
                    run_id,
                    "run_waiting",
                    {"reason": str(exc)},
                    stage,
                )
                return waiting
            except Exception as exc:
                self._fail(run, exc)
                raise StageExecutionError(f"{stage.value} stage failed: {exc}") from exc

            self.workflow_store.append_event(
                run_id,
                "stage_completed",
                {
                    "next_stage": result.next_stage.value,
                    "output_artifacts": list(output_hashes),
                },
                stage,
            )
            run = self._advance(run, result.next_stage, result.waiting_reason)

        return run

    def pause(self, run_id: str) -> ResearchRun:
        with self.activity.resume_execution(run_id):
            return self._pause(run_id)

    def _pause(self, run_id: str) -> ResearchRun:
        while True:
            run = self.workflow_store.get_run(run_id)
            if run.status in self._TERMINAL_STATUSES:
                return run
            paused = replace(
                run,
                status=RunStatus.PAUSED,
                updated_at=utc_now_iso(),
            )
            if self.workflow_store.compare_and_update_run(
                paused,
                expected_status=run.status,
                expected_stage=run.current_stage,
            ):
                self.workflow_store.append_event(
                    run_id,
                    "run_paused",
                    {"stage": paused.current_stage.value},
                    paused.current_stage,
                )
                return paused

    def cancel(self, run_id: str) -> ResearchRun:
        return self._cancel(run_id)

    def _cancel(self, run_id: str) -> ResearchRun:
        while True:
            run = self.workflow_store.get_run(run_id)
            if run.status in self._TERMINAL_STATUSES:
                return run
            cancelled = replace(
                run,
                status=RunStatus.CANCELLED,
                updated_at=utc_now_iso(),
            )
            if self.workflow_store.compare_and_update_run(
                cancelled,
                expected_status=run.status,
                expected_stage=run.current_stage,
            ):
                self.workflow_store.append_event(
                    run_id,
                    "run_cancelled",
                    {"stage": cancelled.current_stage.value},
                    cancelled.current_stage,
                )
                return cancelled

    def _advance(
        self,
        run: ResearchRun,
        next_stage: WorkflowStage,
        waiting_reason: str | None = None,
    ) -> ResearchRun:
        require_transition(run.current_stage, next_stage)
        # Checkpoints store the destination, including for pre-0.8.2 runs.
        # Commit the gate and its waiting status in one conditional update.
        if waiting_reason is None:
            if next_stage == WorkflowStage.AWAITING_CORPUS_APPROVAL:
                waiting_reason = "candidate corpus approval required"
                summary_path = "discovery/screening_summary.json"
                if self.artifact_store.exists(run.run_id, summary_path):
                    summary = self.artifact_store.read_json(run.run_id, summary_path)
                    if summary.get("reason") == "zero_candidate_discovery":
                        waiting_reason = "discovery produced no candidate papers"
            elif next_stage == WorkflowStage.AWAITING_EVIDENCE_REVIEW:
                waiting_reason = "claim-level evidence review required"
            elif next_stage == WorkflowStage.AWAITING_RESEARCH_APPROVAL:
                waiting_reason = "supplemental query approval required"
        evidence_revision_requested = False
        consumed = []
        if run.current_stage == WorkflowStage.AWAITING_EVIDENCE_REVIEW and next_stage in (
            WorkflowStage.DRAFTING, WorkflowStage.AWAITING_RESEARCH_APPROVAL,
            WorkflowStage.SUPPLEMENTAL_DISCOVERY,
        ):
            evidence_revision_requested = next_stage == WorkflowStage.DRAFTING
            path = "evidence/revision_feedback.json"
            if self.artifact_store.exists(run.run_id, path):
                feedback = self.artifact_store.read_json(run.run_id, path)
                consumed = feedback.get("revision_request_ids", [])
                evidence_revision_requested |= feedback.get("requires_revision", False)
        corpus_version = run.corpus_version
        if run.current_stage == WorkflowStage.AWAITING_CORPUS_APPROVAL and "research_budget" in self.runtime_config:
            from src.literature_review.workflow.research_loop import research_progress
            rounds = research_progress(self.workflow_store, run.run_id)["rounds"]
            corpus_version = 1 + sum(bool(item["added_papers"]) for item in rounds)
        advanced = replace(
            run,
            corpus_version=corpus_version,
            current_stage=next_stage,
            status=RunStatus.WAITING if waiting_reason is not None else run.status,
            # Writer's inner loop is counted separately in revision_log.json.
            revision_count=run.revision_count + int(evidence_revision_requested),
            updated_at=utc_now_iso(),
        )
        transition_payload: dict[str, object] = {
            "from_stage": run.current_stage.value,
            "to_stage": next_stage.value,
        }
        if evidence_revision_requested:
            transition_payload["revision_count"] = advanced.revision_count
        if consumed:
            transition_payload["consumed_evidence_decisions"] = consumed
        if run.current_stage == WorkflowStage.AWAITING_EVIDENCE_REVIEW:
            return self.workflow_store.commit_evidence_transition(
                run, advanced, transition_payload, waiting_reason
            )
        if not self.workflow_store.compare_and_update_run(
            advanced,
            expected_status=run.status,
            expected_stage=run.current_stage,
        ):
            return self.workflow_store.get_run(run.run_id)
        self.workflow_store.append_event(
            run.run_id,
            "stage_transition",
            transition_payload,
            next_stage,
        )
        if waiting_reason is not None:
            self.workflow_store.append_event(
                run.run_id, "run_waiting", {"reason": waiting_reason}, next_stage
            )
        elif next_stage == WorkflowStage.COMPLETED:
            return self._complete(advanced)
        return advanced

    def _complete(self, run: ResearchRun) -> ResearchRun:
        if run.status == RunStatus.COMPLETED:
            return run
        completed = replace(
            run,
            status=RunStatus.COMPLETED,
            current_stage=WorkflowStage.COMPLETED,
            updated_at=utc_now_iso(),
        )
        if not self.workflow_store.compare_and_update_run(
            completed,
            expected_status=run.status,
            expected_stage=run.current_stage,
        ):
            return self.workflow_store.get_run(run.run_id)
        self.workflow_store.append_event(
            run.run_id,
            "run_completed",
            {},
            WorkflowStage.COMPLETED,
        )
        return completed

    def _fail(self, run: ResearchRun, error: BaseException) -> ResearchRun:
        while True:
            latest = self.workflow_store.get_run(run.run_id)
            if latest.status == RunStatus.CANCELLED:
                return latest
            failed = replace(
                latest,
                status=RunStatus.FAILED,
                updated_at=utc_now_iso(),
            )
            if self.workflow_store.compare_and_update_run(
                failed,
                expected_status=latest.status,
                expected_stage=latest.current_stage,
            ):
                self.workflow_store.append_event(
                    run.run_id,
                    "stage_failed",
                    {
                        "error_type": type(error).__name__,
                        "message": str(error),
                    },
                    latest.current_stage,
                )
                return failed

    def _request(self, run_id: str) -> dict[str, Any]:
        request = self.artifact_store.read_json(run_id, "inputs/research_request.json")
        if not isinstance(request, dict):
            raise TypeError("research request artifact must contain an object")
        return request

    def _corpus_path(self, run_id: str) -> Path:
        return Path(self._request(run_id)["corpus_path"])

    def _check_survey(self, run: ResearchRun) -> None:
        # Evidence decisions cannot authorize a different draft or send a
        # local file edit to a verification provider on a later resume.
        if run.current_stage not in (WorkflowStage.CLAIM_VERIFICATION,
                                     WorkflowStage.AWAITING_EVIDENCE_REVIEW,
                                     WorkflowStage.EVALUATING):
            return
        path = "final/survey.md"
        checkpoint = self.workflow_store.get_checkpoint(run.run_id, WorkflowStage.DRAFTING)
        expected = checkpoint.output_artifact_hashes.get(path) if checkpoint else None
        if expected and (not self.artifact_store.exists(run.run_id, path)
                         or self.artifact_store.hash_file(run.run_id, path) != expected):
            raise ValueError("survey changed after drafting; restore the verified draft or start a new run")

    def _input_fingerprint(self, run: ResearchRun) -> str:
        corpus_path = self._corpus_path(run.run_id)
        upstream_hashes: dict[str, dict[str, str]] = {}
        stage_order = list(WorkflowStage)
        current_index = stage_order.index(run.current_stage)
        for stage in stage_order[:current_index]:
            checkpoint = self.workflow_store.get_checkpoint(run.run_id, stage)
            if checkpoint is not None and checkpoint.status == "completed":
                upstream_hashes[stage.value] = dict(checkpoint.output_artifact_hashes)
        return fingerprint_inputs(
            {
                "stage": run.current_stage.value,
                "topic": run.topic,
                "corpus_version": run.corpus_version,
                "revision_count": run.revision_count,
                "corpus_sha256": self._hash_path(corpus_path),
                "runtime_config": dict(self.runtime_config),
                "upstream_artifact_hashes": upstream_hashes,
                "control_artifact_hashes": self._control_artifact_hashes(run),
            }
        )

    def _control_artifact_hashes(self, run: ResearchRun) -> dict[str, str]:
        paths = ()
        if run.current_stage == WorkflowStage.DRAFTING:
            paths = ("evidence/revision_feedback.json",)
        if run.current_stage in (WorkflowStage.CLAIM_VERIFICATION, WorkflowStage.AWAITING_EVIDENCE_REVIEW,
                                 WorkflowStage.EVALUATING):
            paths = ("final/survey.md", "evidence/index_manifest.json")
        hashes = {
            path: self.artifact_store.hash_file(run.run_id, path)
            for path in paths
            if self.artifact_store.exists(run.run_id, path)
        }
        if run.current_stage in (WorkflowStage.AWAITING_EVIDENCE_REVIEW, WorkflowStage.EVALUATING):
            hashes["evidence_state"] = fingerprint_inputs({
                "results": [v.to_dict() for v in self.workflow_store.list_claim_verifications(run.run_id)],
                "decisions": [d.to_dict() for d in self.workflow_store.list_evidence_review_decisions(run.run_id)],
            })
        if "research_budget" in self.runtime_config:
            events = self.workflow_store.list_events(run.run_id)
            # An interrupted proposal can already exist when Drafting restarts.
            # Never replay its outbound edge after the decision or termination.
            changes = [e for e in events if e.event_type in (
                "research_proposed", "research_decided", "research_corpus", "research_stopped"
            )]
            if changes:
                hashes["research_state"] = str(changes[-1].event_id)
        return hashes

    def _checkpoint_is_reusable(
        self,
        checkpoint: StageCheckpoint | None,
        input_fingerprint: str,
    ) -> bool:
        if (
            checkpoint is None
            or checkpoint.status != "completed"
            or checkpoint.next_stage is None
            or checkpoint.input_fingerprint != input_fingerprint
        ):
            return False
        return all(
            self.artifact_store.exists(checkpoint.run_id, path)
            and self.artifact_store.hash_file(checkpoint.run_id, path) == expected_hash
            for path, expected_hash in checkpoint.output_artifact_hashes.items()
        )

    def _write_outputs(
        self,
        run_id: str,
        outputs: Mapping[str, Any],
    ) -> dict[str, str]:
        hashes = {}
        for relative_path, content in outputs.items():
            # Planning may replay under different settings. Keep the creation pin intact.
            if (self.review_profile is not None or "research_budget" in self.runtime_config
                    or "verification" in self.runtime_config) and relative_path == "inputs/research_request.json":
                hashes[relative_path] = self.artifact_store.hash_file(run_id, relative_path)
                continue
            if isinstance(content, str):
                record = self.artifact_store.write_text(run_id, relative_path, content)
            elif isinstance(content, bytes):
                record = self.artifact_store.write_bytes(run_id, relative_path, content)
            else:
                record = self.artifact_store.write_json(run_id, relative_path, content)
            hashes[record.relative_path] = record.sha256
        return hashes

    def _is_cancelled(self, run_id: str) -> bool:
        return self.workflow_store.get_run(run_id).status == RunStatus.CANCELLED

    @staticmethod
    def _hash_path(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()


__all__ = [
    "PersistentWorkflowEngine",
    "RetryableStageError",
    "StageWaitingError",
    "StageContext",
    "StageExecutionError",
    "StageHandler",
    "StageResult",
    "WorkflowStore",
]
