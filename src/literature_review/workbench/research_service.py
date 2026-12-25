"""Shared CLI and Workbench admission checks for supplemental discovery."""

from __future__ import annotations

from pathlib import Path

from src.literature_review.activity import ActivityCoordinator, RunBusy
from src.literature_review.discovery.budget import ResearchBudget
from src.literature_review.job_state import ACTIVE_JOB_STATUSES
from src.literature_review.models import ResearchRun, RunStatus, WorkflowStage
from src.literature_review.storage import SQLiteWorkflowStore
from src.literature_review.workflow.research_loop import decide_research, research_progress


EMPTY_SEED = Path(__file__).resolve().parents[1] / "resources" / "empty.json"


class ResearchApprovalRequired(ValueError):
    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        super().__init__("approve or decline the pending research plan before resuming")


def enabled_budget(
    budget: ResearchBudget | None, discover: bool
) -> ResearchBudget | None:
    if budget is None:
        return None
    if not isinstance(budget, ResearchBudget):
        raise TypeError("research_budget must be a ResearchBudget")
    if budget.mode == "off":
        return None
    if not discover:
        raise ValueError("supplemental research requires --discover")
    return budget


def require_idle(store: SQLiteWorkflowStore, run_id: str) -> None:
    # Start jobs reserve a new ID before they have a run_id or a per-run lock.
    for job in store.list_jobs():
        if job.status in ACTIVE_JOB_STATUSES and run_id in (
            job.run_id,
            (job.result or {}).get("run_id"),
            (job.result or {}).get("reserved_run_id"),
            (job.request or {}).get("prepared_run_id"),
        ):
            raise RunBusy(run_id)


def require_research_ready(store: SQLiteWorkflowStore, run: ResearchRun) -> None:
    if run.current_stage != WorkflowStage.AWAITING_RESEARCH_APPROVAL:
        return
    progress = research_progress(store, run.run_id)
    rounds = progress["rounds"]
    if progress["pending_plan"] is not None or (
        run.status == RunStatus.WAITING
        and (not rounds or rounds[-1]["status"] not in ("approved", "declined"))
    ):
        raise ResearchApprovalRequired(run.run_id)


def require_initial_discovery(store: SQLiteWorkflowStore, run: ResearchRun) -> None:
    if (run.status, run.current_stage) not in {
        (RunStatus.WAITING, WorkflowStage.AWAITING_CORPUS_APPROVAL),
        (RunStatus.RETRY_WAIT, WorkflowStage.DISCOVERING),
    }:
        raise ValueError("discovery retry is not available for this run")
    progress = research_progress(store, run.run_id)
    if progress["rounds"] or progress["pending_plan"] is not None:
        raise ValueError("discovery retry is not available during supplemental research")


def record_research_decision(
    store: SQLiteWorkflowStore,
    activity: ActivityCoordinator,
    run_id: str,
    *,
    plan_id: str,
    action: str,
) -> dict:
    if not isinstance(plan_id, str) or not plan_id.strip():
        raise ValueError("plan_id must be a nonblank string")
    if action not in ("approve", "decline"):
        raise ValueError("action must be approve or decline")
    with activity.resume_execution(run_id):
        run = store.get_run(run_id)
        require_idle(store, run_id)
        if (
            run.status != RunStatus.WAITING
            or run.current_stage != WorkflowStage.AWAITING_RESEARCH_APPROVAL
        ):
            raise ValueError("research decisions require the research approval gate")
        pending = research_progress(store, run_id)["pending_plan"]
        if pending is None or pending["plan_id"] != plan_id:
            raise ValueError("plan_id does not match the pending research plan")
        return decide_research(store, run_id, plan_id=plan_id, action=action)
