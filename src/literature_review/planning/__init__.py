"""Deterministic research planning. Previewing a plan never contacts providers."""

from __future__ import annotations

from pathlib import Path
import re

from src.literature_review.corpus import load_papers
from src.literature_review.profiles import GENERAL_SECTIONS, MEMORY_SECTIONS, ReviewProfile


class ResearchPlanner:
    def plan(self, topic: str, profile: str = "general") -> ReviewProfile:
        if not isinstance(topic, str) or not topic.strip() or len(topic.strip()) > 250:
            raise ValueError("topic must contain 1 to 250 characters")
        topic = topic.strip()
        terms = re.findall(r"[\w]+(?:-[\w]+)*", topic.casefold())
        keywords = tuple(dict.fromkeys(
            word[:100] for word in terms
            if word not in {"a", "an", "the", "and", "in", "of", "on", "to", "for", "with"}
        ))[:20]
        memory = profile == "memory"
        if memory:
            facets = ("mechanisms", "evaluation", "reliability")
            focus = "memory mechanisms and retrieval strategies"
        else:
            facets = ("survey", "methods", "evaluation")
            focus = "methods and study designs"
        return ReviewProfile(
            profile=profile,
            topic=topic,
            questions=(
                f"Which {focus} are reported for {topic}?",
                f"How do studies of {topic} define and evaluate their outcomes?",
                "Which limitations and gaps remain across studies?",
            ),
            keywords=keywords or (topic[:100],),
            queries=(topic, *(f"{topic} {facet}" for facet in facets)),
            inclusion_criteria=(
                f"Directly addresses {topic}.",
                "Describes a method, evaluation or synthesis relevant to a research question.",
            ),
            exclusion_criteria=(
                "Only mentions the topic in passing.",
                "Duplicates a retained study without adding evidence.",
            ),
            sections=MEMORY_SECTIONS if memory else GENERAL_SECTIONS,
            rubric=(
                "Trace claims to approved papers.",
                f"Compare {focus} and distinguish their evaluation settings.",
                "Identify limitations and avoid unsupported generalizations.",
            ),
        )


def resolve_plan_corpus(
    plan: ReviewProfile | None, corpus: Path | None, discover: bool
) -> Path:
    """Never silently seed a new domain with the bundled memory survey."""
    resources = Path(__file__).resolve().parents[1] / "resources"
    general = plan is not None and plan.profile != "memory"
    if corpus is None:
        if general and discover:
            return resources / "empty.json"
        raise ValueError("a corpus is required unless starting general/custom discovery")
    path = Path(corpus).expanduser().resolve()
    if general:
        if path in (resources / "papers.json", resources.parents[2] / "data" / "papers.json"):
            raise ValueError("choose a topic-specific corpus or leave it blank for discovery")
        if not path.is_file():
            raise ValueError("the selected corpus must be an existing file")
        if not load_papers(path) and not discover:
            raise ValueError("a nonempty corpus is required without discovery")
    return path
