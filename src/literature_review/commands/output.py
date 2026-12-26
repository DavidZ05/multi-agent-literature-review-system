"""CLI JSON streams and exit codes for persistent commands."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Callable

from src.literature_review.activity import RunBusy, RunDeletionBusy, WorkbenchAlreadyRunningError
from src.literature_review.config import AgentConfigurationError
from src.literature_review.plugins import AgentPluginError, ProviderPluginError
from src.literature_review.storage import (
    CandidateDecisionNotAllowedError,
    CandidateNotFoundError,
    RunNotFoundError,
    SQLiteWorkflowStore,
)
from src.literature_review.workbench.discovery_service import EmptyCorpusError, PendingCandidatesError
from src.literature_review.workbench.research_service import ResearchApprovalRequired
from src.literature_review.workbench.service import RunDeletionConflictError, RunNotDeletableError
from src.literature_review.workflow import StageExecutionError


def _print_json(value: Any, *, stream: Any | None = None) -> None:
    print(
        json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True),
        file=sys.stdout if stream is None else stream,
    )


def _print_configuration_error(exc: AgentConfigurationError) -> None:
    _print_json(
        {"error": "configuration_error", "message": str(exc)},
        stream=sys.stderr,
    )


def run_with_errors(
    args: argparse.Namespace, store: SQLiteWorkflowStore, operation: Callable[[], int]
) -> int:
    try:
        return operation()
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
