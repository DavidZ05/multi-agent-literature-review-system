"""Project a run's supplemental research state from the append-only SQLite journal."""

from __future__ import annotations

from typing import Any

from src.literature_review.discovery.budget import ResearchBudget
from src.literature_review.models import RunStatus, WorkflowStage
from src.literature_review.workflow.checkpoints import fingerprint_inputs


def research_progress(store, run_id: str) -> dict[str, Any]:
    from src.literature_review.observability import summarize_usage

    events = store.list_events(run_id)
    budget = ResearchBudget().to_dict()
    rounds = []
    gaps = []
    stop = None
    for event in events:
        data = event.payload
        if event.event_type == "run_created":
            budget = data.get("research_budget", budget)
        elif event.event_type == "research_analysis":
            gaps = data["gaps"]
            if rounds:
                rounds[-1]["resolved_gaps"] = data["resolved_gaps"]
        elif event.event_type == "research_proposed":
            stop = None
            gaps = data["gaps"]
            rounds.append({
                **data, "status": "pending" if budget["mode"] == "manual" else "approved",
                "added_candidates": 0, "added_papers": 0, "resolved_gaps": [],
            })
        elif event.event_type == "research_decided":
            rounds[-1]["status"] = "approved" if data["action"] == "approve" else "declined"
        elif event.event_type == "research_search_started":
            rounds[-1]["status"] = "searching"
        elif event.event_type == "research_screened":
            rounds[-1].update(status="screening", added_candidates=data["added_candidates"])
        elif event.event_type == "research_corpus":
            rounds[-1].update(status="completed", added_papers=data["added_papers"])
        elif event.event_type == "research_stopped":
            stop = data["reason"]
            if rounds and rounds[-1]["status"] not in ("completed", "declined"):
                rounds[-1]["status"] = "stopped"
    pending = None
    if rounds and rounds[-1]["status"] == "pending":
        run = store.get_run(run_id)
        if run.status == RunStatus.WAITING and run.current_stage == WorkflowStage.AWAITING_RESEARCH_APPROVAL:
            pending = rounds[-1]
    return {
        "budget": budget, "rounds": rounds, "pending_plan": pending,
        "stop_reason": stop, "gaps": gaps, "usage": summarize_usage(events),
    }


def decide_research(store, run_id: str, *, plan_id: str, action: str) -> dict:
    decision = store.decide_research_plan(run_id, plan_id, action)
    return {"run_id": run_id, **decision.payload, "status": "ready_to_resume"}


def record(context, name, **payload):
    context.workflow_store.append_event(
        context.run.run_id, "research_" + name, payload, context.run.current_stage
    )


def stop_research(context, reason, gaps):
    record(context, "stopped", reason=reason, gaps=gaps)


def assess_panel(context, papers, draft, review_report):
    """Propose new evidence only. Missing discussion stays in the writing loop."""
    from src.literature_review.discovery.gap_analysis import GapAnalysisAgent
    from src.literature_review.observability import track_agent

    store, run = context.workflow_store, context.run
    state = research_progress(store, run.run_id)
    rounds = state["rounds"]
    if state["stop_reason"]:
        return None
    budget = ResearchBudget.from_dict(state["budget"])
    queries = list(dict.fromkeys(q.text for q in store.list_search_queries(run.run_id)))
    with track_agent("gap_analysis"):
        analysis = GapAnalysisAgent().analyze(
            topic=run.topic, profile=context.review_profile, papers=papers,
            draft=draft, review_report=review_report, previous_queries=queries,
            max_queries=budget.max_queries,
        )
    gaps = analysis["gaps"]
    evidence = {g["area"] for g in gaps if g["kind"] == "evidence"}
    baseline = rounds[-1]["gaps"] if rounds else []
    resolved = sorted({g["area"] for g in baseline if g["kind"] == "evidence"} - evidence)
    record(context, "analysis", gaps=gaps, resolved_gaps=resolved, round=len(rounds))
    proposed = analysis["queries"][:budget.max_queries]
    if not evidence:
        reason = "gaps_resolved"
    elif len(rounds) >= 2 and not resolved and not rounds[-2]["resolved_gaps"]:
        reason = "no_improvement"
    elif len(rounds) >= budget.max_rounds:
        reason = "round_limit"
    elif not proposed:
        reason = "no_new_queries"
    else:
        reason = budget.exhausted(state["usage"])
    if reason:
        stop_research(context, reason, gaps)
        review_report["research_gaps"] = gaps
        review_report["research_stop_reason"] = reason
        return None
    plan = {
        "round": len(rounds) + 1, "queries": proposed, "gaps": gaps,
        "providers": context.runtime_config["discovery_providers"],
        "max_results": budget.max_results,
        "paper_count": len(papers),
    }
    plan["plan_id"] = fingerprint_inputs({"run_id": run.run_id, **plan})
    record(context, "proposed", **plan)
    return plan


def evidence_proposal(context, state, decision_ids, paper_count):
    """Use approved search terms only. Never copy evidence or reviewer notes into queries."""
    from src.literature_review.discovery.gap_analysis import _queries
    from src.literature_review.workflow.engine import StageWaitingError

    rounds = state["rounds"]
    budget = ResearchBudget.from_dict(state["budget"])
    previous = [q.text for q in context.workflow_store.list_search_queries(context.run.run_id)]
    previous.extend(query for item in rounds for query in item["queries"])
    queries = _queries(context.run.topic, ["replication", "validation"], previous, budget.max_queries)
    reason = budget.exhausted(state["usage"])
    if reason or not queries:
        raise StageWaitingError(f"cannot supplement evidence: {reason or 'no_new_queries'}; revise the claim")
    plan = {
        "round": len(rounds) + 1, "queries": queries,
        "gaps": [{"kind": "evidence", "area": "claim support"}],
        "providers": context.runtime_config["discovery_providers"],
        "max_results": budget.max_results, "paper_count": paper_count,
        "decision_ids": decision_ids,
    }
    plan["plan_id"] = fingerprint_inputs({"run_id": context.run.run_id, **plan})
    record(context, "proposed", **plan)
    return plan


def record_corpus(context, records):
    if not context.runtime_config.get("research_budget"):
        return
    state = research_progress(context.workflow_store, context.run.run_id)
    if not state["rounds"]:
        return
    latest = state["rounds"][-1]
    if latest["status"] == "screening":
        added = max(0, len(records) - latest["paper_count"])
        record(context, "corpus", added_papers=added, plan_id=latest["plan_id"])
        if not added:
            stop_research(context, "no_new_evidence", state["gaps"])
    elif not state["stop_reason"] and not latest["added_papers"]:
        stop_research(context, "no_new_evidence", state["gaps"])
