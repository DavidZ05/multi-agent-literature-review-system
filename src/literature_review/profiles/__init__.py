"""Immutable, versioned contract shared by planning, discovery and review."""

from __future__ import annotations

from dataclasses import dataclass, fields
import hashlib
import json
from typing import Any

from src.literature_review.citations import CITATION_PATTERN


MEMORY_SECTIONS = (
    "Abstract", "1. Introduction", "2. Methodology", "3. Taxonomy of Agent Memory",
    "3.1 Approved Evidence by Category", "4. Mechanism Families", "5. Evaluation",
    "6. Reliability Risks", "7. Implications for Multi-Agent Literature Review Systems",
    "8. Open Problems", "9. Conclusion", "AI Disclosure", "References",
)
GENERAL_SECTIONS = (
    "Abstract", "Introduction", "Methodology", "Taxonomy", "Comparative Analysis",
    "Limitations", "Future Directions", "References",
)
_LIMITS = {
    "questions": (10, 500), "keywords": (20, 100), "queries": (8, 300),
    "inclusion_criteria": (12, 500), "exclusion_criteria": (12, 500),
    "sections": (16, 120), "rubric": (12, 500),
}


def _line(value: object, field: str, limit: int) -> str:
    if not isinstance(value, str) or not value.isprintable() or not value.strip():
        raise ValueError(f"{field} requires nonempty, single-line text")
    value = value.strip()
    if len(value) > limit:
        raise ValueError(f"{field} entries cannot exceed {limit} characters")
    if field != "queries" and CITATION_PATTERN.search(value):
        raise ValueError(f"{field} cannot contain citation keys")
    return value


@dataclass(frozen=True)
class ReviewProfile:
    profile: str
    topic: str
    questions: tuple[str, ...]
    keywords: tuple[str, ...]
    queries: tuple[str, ...]
    inclusion_criteria: tuple[str, ...]
    exclusion_criteria: tuple[str, ...]
    sections: tuple[str, ...]
    rubric: tuple[str, ...]
    version: int = 1

    def __post_init__(self) -> None:
        if type(self.version) is not int or self.version != 1:
            raise ValueError("unsupported research plan version")
        if self.profile not in ("memory", "general", "custom"):
            raise ValueError("profile must be memory, general or custom")
        object.__setattr__(self, "topic", _line(self.topic, "topic", 250))
        for name, (count, length) in _LIMITS.items():
            items = getattr(self, name)
            if not isinstance(items, (list, tuple)) or not 1 <= len(items) <= count:
                raise ValueError(f"{name} must contain between 1 and {count} entries")
            values = tuple(_line(item, name, length) for item in items)
            if len(set(v.casefold() for v in values)) != len(values):
                raise ValueError(f"duplicate entries in {name}")
            object.__setattr__(self, name, values)
        if len(self.sections) < 3 or self.sections[0] != "Abstract" or self.sections[-1] != "References":
            raise ValueError("sections must start with Abstract, include a body and end with References")
        if any("#" in title for title in self.sections):
            raise ValueError("use plain section titles without Markdown heading markers")
        if self.profile == "memory" and self.sections != MEMORY_SECTIONS:
            raise ValueError("the memory profile requires its fixed section outline")

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version, "profile": self.profile, "topic": self.topic,
            **{name: list(getattr(self, name)) for name in _LIMITS},
        }

    @classmethod
    def from_dict(cls, value: object) -> ReviewProfile:
        if not isinstance(value, dict) or set(value) != {field.name for field in fields(cls)}:
            raise ValueError("research plan fields do not match the versioned schema")
        return cls(**value)

    @property
    def scope_lines(self) -> frozenset[str]:
        """Literal approved constraints, never generated research findings."""
        return frozenset({
            *(f"**Research question:** {q}" for q in self.questions),
            *(f"**Include:** {item}" for item in self.inclusion_criteria),
            *(f"**Exclude:** {item}" for item in self.exclusion_criteria),
            *(f"**Review criterion:** {item}" for item in self.rubric),
        })

    @property
    def fingerprint(self) -> str:
        encoded = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(encoded.encode()).hexdigest()
