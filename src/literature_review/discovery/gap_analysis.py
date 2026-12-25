"""Deterministic coverage checks for supplemental discovery."""

from __future__ import annotations

import re

from src.literature_review.citations import CITATION_PATTERN
from src.literature_review.corpus import PROJECT_TITLE
from src.literature_review.discovery.normalization import normalize_space
from src.literature_review.profiles import ReviewProfile
from src.literature_review.search import topic_terms


# Match the domain reviewer's memory facets against source descriptions, not
# stock headings in the memory writer or "metadata verified" provenance notes.
_MEMORY = {
    "memory mechanisms": ("mechanism", "retrieval", "reflection", "hierarchical", "forgetting"),
    "evaluation": ("evaluation", "benchmark", "longmemeval", "memoryagentbench"),
    "multi-agent reliability": ("reliability", "hallucination", "error propagation", "multi-agent"),
    "human governance": ("governance", "human-in-the-loop", "provenance", "human oversight"),
}
_GENERIC = set("""
    about above address affect affects among analysis approved based been between can
    citation citations cite comparative compare comparison contrast coverage define
    describe design designs direct discuss discussion distinguish evidence existing
    finding findings gap gaps generalizations has have identify impact include integrity
    into introduction is limitations literature method methodology methods missing more
    need needed needs not outcome outcomes paper papers question questions remain report
    reported results rubric settings should source sources strengthen survey trace under
    unsupported use used using was weak what when where why will would
""".split())
_CONFLICT = re.compile(r"\b(?:conflict\w*|contradic\w*|inconsisten\w*|disagree\w*)\b|矛盾|冲突")
_FULL_TEXT = re.compile(r"\b(?:full[\s_-]*text|pdfs?)\b|全文")
_WRITING = re.compile(r"\b(?:discussion|writing|wording|clarity|organization|structure)\b|论述|写作")
_FACETS = (
    "empirical studies", "comparative analysis", "case studies", "systematic review",
    "field experiments", "longitudinal studies", "replication", "meta analysis",
    "validation", "experimental results",
)


def _key(text: str) -> str:
    return normalize_space(text).casefold()


def _terms(text: str) -> set[str]:
    text = _key(text).replace("_", " ")
    # The planner may supply a whole unspaced Chinese topic as one keyword.
    text = re.sub(r"(?<=[\u3400-\u9fff]{2})[与和及](?=[\u3400-\u9fff]{2})", " ", text)
    return topic_terms(text) - _GENERIC


def _metadata(papers: list[dict]) -> str:
    parts = []
    for paper in papers:
        if type(paper.get("year")) is int:
            parts.append(str(paper["year"]))
        for field in ("title", "abstract", "category", "contribution", "evidence", "tags", "keywords"):
            value = paper.get(field)
            if isinstance(value, str):
                if field == "evidence" and value.startswith("metadata verified;"):
                    continue
                parts.append(value)
            elif isinstance(value, (list, tuple)):
                parts.extend(item for item in value if isinstance(item, str))
    return _key(" ".join(parts))


def _discussion(draft: str) -> str:
    lines = []
    for line in draft.splitlines():
        line = line.strip()
        if line == "## References":
            break
        if line.startswith(("#", "**Research question:**", "**Review criterion:**", "**Include:**", "**Exclude:**")):
            continue
        lines.append(CITATION_PATTERN.sub("", line))
    return _key(" ".join(lines))


def _mentions(text: str, term: str) -> bool:
    if re.search(r"[\u3040-\u30ff\u3400-\u9fff]", term):
        return term in text
    # Permit common singular/plural and hyphenation variants, not heat in wheat.
    phrase = r"[\s-]+".join(re.escape(word) for word in re.split(r"[\s-]+", term))
    if phrase.endswith("s") and not phrase.endswith("ss") and len(phrase) > 3:
        phrase = phrase[:-1]
    return bool(re.search(rf"(?<!\w){phrase}s?(?!\w)", text))


def _object(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _weak_areas(report: dict) -> set[str]:
    panel = _object(report.get("expert_panel"))
    domain = _object(panel.get("domain_review", report.get("domain_review", report)))
    missing = domain.get("missing_or_weak_areas")
    areas = set()
    if isinstance(missing, list):
        for area in missing:
            if isinstance(area, str) and area.strip():
                areas.add(_key(area))
    for area, status in _object(domain.get("coverage")).items():
        if not isinstance(area, str) or not area.strip():
            continue
        if status is False or isinstance(status, str) and _key(status) in {
            "missing", "weak", "absent", "not covered", "no evidence",
        }:
            areas.add(_key(area))
    return areas


def _search_text(value: str) -> str:
    return " ".join(re.findall(r"[^\W_][\w-]*", normalize_space(value)))


def _queries(topic: str, targets: list[str], previous: list[str], limit: int) -> list[str]:
    # Targets are approved keywords or fixed memory facets, never reviewer
    # labels, whole research questions, draft passages or paper metadata.
    base = _search_text(topic)[:250].strip()
    if not base:
        return []
    seen = {_search_text(query).casefold() for query in previous}
    seen.add(base.casefold())
    result = []
    followups = [f"{target} empirical studies" for target in targets]
    for facet in (*targets, *followups, *_FACETS):
        facet = _search_text(facet)[:49].strip()
        if not facet:
            continue
        # arXiv keeps only the first eight search terms.
        query = f"{base} {facet}" if len(base.split()) + len(facet.split()) <= 8 else f"{facet} {base}"
        if query.casefold() not in seen:
            seen.add(query.casefold())
            result.append(query)
            if len(result) == limit:
                break
    return result


class GapAnalysisAgent:
    def analyze(
        self,
        *,
        topic: str,
        profile: ReviewProfile | None,
        papers: list[dict],
        draft: str,
        review_report: dict,
        previous_queries: list[str],
        max_queries: int,
    ) -> dict:
        if type(max_queries) is not int or not 1 <= max_queries <= 8:
            raise ValueError("max_queries must be an integer from 1 to 8")
        if not isinstance(topic, str) or not topic.strip():
            raise ValueError("topic must be nonblank")
        if profile is not None and (not isinstance(profile, ReviewProfile) or profile.topic != topic.strip()):
            raise ValueError("topic must match the approved research plan")
        if not isinstance(papers, list) or not all(isinstance(p, dict) for p in papers):
            raise ValueError("papers must be a list of metadata records")
        if not isinstance(draft, str) or not isinstance(review_report, dict):
            raise ValueError("expected a draft string and review report object")
        if not isinstance(previous_queries, (list, tuple)) or not all(isinstance(q, str) for q in previous_queries):
            raise ValueError("previous_queries must contain query strings")

        metadata = _metadata(papers)
        discussion = _discussion(draft)
        weak = _weak_areas(review_report)
        gaps = []
        targets = []

        def add(kind: str, area: str) -> None:
            gap = {"kind": kind, "area": area}
            if gap not in gaps:
                gaps.append(gap)

        def check(
            area: str, terms: set[str] | tuple[str, ...], *, keyword: bool = False, target: bool = False,
        ) -> None:
            flagged = _key(area) in weak
            weak.discard(_key(area))
            if not terms:
                return
            # A keyword is a conjunction ("data privacy"); memory aliases
            # are alternatives, as are the topical cues in a longer question.
            match = all if keyword else any
            if not match(_mentions(metadata, term) for term in terms):
                add("evidence", area)
                if target:
                    targets.append(area)
            elif flagged or not match(_mentions(discussion, term) for term in terms):
                add("writing", area)

        memory = profile.profile == "memory" if profile else _key(topic) in {
            _key(PROJECT_TITLE), _key("Memory-Augmented LLM Agents"),
        }
        topic_words = _terms(topic)
        if not memory:
            # A passing panel question may reflect just one shared topic word.
            for word in sorted(topic_words):
                check(word, {word})

        if profile:
            for criterion in profile.rubric:
                weak.discard(_key(criterion))
            questions = {_search_text(q).casefold() for q in profile.questions}
            for keyword in profile.keywords:
                if "?" in _key(keyword) or _search_text(keyword).casefold() in questions:
                    continue
                check(keyword, _terms(keyword) - topic_words, keyword=True, target=True)
            for question in profile.questions:
                focus = _terms(question) - topic_words - {"evaluate"}
                if memory:
                    focus -= {"memory", "mechanisms", "retrieval", "strategies"}
                check(question, focus)

        for area, aliases in _MEMORY.items():
            if memory or (profile is None and area in weak):
                check(area, aliases, target=True)

        # Model-only labels may contain private text or instructions. Inspect
        # them locally but persist only fixed labels for the resulting gaps.
        for label in sorted(weak):
            label = label.replace("_", " ")
            if _FULL_TEXT.search(label):
                add("full_text", "full text unavailable")
            elif _CONFLICT.search(label):
                add("conflict", "conflicting evidence")
            elif _WRITING.search(label):
                add("writing", "discussion of approved sources")
            else:
                terms = _terms(label)
                if terms:
                    covered = any(_mentions(metadata, term) for term in terms - topic_words or terms)
                    add("writing" if covered else "evidence", "reviewer coverage")

        verification = _object(review_report.get("claim_verification"))
        counts = _object(verification.get("status_counts"))
        for status, kind in (("full_text_unavailable", "full_text"), ("contradicted", "conflict")):
            if counts.get(status) and not any(g["kind"] == kind for g in gaps):
                add(kind, status.replace("_", " "))
        if any(review_report.get(field) for field in (
            "unsupported_claims", "unknown_citations", "missing_citations", "missing_sections",
        )):
            add("writing", "citation or structure corrections")

        queries = []
        if any(gap["kind"] == "evidence" for gap in gaps):
            queries = _queries(topic, targets, previous_queries, max_queries)
        return {"gaps": gaps, "queries": queries}
