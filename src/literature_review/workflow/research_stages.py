"""Human supplemental query gate and bounded discovery stage."""

from time import monotonic

from src.literature_review.discovery.budget import ResearchBudget
from src.literature_review.discovery.service import AllProvidersFailedError
from src.literature_review.models import CandidateStatus, WorkflowStage
from src.literature_review.workflow.engine import StageResult, StageWaitingError
from src.literature_review.workflow.research_loop import record, research_progress


def proposal_result(plan, mode):
    return StageResult(
        WorkflowStage.AWAITING_RESEARCH_APPROVAL if mode == "manual"
        else WorkflowStage.SUPPLEMENTAL_DISCOVERY,
        {f"research/round_{plan['round']}/plan.json": plan},
    )


def review_queries(context):
    state = research_progress(context.workflow_store, context.run.run_id)
    latest = state["rounds"][-1]
    if latest["status"] == "pending":
        raise StageWaitingError("approve or decline the proposed supplemental queries")
    if latest["status"] == "declined":
        if not state["stop_reason"]:
            record(context, "stopped", reason="declined", gaps=state["gaps"])
        destination = WorkflowStage.DRAFTING
    elif latest["status"] == "approved":
        destination = WorkflowStage.SUPPLEMENTAL_DISCOVERY
    else:
        raise ValueError("invalid research decision")
    return StageResult(destination, {
        f"research/round_{latest['round']}/decision.json": {
            "plan_id": latest["plan_id"], "status": latest["status"],
        }
    })


class SupplementalDiscovery:
    def __init__(self, providers):
        self.providers = providers

    def __call__(self, context):
        from src.literature_review.discovery.supplemental import run_supplemental

        store, run_id = context.workflow_store, context.run.run_id
        state = research_progress(store, run_id)
        plan = state["rounds"][-1]
        budget = ResearchBudget.from_dict(state["budget"])
        path = f"research/round_{plan['round']}/search.json"
        if plan["status"] in ("screening", "stopped"):
            receipt = next(e.payload for e in reversed(store.list_events(run_id))
                           if e.event_type in ("research_screened", "research_stopped"))
            restored = {}
            for key, expected in receipt["outputs"].items():
                if context.artifact_store.hash_file(run_id, key) != expected:
                    raise ValueError("supplemental search artifact has changed")
                restored[key] = context.artifact_store.read_json(run_id, key)
            target = (WorkflowStage.AWAITING_CORPUS_APPROVAL if plan["status"] == "screening"
                      else WorkflowStage.DRAFTING)
            return StageResult(target, restored)
        if (plan["status"] not in ("approved", "searching")
                or list(self.providers) != plan["providers"]
                or plan["round"] > budget.max_rounds
                or not 0 < len(plan["queries"]) <= budget.max_queries
                or plan["max_results"] != budget.max_results):
            raise ValueError("unapproved supplemental search")
        remaining = budget.timeout_minutes * 60 - state["usage"]["active_ms"] / 1000
        deadline = monotonic() + remaining
        reason = budget.exhausted(state["usage"])
        artifacts = {}
        if not reason:
            if plan["status"] == "approved":
                record(context, "search_started", plan_id=plan["plan_id"])
            try:
                outcome = run_supplemental(
                    run=context.run, artifact_store=context.artifact_store, workflow_store=store,
                    providers=self.providers, profile=context.review_profile,
                    plan_id=plan["plan_id"], queries=plan["queries"], max_results=budget.max_results,
                    cancellation_check=lambda: context.is_cancelled() or monotonic() >= deadline,
                )
                artifacts.update(outcome.output_artifacts)
            except AllProvidersFailedError:
                reason = "provider_failure"
            except BaseException:
                store.fail_active_discovery_attempts(run_id)
                raise
            if monotonic() >= deadline:
                reason = "timeout"
        pending = store.list_candidates(run_id, status=CandidateStatus.PENDING)
        artifacts[path] = {
            "plan_id": plan["plan_id"], "added_candidates": len(pending),
            "reason": reason or (None if pending else "no_new_evidence"),
        }
        if pending:
            artifacts["discovery/screening_summary.json"] = {
                "pending_candidate_count": len(pending),
                "candidate_ids": [item.candidate_id for item in pending],
                "review_required": True, "reason": "candidate_corpus_approval",
            }
        # Persist the complete result before committing its receipt. A crash
        # before engine checkpointing must not lose the original attempt summary.
        hashes = {key: context.artifact_store.write_json(run_id, key, data).sha256
                  for key, data in artifacts.items()}
        if pending:
            record(context, "screened", added_candidates=len(pending), plan_id=plan["plan_id"],
                   outputs=hashes)
            return StageResult(WorkflowStage.AWAITING_CORPUS_APPROVAL, artifacts)
        record(context, "stopped", reason=reason or "no_new_evidence", gaps=state["gaps"],
               outputs=hashes)
        return StageResult(WorkflowStage.DRAFTING, artifacts)
