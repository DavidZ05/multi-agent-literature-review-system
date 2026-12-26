from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path

from src.literature_review.documents import EvidenceChunk
from src.literature_review.models import CandidatePaper, CandidateStatus
from src.literature_review.runtime import load_resume_verification_mode, load_resume_ocr_language
from src.literature_review.storage import LocalArtifactStore, SQLiteWorkflowStore
from src.literature_review.verification import ClaimVerification, feedback


def serialize_candidate_counts(
    counts: Mapping[CandidateStatus, int],
) -> dict[str, int]:
    return {status.value: counts.get(status, 0) for status in CandidateStatus}


def candidate_counts(candidates: Iterable[CandidatePaper]) -> dict[str, int]:
    counts = {status: 0 for status in CandidateStatus}
    for candidate in candidates:
        counts[candidate.status] += 1
    return serialize_candidate_counts(counts)


def _verified_passages(
    verification: ClaimVerification, chunks: Mapping[str, EvidenceChunk]
) -> dict[str, object]:
    passages = {
        key: chunks[key]
        for key in verification.evidence_chunk_ids
        if key in chunks and chunks[key].citation_key == verification.citation_key
    }
    serialized = verification.to_dict()
    serialized["evidence_chunk_ids"] = list(passages)
    serialized["evidence_pages"] = [
        page for page in verification.evidence_pages
        if any(chunk.page_start <= page <= chunk.page_end for chunk in passages.values())
    ]
    serialized["evidence"] = [
        {**chunk.to_dict(), "text": chunk.text[:1200]} for chunk in passages.values()
    ]
    audit = dict(verification.audit)
    if passages:
        audit.setdefault("evidence_grade", max(c.evidence_grade for c in passages.values()))
    for field in ("quotes", "adjudication_quotes"):
        if field not in audit:
            continue
        quotes = audit[field] if isinstance(audit[field], list) else []
        audit[field] = [
            {"chunk_id": quote["chunk_id"], "text": quote["text"]}
            for quote in quotes
            if isinstance(quote, dict)
            and isinstance(quote.get("chunk_id"), str)
            and quote["chunk_id"] in passages
            and isinstance(quote.get("text"), str)
            and quote["text"].strip()
            and quote["text"] in passages[quote["chunk_id"]].text
        ]
    serialized["audit"] = audit
    return serialized


class EvidencePresenter:
    def __init__(
        self, store: SQLiteWorkflowStore, artifacts: LocalArtifactStore | None = None
    ) -> None:
        self.store = store
        self.artifacts = artifacts

    def detail(self, run_id: str) -> dict[str, object]:
        mode = None
        ocr_language = None
        if self.artifacts is not None:
            try:
                mode = load_resume_verification_mode(self.artifacts, run_id)
                ocr_language = load_resume_ocr_language(self.artifacts, run_id)
            except (OSError, TypeError, ValueError):
                # Damaged request metadata must not hide the evidence history.
                pass
        documents = [
            item for item in self.store.list_documents(run_id) if item.run_id == run_id
        ]
        current_docs = {doc.citation_key: doc.document_id for doc in documents}
        all_claims = [item for item in self.store.list_claims(run_id) if item.run_id == run_id]
        latest_version = max(
            (claim.draft_version for claim in all_claims),
            default=0,
        )
        claims = [
            claim for claim in all_claims if claim.draft_version == latest_version
        ]
        citations = {claim.claim_id: claim.citation_keys for claim in claims}
        verifications = [
            item for item in self.store.list_claim_verifications(run_id)
            if item.run_id == run_id and item.claim_id in citations
            and (item.citation_key is None or item.citation_key in citations[item.claim_id])
        ]
        decisions = [
            item for item in self.store.list_evidence_review_decisions(run_id)
            if item.run_id == run_id and item.claim_id in citations
        ]
        chunks_by_id = {
            chunk.chunk_id: chunk
            for chunk in self.store.list_evidence_chunks(run_id)
            if chunk.run_id == run_id
            and current_docs.get(chunk.citation_key) == chunk.document_id
        }
        verifications_by_claim: dict[str, list[dict[str, object]]] = {}
        for verification in verifications:
            serialized = _verified_passages(verification, chunks_by_id)
            verifications_by_claim.setdefault(verification.claim_id, []).append(
                serialized
            )
        active_decisions = feedback.current_decisions(
            self.store, run_id, verifications, decisions
        )
        decisions_by_claim = {
            claim_id: decision.to_dict()
            for claim_id, decision in active_decisions.items()
        }
        decision_history_by_claim: dict[str, list[dict[str, object]]] = {}
        for decision in decisions:
            decision_history_by_claim.setdefault(decision.claim_id, []).append(
                decision.to_dict()
            )
        claim_rows: list[dict[str, object]] = []
        for claim in claims:
            results = verifications_by_claim.get(claim.claim_id, [])
            claim_rows.append(
                {
                    **claim.to_dict(),
                    "verifications": results,
                    "blocking": any(bool(item["blocking"]) for item in results),
                    "verification_fingerprints": [
                        item["fingerprint"] for item in results if item["blocking"]
                    ],
                    "decision": decisions_by_claim.get(claim.claim_id),
                    "decision_history": decision_history_by_claim.get(
                        claim.claim_id,
                        [],
                    ),
                }
            )
        return {
            "enabled": bool(mode or documents or claims),
            "verification_mode": mode or "deterministic",
            "ocr_language": ocr_language,
            "metrics": feedback.evidence_metrics(claims, verifications),
            "document_count": len(documents),
            "parsed_document_count": sum(
                item.status.value in {"parsed", "low_quality"} for item in documents
            ),
            "claim_count": len(claims),
            "draft_version": latest_version,
            "blocking_claim_count": sum(
                bool(row["blocking"]) for row in claim_rows
            ),
            "documents": [item.to_dict() for item in documents],
            "claims": claim_rows,
        }


class OutputPresenter:
    def __init__(self, artifact_root: Path) -> None:
        self.artifacts = LocalArtifactStore(artifact_root)

    def detail(self, run_id: str) -> dict[str, object]:
        survey_path = "final/survey.md"
        available = self.artifacts.exists(run_id, survey_path)
        survey = self.artifacts.read_text(run_id, survey_path) if available else ""
        return {
            "survey_available": available,
            "survey_markdown": survey,
        }


__all__ = [
    "EvidencePresenter",
    "OutputPresenter",
    "candidate_counts",
    "serialize_candidate_counts",
]
