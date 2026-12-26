"""Shared evidence gate, including the Workbench and CLI decision policy."""

from collections import Counter, defaultdict

from .models import VerificationStatus as Status, active_evidence_decisions


def current_decisions(store, run_id, verifications, decisions):
    active = active_evidence_decisions(verifications, decisions)
    if not active:
        return {}
    consumed = {
        decision_id for event in store.list_events(run_id) if event.event_type == "stage_transition"
        for decision_id in event.payload.get("consumed_evidence_decisions", ())
    }
    return {key: item for key, item in active.items() if item.decision_id not in consumed}


def validate_decision(action, blocking, progress):
    if not blocking:
        raise ValueError("claim has no blocking verification result")
    if action == "require_revision":
        return
    if action == "accept_risk":
        if not all(v.status == Status.FULL_TEXT_UNAVAILABLE for v in blocking):
            raise ValueError("risk acceptance is allowed only when cited full text is unavailable")
        return
    if action == "acknowledge_conflict":
        if not all(v.status == Status.SUPPORTED and v.audit.get("conflicts") for v in blocking):
            raise ValueError("only locally supported claims with flagged conflicts can be acknowledged")
        return
    if action == "request_search":
        from src.literature_review.discovery.budget import ResearchBudget
        budget = progress["budget"]
        if (not all(v.status in {Status.NOT_FOUND, Status.PARTIALLY_SUPPORTED} for v in blocking)
                or budget["mode"] == "off" or len(progress["rounds"]) >= budget["max_rounds"]
                or progress.get("stop_reason") not in (None, "gaps_resolved")):
            raise ValueError("supplemental search requires an evidence gap and an available research round")
        exhausted = ResearchBudget.from_dict(budget).exhausted(progress["usage"])
        if exhausted:
            raise ValueError(f"supplemental research budget exhausted: {exhausted}")
        return
    raise ValueError("unknown evidence decision")


def complete_results(claims, verifications):
    expected = Counter((c.claim_id, key) for c in claims if c.requires_citation
                       for key in (c.citation_keys or (None,)))
    return bool(expected) and expected == Counter((v.claim_id, v.citation_key) for v in verifications)


def evidence_metrics(claims, verifications):
    by_claim = defaultdict(list)
    for item in verifications:
        by_claim[item.claim_id].append(item)
    priority = [Status.CONTRADICTED, Status.MISSING_CITATION, Status.FULL_TEXT_UNAVAILABLE,
                Status.NOT_FOUND, Status.UNCERTAIN, Status.PARTIALLY_SUPPORTED, Status.SUPPORTED]
    counts = Counter()
    grades = Counter()
    conflicts = 0
    for claim in claims:
        if not claim.requires_citation:
            continue
        results = by_claim[claim.claim_id]
        grade = max((v.audit.get("evidence_grade", "unknown") for v in results), default="E")
        grades[grade] += 1
        statuses = {v.status for v in results}
        if not complete_results([claim], results):
            statuses.add(Status.UNCERTAIN)
        if any(v.audit.get("conflicts") for v in results):
            conflicts += 1
        counts[min(statuses, key=priority.index).value] += 1
    total = sum(counts.values())
    return {"total": total, "supported": counts["supported"],
            "coverage": counts["supported"] / total if total else 0.0,
            "status_counts": dict(counts), "conflict_count": conflicts,
            **({"evidence_grade_counts": dict(grades)} if grades and "unknown" not in grades else {})}


def writer_feedback(claims, verifications):
    by_id = {claim.claim_id: claim for claim in claims}
    instructions = {
        Status.MISSING_CITATION: "Add a verified citation or remove the factual claim.",
        Status.FULL_TEXT_UNAVAILABLE: "Import an accessible PDF, replace the source, or request a documented risk acceptance.",
        Status.CONTRADICTED: "Inspect the cited passage and correct or remove the claim.",
        Status.SUPPORTED: "Explain the conflicting studies and distinguish their conditions.",
    }
    issues = []
    for item in verifications:
        if not item.blocking:
            continue
        claim = by_id[item.claim_id]
        issues.append({
            "claim_id": item.claim_id, "claim": claim.original_text or claim.text,
            "atomic_text": claim.text, "section": claim.section, "citation_key": item.citation_key,
            "status": item.status.value, "reason": item.reason,
            "required_action": instructions.get(item.status, "Narrow, rewrite, or remove the claim using the cited source passage."),
        })
    return {
        "accepted": complete_results(claims, verifications) and not issues,
        "issues": issues,
        "instruction": "Correct or remove the flagged claims. Never substitute a citation without support.",
    }
