"""Stored run queries, human decisions and artifact operations."""

from __future__ import annotations

import argparse

from src.literature_review.activity import ActivityCoordinator
from src.literature_review.discovery import ApprovalService
from src.literature_review.documents.service import DocumentImportService
from src.literature_review.exporting import export_audit_bundle
from src.literature_review.models import CandidateStatus
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore
from src.literature_review.workbench.discovery_service import require_discovery_ready
from src.literature_review.workbench.evidence_service import record_evidence_decision
from src.literature_review.workbench.research_service import record_research_decision
from src.literature_review.workbench.service import WorkbenchService
from src.literature_review.workflow.research_loop import research_progress


def review_command(args: argparse.Namespace, store: SQLiteWorkflowStore) -> object:
    command = args.command
    if command == "list":
        return [run.to_dict() for run in store.list_runs()]
    run_id = args.run_id
    if command == "status":
        return store.get_run(run_id).to_dict()
    if command == "events":
        return [event.to_dict() for event in store.list_events(run_id)]
    if command == "research-progress":
        store.get_run(run_id)
        return research_progress(store, run_id)
    if command == "discovery-attempts":
        return [item.to_dict() for item in store.list_discovery_attempts(run_id)]
    if command == "documents":
        return [item.to_dict() for item in store.list_documents(run_id)]
    if command == "claims":
        return [item.to_dict() for item in store.list_claims(run_id)]
    if command == "evidence":
        return [item.to_dict() for item in store.list_claim_verifications(run_id)]
    if command == "candidates":
        status = None if args.status is None else CandidateStatus(args.status)
        return [item.to_dict() for item in store.list_candidates(run_id, status=status)]
    if command == "import-pdf":
        service = DocumentImportService(store, LocalArtifactStore(args.artifacts))
        return service.import_pdf(run_id, args.citation_key, args.pdf_path).to_dict()
    if command == "export":
        return export_audit_bundle(
            store, LocalArtifactStore(args.artifacts), run_id, args.output,
            include_pdfs=not args.no_pdfs,
        )
    if command == "delete":
        return WorkbenchService(store, artifact_root=args.artifacts).delete_run(run_id)
    return _review_decision(args, store)


def _review_decision(args: argparse.Namespace, store: SQLiteWorkflowStore) -> object:
    activity = ActivityCoordinator.for_artifact_root(args.artifacts)
    if args.command == "research-decide":
        return record_research_decision(
            store, activity, args.run_id, plan_id=args.plan_id, action=args.action,
        )
    if args.command == "evidence-decide":
        return record_evidence_decision(
            store, activity, args.run_id, args.claim_id, args.action, args.reason,
            actor="human-cli",
            verification_fingerprints=args.verification_fingerprints,
        ).to_dict()

    with activity.resume_execution(args.run_id):
        if args.command == "close-discovery":
            require_discovery_ready(store, args.artifacts, args.run_id)
            return {"run_id": args.run_id, "status": "ready_to_resume"}
        approval = ApprovalService(store)
        if args.command == "approve":
            decision = approval.approve(
                args.run_id,
                args.candidate_id,
                reason=args.reason,
                category=args.category,
                contribution=args.contribution,
                tags=tuple(args.tags),
            )
        elif args.command in {"reject", "defer"}:
            method = approval.reject if args.command == "reject" else approval.defer
            decision = method(args.run_id, args.candidate_id, reason=args.reason)
        else:
            raise AssertionError(f"unhandled command: {args.command}")
    return decision.to_dict()
