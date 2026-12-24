"""Ordered factual anchors shared by evidence verification and final polish."""

from __future__ import annotations

import re


_NUMBER = re.compile(
    r"(?<![A-Za-z0-9_])(?P<value>[+\-\u2212]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?)"
    r"(?:\s*(?P<unit>%|(?i:percent)\b|(?:ms|s|MB|GB|KB|mb|gb|kb)\b))?"
    r"|\b(?i:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|"
    r"forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion)\b"
)
_DIRECTION = re.compile(
    r"\b(?:(?P<increase>increas(?:e[sd]?|ing)|improv(?:e[sd]?|ing)|higher|"
    r"ris(?:e[sn]?|ing)|rose|grow(?:s|th|n|ing)?|grew|gain(?:s|ed)?|outperform(?:s|ed)?)|"
    r"decreas(?:e[sd]?|ing)|reduc(?:e[sd]?|ing)|lower|decline[sd]?|drop(?:s|ped)?|"
    r"fall(?:s|en|ing)?|fell|degrade[sd]?|worsen(?:s|ed)?|underperform(?:s|ed)?)\b",
    re.IGNORECASE,
)
_SENTENCE_BOUNDARY = re.compile(
    r"(?<=[.!?;])(?<!\bet al\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bFig\.)(?<!\bvs\.)\s+",
    re.IGNORECASE,
)


def _quantity(match: re.Match[str]) -> str:
    unit = match["unit"]
    if not unit:
        return match[0]
    return match["value"] + ("%" if unit.lower() == "percent" else unit)


def numbers(text: str) -> list[str]:
    return [_quantity(match) for match in _NUMBER.finditer(text)]


def directions(text: str) -> list[str]:
    return [
        "increase" if match["increase"] else "decrease"
        for match in _DIRECTION.finditer(text)
    ]


def quantitative_bindings(text: str, *, include_trends: bool = False) -> list[str]:
    # Keep the full quantitative clause: neither a bag of numbers nor the
    # nearest word can distinguish swapped metrics, endpoints, or qualifiers.
    bindings = []
    for sentence in _SENTENCE_BOUNDARY.split(text):
        if not _NUMBER.search(sentence):
            if not include_trends or not _DIRECTION.search(sentence):
                continue
            # Retain the existing allowance for qualitative rewording only.
            sentence = re.sub(r"\boverall\b", "", sentence)
        normalized = _NUMBER.sub(_quantity, sentence)
        normalized = re.sub(r"\b(?:may|might|could|can)\b", "may", normalized)
        bindings.append(" ".join(normalized.rstrip(" .;").split()))
    return bindings


def supports_anchors(claim: str, evidence: str) -> bool:
    bindings = quantitative_bindings(claim)
    if bindings:
        if len(bindings) != 1:
            return False
        # A second value for the same statement makes the match ambiguous.
        target = bindings[0]
        template = _NUMBER.sub("#", target)
        candidates = quantitative_bindings(evidence)
        return target in candidates and not any(
            other != target and _NUMBER.sub("#", other) == template
            for other in candidates
        )

    expected = directions(claim)
    if not expected:
        return True
    # A passage may report several trends. Check the words in order within
    # one clause so that a different metric cannot supply the direction.
    separator = re.compile(r"\s+(?:and|but|while|whereas)\s+", re.I)
    claim_parts = separator.split(claim)
    for sentence in _SENTENCE_BOUNDARY.split(evidence):
        clauses = separator.split(sentence)
        for start in range(len(clauses) - len(claim_parts) + 1):
            if all(_supports_clause(part, clauses[start + i]) for i, part in enumerate(claim_parts)):
                return True
    return False


def _supports_clause(claim: str, evidence: str) -> bool:
    if directions(claim) != directions(evidence):
        return False
    tokens = iter(re.findall(r"\w+", evidence.lower()))
    return all(word in tokens for word in re.findall(r"\w+", claim.lower()))
