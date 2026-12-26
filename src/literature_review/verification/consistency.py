"""Find possible disagreements across studies without transferring evidence."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from itertools import combinations
import re

from src.literature_review.citations import CITATION_PATTERN
from src.literature_review.quantities import directions, numbers
from .deterministic import opposite
from .models import AtomicClaim, ClaimVerification, VerificationStatus


def _features(text: str) -> tuple[str, tuple[str, ...]]:
    text = CITATION_PATTERN.sub("", text).strip(" .").casefold()
    head, *context = re.split(r"\b(?:in|on|among|under|during|for|with)\b", text, maxsplit=1)
    words = re.findall(r"[^\W\d_]+", head)
    terms = tuple(word for word in words if not directions(word) and not numbers(word)
                  and word not in {"not", "no", "never", "does", "do", "did", "the", "a", "an"})
    # A metric alone needs its context: accuracy on ImageNet is not accuracy on COCO.
    if len(terms) == 1 and context:
        # "Accuracy on X increased" and "accuracy increased on X" share a key.
        terms += tuple(word for word in context[0].split() if not directions(word))
    return text, terms


def flag_conflicts(claims: list[AtomicClaim] | tuple[AtomicClaim, ...],
                   results: list[ClaimVerification], fingerprint) -> tuple[ClaimVerification, ...]:
    by_id = {c.claim_id: c for c in claims}
    groups = defaultdict(list)
    for item in results:
        if item.status != VerificationStatus.SUPPORTED:
            continue
        text, key = _features(by_id[item.claim_id].text)
        if len(key) >= 2 or (key and directions(text)):
            groups[key].append((item, text))
    flags = defaultdict(list)
    for group in groups.values():
        for (a, first), (b, second) in combinations(group, 2):
            if a.citation_key == b.citation_key or a.claim_id == b.claim_id:
                continue
            values = numbers(first), numbers(second)
            if opposite(first, second):
                kind = "direction"
            elif all(values) and values[0] != values[1]:
                kind = "value"
            else:
                continue
            for current, other in ((a, b), (b, a)):
                flags[current.claim_id, current.citation_key].append({
                    "claim_id": other.claim_id, "citation_key": other.citation_key,
                    "fingerprint": other.fingerprint, "kind": kind,
                    "reason": "Potential disagreement. Compare datasets, models, metrics and experimental conditions.",
                })
    checked = []
    for item in results:
        matches = flags.get((item.claim_id, item.citation_key))
        if matches:
            matches.sort(key=lambda entry: (entry["claim_id"], entry["citation_key"]))
            digest = fingerprint([item.fingerprint, matches])
            item = replace(item, blocking=True, reason=matches[0]["reason"],
                           audit={**item.audit, "conflicts": matches}, fingerprint=digest,
                           verification_id="verification_" + digest[:32])
        checked.append(item)
    return tuple(checked)
