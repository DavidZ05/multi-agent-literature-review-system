"""Validated, run-scoped limits. A budget controls admission, not billing."""

from dataclasses import asdict, dataclass
from math import isfinite


@dataclass(frozen=True)
class ResearchBudget:
    mode: str = "off"
    max_rounds: int = 2
    max_queries: int = 3
    max_results: int = 10
    max_revisions: int = 2
    timeout_minutes: int = 30
    max_cost_usd: float | None = None

    def __post_init__(self):
        if self.mode not in ("off", "manual", "auto"):
            raise ValueError("research mode must be off, manual or auto")
        for key, low, high in (
            ("max_rounds", 1, 5), ("max_queries", 1, 8), ("max_results", 1, 50),
            ("max_revisions", 0, 5), ("timeout_minutes", 1, 240),
        ):
            value = getattr(self, key)
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"{key} must be an integer from {low} to {high}")
        cost = self.max_cost_usd
        if cost is not None and (
            type(cost) not in (int, float) or not 0 < cost <= 1_000_000 or not isfinite(cost)
        ):
            raise ValueError("max_cost_usd must be positive and at most 1000000")

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict):
            raise ValueError("research_budget must be an object")
        try:
            return cls(**value)
        except TypeError as exc:
            raise ValueError("invalid research budget fields") from exc

    def to_dict(self):
        return asdict(self)

    def exhausted(self, usage: dict) -> str | None:
        if usage["active_ms"] >= self.timeout_minutes * 60_000:
            return "timeout"
        if self.max_cost_usd is not None:
            if usage["cost_usd"] is None:
                return "cost_unknown"
            if usage["cost_usd"] >= self.max_cost_usd:
                return "cost_limit"
        return None
