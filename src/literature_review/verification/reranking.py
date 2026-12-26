"""Bounded, local passage scoring for the citation-scoped BM25 shortlist."""

from __future__ import annotations

from collections.abc import Callable, Sequence
import math


# (claim text, passage text) -> similarity in [0, 1]. No model is loaded here.
EmbeddingScorer = Callable[[str, str], float]


def rerank_score(
    *,
    relative_bm25: float,
    coverage: float,
    claim_terms: Sequence[str],
    passage_terms: Sequence[str],
    section_match: bool,
    embedding_score: float | None = None,
) -> float:
    """Reward adjacent claim terms without changing lexical verification coverage."""
    pairs = set(zip(claim_terms, claim_terms[1:]))
    if pairs:
        adjacent = pairs.intersection(zip(passage_terms, passage_terms[1:]))
        order = len(adjacent) / len(pairs)
    else:
        order = coverage
    score = 0.45 * relative_bm25 + 0.40 * coverage + 0.12 * order + 0.03 * section_match
    if embedding_score is not None:
        if not math.isfinite(embedding_score) or not 0 <= embedding_score <= 1:
            raise ValueError("embedding_scorer must return a finite score in [0, 1]")
        score = (score + embedding_score) / 2
    return round(score, 6)
