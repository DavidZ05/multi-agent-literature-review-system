"""Local gate for two independent assessments; the model never grants a waiver."""

from __future__ import annotations

from typing import Protocol

from src.literature_review.api.errors import APIResponseError
from src.literature_review.citations import CITATION_PATTERN
from src.literature_review.documents import EvidenceChunk
from .deterministic import Assessment, assess_passage
from .models import AtomicClaim, VerificationStatus as Status
from .retrieval import _terms
from .semantic import _validate_assessment


class SemanticAssessment(Protocol):
    def assess(self, claim: AtomicClaim, citation_key: str, chunks: tuple[EvidenceChunk, ...],
               *, adjudicate: bool = False) -> dict: ...


def _supports_quote(text, quote, supported, partial):
    terms = set(_terms(text))
    coverage = len(terms.intersection(_terms(quote))) / max(len(terms), 1)
    return assess_passage(text, quote, coverage, supported, partial).status == Status.SUPPORTED


def aggregate(rule: Assessment, claim: AtomicClaim, key: str, chunks: tuple[EvidenceChunk, ...],
              model: SemanticAssessment, mode: str, audit: dict,
              supported: float, partial: float) -> Assessment:
    excerpts = {chunk.chunk_id: chunk.text for chunk in chunks}
    semantic = Status.UNCERTAIN
    try:
        first = _validate_assessment(model.assess(claim, key, chunks), claim.text, excerpts)
        semantic = Status(first["status"])
        audit.update(semantic_status=semantic.value, semantic_reason=first["reason"], quotes=first["quotes"])
        if mode == "hybrid_adjudication" and (
            semantic != rule.status or semantic == Status.UNCERTAIN
        ):
            second = _validate_assessment(model.assess(claim, key, chunks, adjudicate=True), claim.text, excerpts)
            audit.update(adjudication_status=second["status"], adjudication_reason=second["reason"],
                         adjudication_quotes=second["quotes"])
            if second["status"] == Status.CONTRADICTED.value:
                semantic = Status.CONTRADICTED
            elif second["status"] != semantic.value and semantic != Status.CONTRADICTED:
                semantic = Status.UNCERTAIN
    except APIResponseError as exc:
        if exc.retryable:
            raise
        audit["invalid_response"] = True
        audit.setdefault("semantic_status", Status.UNCERTAIN.value)
        if semantic != Status.CONTRADICTED:
            semantic = Status.UNCERTAIN

    if rule.status == Status.CONTRADICTED:
        return rule
    if semantic == Status.CONTRADICTED:
        return Assessment(semantic, "The semantic review flagged a possible contradiction.", 0.5)
    if rule.status != Status.SUPPORTED:
        return rule
    if semantic != Status.SUPPORTED:
        return Assessment(semantic, "Semantic support was not established. Review the cited passages.", 0.5)
    local_support = {row["chunk_id"] for row in audit["passage_checks"] if row["status"] == "supported"}
    text = CITATION_PATTERN.sub(" ", claim.text)
    if not any(q["chunk_id"] in local_support and _supports_quote(text, q["text"], supported, partial)
               for q in first["quotes"]):
        return Assessment(Status.UNCERTAIN, "The cited quotation does not establish the claim.", 0.5)
    return Assessment(Status.SUPPORTED, "Local checks and the quoted evidence agree.", rule.confidence)
