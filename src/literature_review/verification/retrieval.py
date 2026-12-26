from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from heapq import nsmallest
import math
import re

from src.literature_review.documents import EvidenceChunk
from .normalization import stem, units
from .reranking import EmbeddingScorer, rerank_score


_SHORTLIST_SIZE = 10
_K1 = 1.2
_B = 0.75
_TOKEN = re.compile(r"\d+(?:\.\d+)?(?:%|(?:ms|kib|kb|days)\b)|[a-z0-9]+", re.IGNORECASE)
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has",
    "in", "is", "it", "of", "on", "or", "that", "the", "this", "to", "was",
    "were", "with", "we", "their", "its", "can", "may", "agent", "agents",
}


@dataclass(frozen=True)
class RetrievalHit:
    chunk: EvidenceChunk
    score: float
    claim_coverage: float
    matched_terms: tuple[str, ...]
    bm25_score: float = 0.0
    embedding_score: float | None = None


class CitationScopedRetriever:
    """Rerank up to ten positive BM25 hits, using only the caller's scoped chunks.

    An optional embedding_scorer(claim_text, passage_text) returns a similarity
    in [0, 1] for each shortlisted passage. The default is entirely lexical.
    """

    def __init__(
        self, *, top_k: int = 5, embedding_scorer: EmbeddingScorer | None = None
    ) -> None:
        if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 1:
            raise ValueError("top_k must be positive")
        self.top_k = top_k
        self.embedding_scorer = embedding_scorer

    def retrieve(
        self,
        claim_text: str,
        citation_key: str,
        chunks: tuple[EvidenceChunk, ...] | list[EvidenceChunk],
    ) -> tuple[RetrievalHit, ...]:
        query = _terms(claim_text)
        if not query:
            return ()
        claim_terms = set(query)
        # Non-matching passages still contribute to corpus size and mean length.
        size = total_length = 0
        frequencies: Counter[str] = Counter()
        candidates = []
        for chunk in chunks:
            if chunk.citation_key != citation_key:
                continue
            terms = _terms(chunk.text)
            size += 1
            total_length += len(terms)
            counts = Counter(term for term in terms if term in claim_terms)
            if counts:
                frequencies.update(counts.keys())
                candidates.append((chunk, len(terms), counts))
        if not candidates:
            return ()
        average_length = total_length / size
        idf = {
            term: math.log1p((size - df + 0.5) / (df + 0.5))
            for term, df in frequencies.items()
        }

        def bm25(length: int, counts: Counter[str]) -> float:
            norm = _K1 * (1 - _B + _B * length / average_length)
            return math.fsum(
                idf[term] * tf * (_K1 + 1) / (tf + norm)
                for term, tf in counts.items()
            )

        shortlist = nsmallest(
            _SHORTLIST_SIZE,
            ((bm25(length, counts), chunk, counts) for chunk, length, counts in candidates),
            key=lambda item: (-item[0], item[1].page_start, item[1].chunk_id),
        )
        hits: list[RetrievalHit] = []
        for raw_score, chunk, counts in shortlist:
            coverage = len(counts) / len(claim_terms)
            similarity = (
                self.embedding_scorer(claim_text, chunk.text)
                if self.embedding_scorer is not None else None
            )
            score = rerank_score(
                relative_bm25=raw_score / shortlist[0][0],
                coverage=coverage,
                claim_terms=query,
                passage_terms=_terms(chunk.text),
                section_match=not claim_terms.isdisjoint(_terms(chunk.section or "")),
                embedding_score=similarity,
            )
            hits.append(
                RetrievalHit(
                    chunk=chunk,
                    score=score,
                    claim_coverage=round(coverage, 6),
                    matched_terms=tuple(sorted(counts)),
                    bm25_score=raw_score,
                    embedding_score=similarity,
                )
            )
        hits.sort(key=lambda hit: (-hit.score, hit.chunk.page_start, hit.chunk.chunk_id))
        return tuple(hits[: self.top_k])


def _terms(text: str) -> list[str]:
    text = re.sub(r"\bevery (?:seven days|7days|week)\b", "weekly", units(text), flags=re.I)
    text = re.sub(r"\bran for (?=\d+(?:\.\d+)?(?:ms|days)\b)", "lasted ", text, flags=re.I)
    text = re.sub(r"\b(?:did|does|do|was|were|is|are)n['\u2019]t\b", "not", text, flags=re.I)
    return [
        stem(token)
        for token in (match.group(0).lower() for match in _TOKEN.finditer(text))
        if (len(token) > 2 or token.endswith("%")) and token not in _STOPWORDS
    ]


__all__ = ["CitationScopedRetriever", "RetrievalHit"]
