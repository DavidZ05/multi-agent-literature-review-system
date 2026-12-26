from __future__ import annotations

import os
from pathlib import Path

from src.literature_review.activity import ActivityCoordinator
from src.literature_review.documents.service import DocumentImportService, recover_import
from src.literature_review.models import RunStatus, WorkflowStage
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore
from src.literature_review.verification import EvidenceReviewDecision
from src.literature_review.verification.feedback import validate_decision
from src.literature_review.verification.settings import VerificationSettings
from src.literature_review.workbench.commands import (
    equivalent_command,
    scoped_command_arguments,
)
from src.literature_review.workbench.presenters import EvidencePresenter
from src.literature_review.workbench.research_service import require_idle
from src.literature_review.workflow.research_loop import research_progress


def resolve_verification_mode(full_text: bool, mode: str | None) -> str | None:
    if mode is not None and (not isinstance(mode, str) or not mode.strip()):
        raise ValueError("verification_mode must be a nonblank string")
    if not full_text:
        if mode not in (None, "deterministic"):
            raise ValueError("hybrid verification requires --full-text")
        return mode

    return VerificationSettings.from_env(os.environ, mode=mode).mode


def record_evidence_decision(
    store: SQLiteWorkflowStore,
    activity: ActivityCoordinator,
    run_id: str,
    claim_id: str,
    action: str,
    reason: str,
    *,
    actor: str,
    verification_fingerprints: list[str] | tuple[str, ...] | None = None,
) -> EvidenceReviewDecision:
    if not reason.strip():
        raise ValueError("decision reason must be nonblank")
    with activity.resume_execution(run_id):
        run = store.get_run(run_id)
        require_idle(store, run_id)
        recover_import(store, LocalArtifactStore(activity.artifact_root), run_id)
        if (
            run.status != RunStatus.WAITING
            or run.current_stage != WorkflowStage.AWAITING_EVIDENCE_REVIEW
        ):
            raise ValueError("evidence decisions require the evidence review gate")
        if action == "require_revision" and run.revision_count >= 2:
            raise ValueError("the evidence revision limit has been reached")
        claims = store.list_claims(run_id)
        latest = max((claim.draft_version for claim in claims), default=0)
        if not any(
            claim.claim_id == claim_id and claim.draft_version == latest
            for claim in claims
        ):
            raise ValueError("claim must belong to the latest draft")
        blocking = store.list_claim_verifications(
            run_id, claim_id=claim_id, blocking_only=True
        )
        if not blocking:
            raise ValueError("claim has no blocking verification result")
        fingerprints = tuple(item.fingerprint for item in blocking)
        if action == "acknowledge_conflict" and not verification_fingerprints:
            raise ValueError("conflict acknowledgement requires current verification fingerprints")
        if verification_fingerprints is not None and (
            not isinstance(verification_fingerprints, (list, tuple))
            or not all(isinstance(item, str) for item in verification_fingerprints)
            or set(verification_fingerprints) != set(fingerprints)
        ):
            raise ValueError("stale verification fingerprints; refresh evidence")
        progress = research_progress(store, run_id)
        try:
            validate_decision(action, blocking, progress)
        except ValueError as exc:
            if action == "accept_risk":
                raise ValueError("accept_risk is allowed only for unavailable full text") from exc
            raise
        decision = EvidenceReviewDecision.create(
            run_id, claim_id, action, reason.strip(), actor,
            verification_fingerprints=fingerprints,
        )
        store.put_evidence_review_decision(decision)
        return decision


class EvidenceWorkbenchService:
    def __init__(
        self,
        store: SQLiteWorkflowStore,
        artifact_root: Path,
        activity: ActivityCoordinator,
        presenter: EvidencePresenter,
    ) -> None:
        self.store = store
        self.artifact_root = artifact_root
        self.activity = activity
        self.presenter = presenter

    def decide(
        self,
        run_id: str,
        claim_id: str,
        action: str,
        reason: str,
        verification_fingerprints: list[str] | tuple[str, ...] | None = None,
    ) -> dict[str, object]:
        decision = record_evidence_decision(
            self.store, self.activity, run_id, claim_id, action, reason,
            actor="human-workbench",
            verification_fingerprints=verification_fingerprints,
        )
        return {
            "decision": decision.to_dict(),
            "evidence": self.presenter.detail(run_id),
            "equivalent_command": equivalent_command(
                *scoped_command_arguments(self.store, self.artifact_root),
                "evidence-decide",
                run_id,
                claim_id,
                f"--action={action}",
                f"--reason={reason.strip()}",
                *(f"--verification-fingerprint={value}"
                  for value in decision.verification_fingerprints),
            ),
        }

    def import_pdf(
        self,
        run_id: str,
        citation_key: str,
        pdf_path: str,
    ) -> dict[str, object]:
        document = DocumentImportService(
            self.store,
            LocalArtifactStore(self.artifact_root),
        ).import_pdf(run_id, citation_key, Path(pdf_path))
        return {
            "document": document.to_dict(),
            "evidence": self.presenter.detail(run_id),
            "equivalent_command": equivalent_command(
                *scoped_command_arguments(self.store, self.artifact_root),
                "import-pdf",
                run_id,
                citation_key,
                str(Path(pdf_path).expanduser().resolve()),
            ),
        }


__all__ = ["EvidenceWorkbenchService", "record_evidence_decision", "resolve_verification_mode"]
