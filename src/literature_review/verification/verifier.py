"""Stable verifier facade: retrieval, rule checks, optional semantic review and consistency."""

from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json

from src.literature_review.citations import CITATION_PATTERN
from src.literature_review.documents import DocumentRecord, DocumentStatus, EvidenceChunk
from .aggregation import SemanticAssessment, aggregate
from .consistency import flag_conflicts
from .deterministic import Assessment, assess_passages
from .feedback import complete_results, evidence_metrics, writer_feedback
from .models import AtomicClaim, ClaimVerification, VerificationStatus as Status
from .retrieval import CitationScopedRetriever
from .settings import VerificationSettings


def fingerprint(payload) -> str:
    data = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


class ClaimVerifier:
    VERSION = "deterministic-v4"

    def __init__(
        self, retriever: CitationScopedRetriever | None = None, *,
        supported_coverage: float = 0.58, partial_coverage: float = 0.30,
        settings: VerificationSettings | None = None, semantic: SemanticAssessment | None = None,
        cancellation_check=None,
    ) -> None:
        if not 0.0 < partial_coverage < supported_coverage <= 1.0:
            raise ValueError("verification coverage thresholds are invalid")
        self.settings = settings or VerificationSettings()
        if self.settings.mode != "deterministic" and semantic is None:
            raise ValueError("hybrid verification requires a semantic verifier")
        self.semantic = semantic
        self.retriever = retriever or CitationScopedRetriever(top_k=5)
        self.supported_coverage = supported_coverage
        self.partial_coverage = partial_coverage
        self.cancelled = cancellation_check

    def verify(self, claims, documents, chunks) -> tuple[ClaimVerification, ...]:
        documents_by_key = {(doc.run_id, doc.citation_key): doc for doc in documents}
        by_document = defaultdict(list)
        for chunk in chunks:
            by_document[chunk.run_id, chunk.citation_key, chunk.document_id].append(chunk)
        results = []
        for claim in claims:
            if not claim.requires_citation:
                continue
            for key in claim.citation_keys or (None,):
                if self.cancelled and self.cancelled():
                    raise RuntimeError("evidence verification cancelled")
                doc = documents_by_key.get((claim.run_id, key))
                scoped = by_document[claim.run_id, key, doc.document_id] if doc else []
                results.append(self._verify_one(claim, key, doc, scoped))
        return flag_conflicts(claims, results, fingerprint)

    def _verify_one(self, claim: AtomicClaim, key: str | None, doc: DocumentRecord | None,
                    scoped: list[EvidenceChunk]) -> ClaimVerification:
        audit = {"mode": self.settings.mode}
        evidence = ()
        if not key:
            rule = Assessment(Status.MISSING_CITATION, "This factual claim has no citation key.", 1.0)
        elif not doc or doc.status != DocumentStatus.PARSED:
            rule = Assessment(Status.FULL_TEXT_UNAVAILABLE,
                              "The cited source has no parsed full text available.", 1.0)
        else:
            text = CITATION_PATTERN.sub(" ", claim.text)
            hits = tuple(self.retriever.retrieve(text, key, scoped))[:self.settings.top_k]
            # Do not let a pluggable scorer inject foreign or fabricated text.
            if any(hit.chunk not in scoped for hit in hits):
                raise ValueError("retriever returned evidence outside the cited document")
            if hits:
                evidence = tuple(hit.chunk for hit in hits)
                rule, audit["passage_checks"] = assess_passages(
                    text, hits, self.supported_coverage, self.partial_coverage
                )
            else:
                rule = Assessment(Status.NOT_FOUND, "No citation-scoped evidence passage matched the claim.", 0.9)
        audit["deterministic_status"] = rule.status.value
        # Grade describes the available source, not whether the claim is true.
        # When several passages are selected, expose the weakest source used.
        if evidence:
            grade = max(chunk.evidence_grade for chunk in evidence)
        elif doc and doc.status == DocumentStatus.PARSED and scoped:
            grade = max(chunk.evidence_grade for chunk in scoped)
        elif doc:
            grade = "C" if doc.has_abstract else "D"
        else:
            grade = "E"
        audit["evidence_grade"] = grade
        result = rule
        if self.settings.mode != "deterministic" and evidence:
            result = aggregate(rule, claim, key, evidence, self.semantic, self.settings.mode, audit,
                               self.supported_coverage, self.partial_coverage)
        digest = fingerprint({
            "version": self.VERSION, "settings": self.settings.public_dict(),
            "claim": claim.to_dict(), "citation_key": key,
            "document_sha256": doc.sha256 if doc else None,
            "document_parser": doc.parser_version if doc else None,
            "chunks": [chunk.to_dict() for chunk in evidence],
            "thresholds": [self.supported_coverage, self.partial_coverage],
            "status": result.status.value, "audit": audit,
        })
        return ClaimVerification.create(
            run_id=claim.run_id, claim_id=claim.claim_id, citation_key=key,
            status=result.status, evidence_chunk_ids=tuple(c.chunk_id for c in evidence),
            evidence_pages=tuple(sorted({p for c in evidence for p in range(c.page_start, c.page_end + 1)})),
            reason=result.reason, confidence=round(result.confidence, 4),
            verifier=self.VERSION if self.settings.mode == "deterministic" else self.settings.mode + "-v1",
            blocking=result.status != Status.SUPPORTED, fingerprint=digest, audit=audit,
        )

    def report(self, claims, verifications) -> dict[str, object]:
        counts = Counter(item.status.value for item in verifications)
        blocking = [item for item in verifications if item.blocking]
        return {
            "verifier": self.VERSION if self.settings.mode == "deterministic" else self.settings.mode + "-v1",
            "verification": self.settings.public_dict(),
            "metrics": evidence_metrics(claims, verifications),
            "claim_count": len(claims),
            "citation_required_claim_count": sum(claim.requires_citation for claim in claims),
            "verification_count": len(verifications),
            "status_counts": dict(sorted(counts.items())),
            "blocking_count": len(blocking),
            "accepted": complete_results(claims, verifications) and not blocking,
            "blocking_claim_ids": sorted({item.claim_id for item in blocking}),
            "claims": [claim.to_dict() for claim in claims],
            "verifications": [item.to_dict() for item in verifications],
        }

    feedback = staticmethod(writer_feedback)


__all__ = ["ClaimVerifier"]
