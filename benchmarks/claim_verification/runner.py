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
SPLITS = ("dev", "holdout")
HOLDOUT_SHA256 = "3c953cf3cb71d2f34590cadef3dc8a9a5e159fded5a46b377a77155a0fdb6579"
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
        if self.category not in CATEGORIES:
            raise ValueError("unknown category")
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


def _read_cases(stem: str) -> list[Case]:
    path = DATA / f"{stem}.jsonl"
    contents = path.read_text(encoding="utf-8")
    if stem == "holdout" and hashlib.sha256(contents.encode()).hexdigest() != HOLDOUT_SHA256:
        raise ValueError("frozen holdout checksum mismatch")
    if not contents:
        raise ValueError(f"{path.name}: no cases")
    fields = {"category": stem} if stem in CATEGORIES else {}
    cases = []
    for number, line in enumerate(contents.splitlines(), 1):
        try:
            cases.append(Case(**fields, **json.loads(line)))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{path.name}:{number}: {exc}") from exc
    return cases


def _load_splits(split: str) -> dict[str, list[Case]]:
    if split not in (*SPLITS, "all"):
        raise ValueError(f"unknown split: {split}")
    groups = {}
    ids = set()
    claims = set()
    for name in SPLITS if split == "all" else (split,):
        files = (*CATEGORIES, "dev") if name == "dev" else ("holdout",)
        groups[name] = [case for stem in files for case in _read_cases(stem)]
        for case in groups[name]:
            claim = " ".join(case.claim.casefold().split())
            if case.id in ids or claim in claims:
                raise ValueError(f"{name}: duplicate case id or claim")
            ids.add(case.id)
            claims.add(claim)
    return groups


def load_cases(split: str = "all") -> list[Case]:
    return [case for group in _load_splits(split).values() for case in group]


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


def _summary(split: str, groups: dict[str, list[Case]], rows: list[Observation]) -> dict:
    # Include split membership and preserve the order of the two citation probes.
    payload = json.dumps({name: [asdict(c) for c in cases] for name, cases in groups.items()})
    return {
        "format": FORMAT,
        "split": split,
        "dataset_sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
        **score(rows),
    }


def run_benchmark(split: str = "all") -> dict:
    groups = _load_splits(split)
    rows = []
    mistakes = []
    summaries = {}
    for name, cases in groups.items():
        verifier = ClaimVerifier()
        observations = []
        for case in cases:
            row, detail = _evaluate(verifier, case)
            observations.append(row)
            # Never emit holdout prompts, labels or individual verdicts in reports.
            if name == "dev" and row.mistake:
                mistakes.append(detail)
        summaries[name] = _summary(name, {name: cases}, observations)
        rows.extend(observations)
    report = _summary(split, groups, rows) if split == "all" else summaries[split]
    if split == "all":
        report["splits"] = summaries
    return {**report, "verifier": ClaimVerifier.VERSION, "mistakes": mistakes}
