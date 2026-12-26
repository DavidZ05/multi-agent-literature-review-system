"""Score primary citation verdicts separately from two-source attribution."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class Observation:
    expected: str
    predicted: str
    attribution_correct: bool

    @property
    def mistake(self) -> bool:
        return self.expected != self.predicted or not self.attribution_correct


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def score(rows: list[Observation]) -> dict:
    tp = fp = fn = tn = 0
    contradictions = detected = attributed = 0
    for row in rows:
        positive = row.expected == "supported"
        accepted = row.predicted == "supported"
        if positive:
            if accepted:
                tp += 1
            else:
                fn += 1
        elif accepted:
            fp += 1
        else:
            tn += 1
        if row.expected == "contradicted":
            contradictions += 1
            detected += row.predicted == "contradicted"
        attributed += row.attribution_correct

    return {
        "counts": {
            "total": len(rows),
            "mistakes": sum(row.mistake for row in rows),
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "contradictions": contradictions,
            "contradictions_detected": detected,
            "correct_attributions": attributed,
            "expected": dict(Counter(row.expected for row in rows)),
            "predicted": dict(Counter(row.predicted for row in rows)),
        },
        "metrics": {
            "precision": _ratio(tp, tp + fp),
            "recall": _ratio(tp, tp + fn),
            "f1": _ratio(2 * tp, 2 * tp + fp + fn),
            "false_acceptance_rate": _ratio(fp, fp + tn),
            "contradiction_detection": _ratio(detected, contradictions),
            "citation_attribution_accuracy": _ratio(attributed, len(rows)),
        },
    }
