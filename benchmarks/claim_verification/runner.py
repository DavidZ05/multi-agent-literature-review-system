"""Evaluate parsed, synthetic passages with the default verifier, entirely in memory."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import hashlib
import json
from pathlib import Path

from src.literature_review.citations import validate_citation_key
from src.literature_review.documents import DocumentRecord, DocumentStatus, EvidenceChunk
from src.literature_review.verification import AtomicClaim, ClaimType, ClaimVerifier

from .metrics import Observation, score


CATEGORIES = ("supported", "contradicted", "partially_supported", "numerical_errors", "paraphrases")
DATA = Path(__file__).parent
FORMAT = "claim-verification-v1"
RUN_ID = "run_" + "0" * 32


@dataclass(frozen=True)
class Case:
    category: str
    id: str
    claim: str
    cited: str
    expected: str
    supporting: str
    passages: dict[str, str]

    def __post_init__(self) -> None:
        if not all(isinstance(v, str) and v.strip() for v in (self.id, self.claim)):
            raise ValueError("blank case id or claim")
        if not isinstance(self.passages, dict) or len(self.passages) != 2:
            raise ValueError("expected two candidate sources")
        for key, passage in self.passages.items():
            validate_citation_key(key)
            if not isinstance(passage, str) or not passage.strip():
                raise ValueError("blank passage")
        if self.cited not in self.passages or self.supporting not in self.passages:
            raise ValueError("unknown cited or supporting source")
        if self.expected not in ("supported", "contradicted", "partially_supported", "not_found"):
            raise ValueError("unknown gold status")
        if (self.expected == "supported") != (self.cited == self.supporting):
            raise ValueError("gold status and attribution disagree")


def load_cases() -> list[Case]:
    cases = []
    ids = set()
    for category in CATEGORIES:
        path = DATA / f"{category}.jsonl"
        lines = path.read_text(encoding="utf-8").splitlines()
        if not lines:
            raise ValueError(f"{path.name}: no cases")
        for number, line in enumerate(lines, 1):
            try:
                case = Case(category=category, **json.loads(line))
                if case.id in ids:
                    raise ValueError(f"duplicate case id: {case.id}")
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{path.name}:{number}: {exc}") from exc
            ids.add(case.id)
            cases.append(case)
    return cases


def _sources(case: Case) -> tuple[list[DocumentRecord], dict[str, EvidenceChunk]]:
    documents = []
    chunks = {}
    for key, passage in case.passages.items():
        raw = passage.encode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
        document = DocumentRecord.acquired(
            RUN_ID, key, f"https://example.invalid/{key}.pdf",
            relative_path=f"documents/{key}.pdf", sha256=digest,
            byte_size=len(raw), access_method="imported",
        )
        documents.append(replace(
            document, status=DocumentStatus.PARSED, parser="synthetic",
            parser_version="1", page_count=1, parsed_at=document.retrieved_at,
            parse_quality=1.0,
        ))
        chunks[key] = EvidenceChunk.create(
            run_id=RUN_ID, document_id=document.document_id, document_sha256=digest,
            citation_key=key, section="Results", page_start=1, page_end=1,
            text=passage, char_start=0, char_end=len(passage), settings_fingerprint=FORMAT,
        )
    return documents, chunks


def _evaluate(verifier: ClaimVerifier, case: Case) -> tuple[Observation, dict]:
    documents, chunks = _sources(case)
    # Keep the two citation probes independent, with both documents visible each time.
    verdicts = {}
    grounded = True
    for key in case.passages:
        claim = AtomicClaim.create(
            run_id=RUN_ID, draft_version=1, text=case.claim,
            claim_type=ClaimType.FACTUAL, citation_keys=(key,), section="Results",
            paragraph_index=0, sentence_index=0, requires_citation=True,
        )
        (result,) = verifier.verify([claim], documents, list(chunks.values()))
        if result.claim_id != claim.claim_id or result.citation_key != key:
            raise ValueError(f"{case.id}: verifier returned a mismatched claim or citation")
        verdicts[key] = result.status.value
        if result.evidence_chunk_ids or verdicts[key] == "supported":
            grounded &= set(result.evidence_chunk_ids) == {chunks[key].chunk_id}

    accepted = {key for key, status in verdicts.items() if status == "supported"}
    row = Observation(case.expected, verdicts[case.cited], grounded and accepted == {case.supporting})
    detail = {
        "id": case.id, "category": case.category, "claim": case.claim,
        "cited": case.cited, "passages": case.passages,
        "supporting": case.supporting, "verdicts": verdicts,
        "evidence_in_scope": grounded, **asdict(row),
    }
    return row, detail


def run_benchmark() -> dict:
    cases = load_cases()
    payload = json.dumps([asdict(case) for case in cases], sort_keys=True)
    verifier = ClaimVerifier()
    rows = []
    mistakes = []
    for case in cases:
        row, detail = _evaluate(verifier, case)
        rows.append(row)
        if row.expected != row.predicted or not row.attribution_correct:
            mistakes.append(detail)
    return {
        "format": FORMAT,
        "dataset_sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
        "verifier": verifier.VERSION,
        **score(rows),
        "mistakes": mistakes,
    }
