from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any, Sequence
import webbrowser

from src.literature_review.activity import (
    ActivityCoordinator,
    RunBusy,
    RunDeletionBusy,
    WorkbenchAlreadyRunningError,
    require_supported_platform,
)
from src.literature_review.cli_options import (
    _ExtendTupleAction as _ExtendTupleAction,
    _parser,
    _port_number as _port_number,
    _query_text as _query_text,
    _workbench_parser,
)
from src.literature_review.config import AgentConfigurationError, AgentRuntimeConfig
from src.literature_review.corpus import load_papers
from src.literature_review.discovery import ApprovalService
from src.literature_review.discovery.budget import ResearchBudget
from src.literature_review.documents.service import DocumentImportService
from src.literature_review.exporting import export_audit_bundle
from src.literature_review.models import CandidateStatus, RunStatus, WorkflowStage
from src.literature_review.orchestrator import Orchestrator
from src.literature_review.planning import ResearchPlanner, resolve_plan_corpus
from src.literature_review.plugins import (
    AgentPluginError,
    ProviderPluginError,
    build_agent_factory,
    build_provider_registry,
)
from src.literature_review.profiles import ReviewProfile
from src.literature_review.runtime import (
    build_engine,
    load_resume_budget,
    load_resume_full_text,
    load_resume_profile,
    load_resume_query_texts,
    load_resume_settings,
    retry_discovery,
)
from src.literature_review.storage import (
    CandidateDecisionNotAllowedError,
    LocalArtifactStore,
    CandidateNotFoundError,
    RunNotFoundError,
    SQLiteWorkflowStore,
)
from src.literature_review.version import VERSION as VERSION
from src.literature_review.verification import (
    EvidenceReviewDecision,
    VerificationStatus,
)
from src.literature_review.workflow import StageExecutionError
from src.literature_review.workbench.deletion import ArtifactDeletionManager
from src.literature_review.workbench.discovery_service import (
    EmptyCorpusError,
    PendingCandidatesError,
    require_discovery_ready,
)
from src.literature_review.workbench.jobs import WorkflowJobManager
from src.literature_review.workbench.research_service import (
    EMPTY_SEED,
    ResearchApprovalRequired,
    enabled_budget,
    record_research_decision,
    require_idle,
    require_initial_discovery,
    require_research_ready,
)
from src.literature_review.workbench.server import create_workbench_server
from src.literature_review.workbench.service import (
    RunDeletionConflictError,
    RunNotDeletableError,
    WorkbenchService,
)
from src.literature_review.workflow.research_loop import research_progress


def _print_json(value: Any, *, stream: Any | None = None) -> None:
    print(
        json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True),
        file=sys.stdout if stream is None else stream,
    )


def _legacy_main() -> int:
    try:
        result = Orchestrator(
            corpus_path=_default_corpus_path(),
            output_dir=Path.cwd() / "outputs",
        ).run()
    except AgentConfigurationError as exc:
        _print_configuration_error(exc)
        return 2
    _print_json(result)
    return 0


def _default_corpus_path() -> Path:
    return Path(__file__).with_name("resources") / "papers.json"


def _preview_plan(args: argparse.Namespace) -> None:
    plan = ResearchPlanner().plan(args.topic, profile=args.profile).to_dict()
    if args.output is not None:
        with args.output.open("x", encoding="utf-8") as stream:
            _print_json(plan, stream=stream)
    _print_json(plan)


def _approved_plan(args: argparse.Namespace) -> ReviewProfile | None:
    if args.plans is None:
        if args.approve_plan:
            raise ValueError("--approve-plan requires --plan or --plan-json")
        return None
    if len(args.plans) != 1:
        raise ValueError("supply exactly one research plan")
    if not args.approve_plan:
        raise ValueError("--plan or --plan-json requires --approve-plan")
    if args.query:
        raise ValueError("edit queries in the plan instead of using --query")

    source = args.plans[0]
    raw = source.read_text(encoding="utf-8") if isinstance(source, Path) else source
    plan = ReviewProfile.from_dict(json.loads(raw))
    if plan.topic != args.topic.strip():
        raise ValueError("--topic must match the approved plan topic")
    return plan


def _start_corpus(args: argparse.Namespace, plan: ReviewProfile | None) -> Path:
    corpus = args.corpus
    if corpus is None and args.research_mode != "off":
        corpus = EMPTY_SEED
    elif corpus is None and (plan is None or plan.profile == "memory"):
        corpus = _default_corpus_path()
    return resolve_plan_corpus(plan, corpus, args.discover)


def _print_configuration_error(exc: AgentConfigurationError) -> None:
    _print_json(
        {"error": "configuration_error", "message": str(exc)},
        stream=sys.stderr,
    )


def _doctor_report(
    store: SQLiteWorkflowStore,
    artifact_root: Path,
) -> tuple[int, dict[str, object]]:
    checks: list[dict[str, object]] = []

    def checked(name: str, operation: Any) -> None:
        try:
            detail = operation()
        except Exception as exc:
            checks.append({"name": name, "status": "error", "detail": str(exc)})
        else:
            checks.append({"name": name, "status": "ok", "detail": detail})

    checked("database", lambda: str(store.path.expanduser().resolve()))

    artifact_root = Path(artifact_root).expanduser().resolve()

    def check_artifacts() -> str:
        artifact_root.mkdir(parents=True, exist_ok=True)
        if not os.access(artifact_root, os.W_OK):
            raise PermissionError("artifact directory is not writable")
        return str(artifact_root)

    checked("artifacts", check_artifacts)
    checked(
        "default_corpus",
        lambda: f"{len(load_papers(_default_corpus_path()))} verified seed papers",
    )
    checked(
        "agent_configuration",
        lambda: AgentRuntimeConfig.from_env().active_backend,
    )
    checked(
        "provider_plugins",
        lambda: ", ".join(build_provider_registry().names()),
    )
    checked(
        "agent_plugins",
        lambda: ", ".join(build_agent_factory().manifest()),
    )
    status = "ok" if all(item["status"] == "ok" for item in checks) else "error"
    return (0 if status == "ok" else 2), {
        "status": status,
        "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "checks": checks,
    }


def run_workbench(
    store: SQLiteWorkflowStore,
    artifact_root: Path,
    *,
    host: str,
    port: int,
    open_browser: bool,
    default_corpus_path: Path,
) -> int:
    artifact_root = Path(artifact_root).expanduser().resolve()
    activity = ActivityCoordinator.for_artifact_root(artifact_root)
    manager = WorkflowJobManager(store, artifact_root)
    server = None
    try:
        deletion_manager = ArtifactDeletionManager(artifact_root)
        service = WorkbenchService(
            store,
            cancel=lambda run_id: build_engine(
                store,
                artifact_root,
            ).cancel(run_id),
            deletion_manager=deletion_manager,
        )
        try:
            def run_exists(run_id: str) -> bool:
                try:
                    store.get_run(run_id)
                except RunNotFoundError:
                    return False
                return True

            reconciliation = deletion_manager.reconcile_pending(
                run_exists,
                activity=activity,
            )
            if reconciliation.unresolved:
                print(
                    "Warning: "
                    f"{reconciliation.unresolved} artifact quarantines "
                    "need manual recovery.",
                    file=sys.stderr,
                )
        except Exception:
            print(
                "Warning: artifact reconciliation failed; continuing.",
                file=sys.stderr,
            )
        server = create_workbench_server(
            service,
            manager,
            host=host,
            port=port,
            default_corpus_path=default_corpus_path,
        )
        url = f"http://{host}:{server.server_address[1]}/"
        print(f"Literature Review Workbench: {url}", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    finally:
        manager.shutdown(wait=True)
        if server is not None:
            server.server_close()


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments:
        return _legacy_main()

    args = _parser().parse_args(arguments)
    if args.command is None:
        return _legacy_main()

    try:
        if args.command == "plan":
            _preview_plan(args)
            return 0
        if args.command == "start":
            budget = enabled_budget(
                ResearchBudget.from_dict({
                    key.removeprefix("research_"): value
                    for key, value in vars(args).items()
                    if key.startswith("research_") and value is not None
                }),
                args.discover,
            )
            review_profile = _approved_plan(args)
            corpus = _start_corpus(args, review_profile)
    except (OSError, TypeError, ValueError) as exc:
        _print_json(
            {"error": "invalid_request", "message": str(exc)}, stream=sys.stderr
        )
        return 2

    require_supported_platform()

    store = SQLiteWorkflowStore(args.db)
    store.initialize()
    try:
        if args.command == "ui":
            return run_workbench(
                store,
                args.artifacts,
                host=args.host,
                port=args.port,
                open_browser=not args.no_browser,
                default_corpus_path=_default_corpus_path(),
            )
        if args.command == "doctor":
            code, report = _doctor_report(store, args.artifacts)
            _print_json(report, stream=sys.stdout if code == 0 else sys.stderr)
            return code
        if args.command == "plugins":
            _print_json(
                {
                    "providers": list(build_provider_registry().options()),
                    "agents": build_agent_factory().manifest(),
                }
            )
            return 0
        if args.command == "status":
            _print_json(store.get_run(args.run_id).to_dict())
            return 0
        if args.command == "list":
            _print_json([run.to_dict() for run in store.list_runs()])
            return 0
        if args.command == "events":
            _print_json([event.to_dict() for event in store.list_events(args.run_id)])
            return 0
        if args.command == "research-progress":
            store.get_run(args.run_id)
            _print_json(research_progress(store, args.run_id))
            return 0
        if args.command == "research-decide":
            decision = record_research_decision(
                store,
                ActivityCoordinator.for_artifact_root(args.artifacts),
                args.run_id,
                plan_id=args.plan_id,
                action=args.action,
            )
            _print_json(decision)
            return 0
        if args.command == "discovery-attempts":
            _print_json(
                [
                    attempt.to_dict()
                    for attempt in store.list_discovery_attempts(args.run_id)
                ]
            )
            return 0
        if args.command == "documents":
            _print_json(
                [item.to_dict() for item in store.list_documents(args.run_id)]
            )
            return 0
        if args.command == "claims":
            _print_json([item.to_dict() for item in store.list_claims(args.run_id)])
            return 0
        if args.command == "evidence":
            _print_json(
                [
                    item.to_dict()
                    for item in store.list_claim_verifications(args.run_id)
                ]
            )
            return 0
        if args.command == "evidence-decide":
            if not args.reason.strip():
                raise ValueError("decision reason must be nonblank")
            activity = ActivityCoordinator.for_artifact_root(args.artifacts)
            with activity.resume_execution(args.run_id):
                run = store.get_run(args.run_id)
                if (
                    run.status != RunStatus.WAITING
                    or run.current_stage
                    != WorkflowStage.AWAITING_EVIDENCE_REVIEW
                ):
                    raise ValueError(
                        "evidence decisions require the evidence review gate"
                    )
                claim_results = [
                    item
                    for item in store.list_claim_verifications(args.run_id)
                    if item.claim_id == args.claim_id and item.blocking
                ]
                if not claim_results:
                    raise ValueError(
                        "claim has no blocking verification result"
                    )
                if args.action == "accept_risk" and any(
                    item.status
                    != VerificationStatus.FULL_TEXT_UNAVAILABLE
                    for item in claim_results
                ):
                    raise ValueError(
                        "accept_risk is allowed only for unavailable full text"
                    )
                decision = EvidenceReviewDecision.create(
                    args.run_id,
                    args.claim_id,
                    args.action,
                    args.reason.strip(),
                    "human-cli",
                    verification_fingerprints=tuple(
                        item.fingerprint for item in claim_results
                    ),
                )
                store.put_evidence_review_decision(decision)
            _print_json(decision.to_dict())
            return 0
        if args.command == "import-pdf":
            document = DocumentImportService(
                store,
                LocalArtifactStore(args.artifacts),
            ).import_pdf(
                args.run_id,
                args.citation_key,
                args.pdf_path,
            )
            _print_json(document.to_dict())
            return 0
        if args.command == "export":
            _print_json(
                export_audit_bundle(
                    store,
                    LocalArtifactStore(args.artifacts),
                    args.run_id,
                    args.output,
                    include_pdfs=not args.no_pdfs,
                )
            )
            return 0
        if args.command == "delete":
            service = WorkbenchService(store, artifact_root=args.artifacts)
            _print_json(service.delete_run(args.run_id))
            return 0
        if args.command == "candidates":
            status = None if args.status is None else CandidateStatus(args.status)
            _print_json(
                [
                    candidate.to_dict()
                    for candidate in store.list_candidates(args.run_id, status=status)
                ]
            )
            return 0
        approval = ApprovalService(store)
        if args.command == "approve":
            activity = ActivityCoordinator.for_artifact_root(args.artifacts)
            with activity.resume_execution(args.run_id):
                decision = approval.approve(
                    args.run_id,
                    args.candidate_id,
                    reason=args.reason,
                    category=args.category,
                    contribution=args.contribution,
                    tags=tuple(args.tags),
                )
            _print_json(decision.to_dict())
            return 0
        if args.command in {"reject", "defer"}:
            method = approval.reject if args.command == "reject" else approval.defer
            activity = ActivityCoordinator.for_artifact_root(args.artifacts)
            with activity.resume_execution(args.run_id):
                decision = method(
                    args.run_id,
                    args.candidate_id,
                    reason=args.reason,
                )
            _print_json(decision.to_dict())
            return 0
        if args.command == "close-discovery":
            activity = ActivityCoordinator.for_artifact_root(args.artifacts)
            with activity.resume_execution(args.run_id):
                require_discovery_ready(store, args.artifacts, args.run_id)
            _print_json({"run_id": args.run_id, "status": "ready_to_resume"})
            return 0

        if args.command == "resume":
            reservation = ActivityCoordinator.for_artifact_root(
                args.artifacts
            ).reserve_resume(args.run_id)
            try:
                with reservation.activate():
                    stored_run = store.get_run(args.run_id)
                    require_idle(store, args.run_id)
                    require_research_ready(store, stored_run)
                    if (
                        stored_run.current_stage
                        == WorkflowStage.AWAITING_CORPUS_APPROVAL
                    ):
                        require_discovery_ready(store, args.artifacts, args.run_id)
                    artifact_store = LocalArtifactStore(args.artifacts)
                    enabled, providers, max_results = load_resume_settings(
                        artifact_store,
                        args.run_id,
                    )
                    query_texts = load_resume_query_texts(
                        artifact_store,
                        args.run_id,
                    )
                    full_text_enabled = load_resume_full_text(
                        artifact_store,
                        args.run_id,
                    )
                    review_profile = load_resume_profile(artifact_store, args.run_id)
                    budget = enabled_budget(
                        load_resume_budget(artifact_store, args.run_id), enabled
                    )
                    engine = build_engine(
                        store,
                        args.artifacts,
                        discovery_enabled=enabled,
                        providers=providers,
                        max_results=max_results,
                        query_texts=query_texts,
                        full_text_enabled=full_text_enabled,
                        review_profile=review_profile,
                        **({"research_budget": budget} if budget else {}),
                    )
                    run = engine.resume(args.run_id)
            finally:
                reservation.release()
            _print_json(run.to_dict())
            return 0

        if args.command == "start":
            if len(args.query) > 8:
                _print_json(
                    {"error": "invalid_request", "message": "at most 8 queries are allowed"},
                    stream=sys.stderr,
                )
                return 2
            engine = build_engine(
                store,
                args.artifacts,
                discovery_enabled=args.discover,
                full_text_enabled=args.full_text,
                providers=tuple(args.providers),
                max_results=args.max_results,
                query_texts=tuple(args.query),
                review_profile=review_profile,
                **({"research_budget": budget} if budget else {}),
            )
            run = engine.start(args.topic, corpus)
        elif args.command == "retry-discovery":
            if len(args.query) > 8:
                _print_json(
                    {"error": "invalid_request", "message": "at most 8 queries are allowed"},
                    stream=sys.stderr,
                )
                return 2
            reservation = ActivityCoordinator.for_artifact_root(
                args.artifacts
            ).reserve_resume(args.run_id)
            try:
                with reservation.activate():
                    require_idle(store, args.run_id)
                    require_initial_discovery(store, store.get_run(args.run_id))
                    run = retry_discovery(
                        store,
                        args.artifacts,
                        args.run_id,
                        providers=tuple(args.providers),
                        max_results=args.max_results,
                        query_texts=tuple(args.query),
                    )
            finally:
                reservation.release()
        elif args.command == "cancel":
            engine = build_engine(store, args.artifacts)
            run = engine.cancel(args.run_id)
        else:
            raise AssertionError(f"unhandled command: {args.command}")
        _print_json(run.to_dict())
        return 0
    except ResearchApprovalRequired as exc:
        _print_json(
            {"error": "research_approval_required", "run_id": exc.run_id, "message": str(exc)},
            stream=sys.stderr,
        )
        return 3
    except PendingCandidatesError as exc:
        _print_json(
            {
                "error": "approval_required",
                "pending_candidate_count": exc.pending_count,
                **({"run_id": exc.run_id} if args.command == "resume" else {}),
            },
            stream=sys.stderr,
        )
        return 3
    except EmptyCorpusError as exc:
        _print_json(
            {"error": "empty_corpus", "run_id": exc.run_id, "message": str(exc)},
            stream=sys.stderr,
        )
        return 3
    except RunNotDeletableError as exc:
        _print_json(
            {
                "error": "run_not_deletable",
                "run_id": exc.run_id,
                "status": exc.status.value,
            },
            stream=sys.stderr,
        )
        return 3
    except CandidateDecisionNotAllowedError as exc:
        _print_json(
            {
                "error": "approval_not_allowed",
                "run_id": exc.run_id,
                "candidate_id": exc.candidate_id,
            },
            stream=sys.stderr,
        )
        return 3
    except RunDeletionConflictError as exc:
        _print_json(
            {
                "error": "run_deletion_conflict",
                "run_id": exc.run_id,
                "expected_status": exc.expected_status.value,
                "actual_status": exc.actual_status.value,
            },
            stream=sys.stderr,
        )
        return 3
    except (RunBusy, RunDeletionBusy) as exc:
        payload = {
            "error": (
                "run_busy" if isinstance(exc, RunBusy) else "run_deletion_busy"
            )
        }
        if exc.run_id is not None:
            payload["run_id"] = exc.run_id
        _print_json(payload, stream=sys.stderr)
        return 3
    except WorkbenchAlreadyRunningError as exc:
        _print_json(
            {
                "error": "workbench_already_running",
                "database": str(exc.database_path),
                "message": "Stop the existing Workbench or use a different database.",
            },
            stream=sys.stderr,
        )
        return 3
    except (RunNotFoundError, CandidateNotFoundError) as exc:
        _print_json(
            {"error": "run_not_found", "run_id": str(exc)},
            stream=sys.stderr,
        )
        return 2
    except StageExecutionError as exc:
        _print_json(
            {"error": "stage_execution_failed", "message": str(exc)},
            stream=sys.stderr,
        )
        return 1
    except AgentConfigurationError as exc:
        _print_configuration_error(exc)
        return 2
    except (ProviderPluginError, AgentPluginError) as exc:
        _print_json(
            {"error": "plugin_configuration_error", "message": str(exc)},
            stream=sys.stderr,
        )
        return 2
    except (FileNotFoundError, TypeError, ValueError) as exc:
        _print_json(
            {"error": "invalid_request", "message": str(exc)},
            stream=sys.stderr,
        )
        return 2
    except KeyboardInterrupt:
        interrupted_run_id = getattr(args, "run_id", None)
        if interrupted_run_id is None:
            runs = store.list_runs()
            interrupted_run_id = runs[0].run_id if runs else None
        payload: dict[str, Any] = {"error": "interrupted", "status": "paused"}
        if interrupted_run_id is not None:
            payload["run_id"] = interrupted_run_id
        _print_json(payload, stream=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())


def workbench_main(argv: Sequence[str] | None = None) -> int:
    parser = _workbench_parser()
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    translated = [
        "--db",
        str(args.db),
        "--artifacts",
        str(args.artifacts),
        "ui",
        "--host",
        args.host,
        "--port",
        str(args.port),
    ]
    if args.no_browser:
        translated.append("--no-browser")
    return main(translated)


__all__ = ["main", "run_workbench", "workbench_main"]
