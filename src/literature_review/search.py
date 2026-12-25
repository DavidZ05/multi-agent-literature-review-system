from __future__ import annotations

from collections import defaultdict
from datetime import date
import re
from typing import Any

from src.literature_review.base import RuntimeAwareAgent
from src.literature_review.corpus import PROJECT_TITLE

__all__ = ["SearchAgent"]


def topic_terms(text: str) -> set[str]:
    return set(re.findall(r"\w{2,}", text.casefold())) - {
        "the", "and", "for", "from", "with", "what", "how", "which", "are", "does",
        "this", "that", "can", "study", "studies", "research", "review", "across",
        "an", "as", "at", "by", "do", "in", "of", "on", "or", "to", "their",
    }


class SearchAgent(RuntimeAwareAgent):
    """Selects and groups papers from the verified corpus."""

    supports_api = False

    def run(self, papers: list[dict[str, Any]]) -> dict[str, Any]:
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for paper in papers:
            grouped[paper["category"]].append(paper)

        for category in grouped:
            grouped[category].sort(key=lambda item: (item["year"], item["title"]))

        report = {
            "agent": "Search Agent",
            "backend": self.backend_note(),
            "date": date.today().isoformat(),
            "records_identified": len(papers),
            "records_included": len(papers),
            "grouped_papers": grouped,
        }
        profile = self.review_profile
        if profile is not None and profile.profile != "memory":
            return {**report, **profile.to_dict(), "query": profile.topic}
        return {
            **report,
            "query": PROJECT_TITLE,
            "inclusion_criteria": [
                "Directly addresses LLM agent memory mechanisms, management, or evaluation.",
                "Provides a reusable design pattern, benchmark, or empirical finding.",
                "Has a stable arXiv or publisher URL for reference verification.",
            ],
        }
