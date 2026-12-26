"""Exact comparisons of complete, aligned quantitative statements."""

from __future__ import annotations

from fractions import Fraction
import re


_COUNT = r"\d{1,18}"
_VALUE = rf"{_COUNT}(?:\.{_COUNT})?"
_SHARES = {"half": Fraction(1, 2), "quarter": Fraction(1, 4),
           "one third": Fraction(1, 3), "two thirds": Fraction(2, 3),
           "three quarters": Fraction(3, 4)}
_SHARE = re.compile(
    rf"(?:(?:a |one )?(half|quarter)|((?:one|two)[ -]thirds?|three[ -]quarters)|"
    rf"({_VALUE})%|({_COUNT})/({_COUNT})) (?:of )?(.+)"
)
_POPULATION = rf"(?:the )?({_COUNT}) ([a-z][\w -]*?)"
_COPULA = r"(?:were|are|was|is)"
_RATE = re.compile(
    rf"([^,;]*? )?({_VALUE}) ([a-z][\w -]*?) (per|across) ({_COUNT}) ([a-z][\w -]*)"
    rf"(?:, or ({_VALUE}) per ({_COUNT}))?"
)
_ACTOR = r"((?:[a-z]+ ){1,3})"
_ACTION = r"(reject|approve|include|exclude|select|retain|remove|identify|detect|collect|evaluate|code)"


def _ratio(text: str) -> tuple[tuple[str, ...], Fraction, int | None] | None:
    """Keep explicit sample sizes separate from dimensionless proportions."""
    rate = _RATE.fullmatch(text)
    if rate and int(rate[5]):
        value = Fraction(rate[2]) / int(rate[5])
        if rate[7] and (not int(rate[8]) or Fraction(rate[7]) != value * int(rate[8])):
            return None
        sample = int(rate[5]) if rate[4] == "across" else None
        return ("rate", rate[1] or "", rate[3], rate[6]), value, sample

    share = _SHARE.fullmatch(text)
    if share:
        if share[3]:
            value = Fraction(share[3]) / 100
        elif share[4]:
            if not int(share[5]):
                return None
            value = Fraction(int(share[4]), int(share[5]))
        else:
            value = _SHARES.get((share[1] or share[2]).replace("-", " "))
            if value is None:
                return None
        return ("share", share[6]), value, None

    actor = None
    count = re.fullmatch(rf"({_COUNT}) (?:out )?of {_POPULATION} ({_COPULA} .+)", text)
    if count:
        part, total, group, result = count.groups()
    else:
        front = re.fullmatch(rf"of {_POPULATION}, ({_COUNT}) ({_COPULA} .+)", text)
        if front:
            total, group, part, result = front.groups()
        else:
            active = re.fullmatch(rf"of {_POPULATION}, {_ACTOR}{_ACTION} ({_COUNT})", text)
            direct = re.fullmatch(rf"{_ACTOR}{_ACTION} ({_COUNT}) (?:out )?of {_POPULATION}", text)
            if active:
                total, group, actor, verb, part = active.groups()
            elif direct:
                actor, verb, part, total, group = direct.groups()
            else:
                return None
            if re.search(r"\b(?:may|might|could|would|should|can|will|must|to|if|only|"
                         r"[a-z]+ly|perhaps|whether|or|and|each|every|some|few|all)\b", text):
                return None
            result = "were " + verb
    if not int(total) or int(part) > int(total):
        return None
    key = ("share", group + " " + result)
    return key + ((actor,) if actor else ()), Fraction(int(part), int(total)), int(total)


def _change(text: str) -> tuple[tuple[str, str, str], Fraction] | None:
    """Bind a signed change to both sides of its verb and its scale."""
    if len(re.findall(r"\b(?:increase|reduce|doubled|tripled|halved)\b", text)) != 1:
        return None
    factor = re.fullmatch(r"(.+?) (doubled|tripled|halved)( .+)?", text)
    if factor:
        percent = {"doubled": 100, "tripled": 200, "halved": -50}[factor[2]]
        return (factor[1], factor[3] or "", "%"), Fraction(percent)
    change = re.fullmatch(rf"(.+?) (increase|reduce)( .+)? by ({_VALUE})(%| percentage points?)", text)
    if not change:
        return None
    scale = "%" if change[5] == "%" else "points"
    value = Fraction(change[4])
    return (change[1], change[3] or "", scale), value if change[2] == "increase" else -value


def compare_measure(claim: str, evidence: str) -> bool | None:
    """Inputs are ordered normalized statements; None means not comparable."""
    expected = _ratio(claim)
    if expected:
        observed = _ratio(evidence)
        # Active evidence can establish an actor-free proportion, never the reverse.
        if not observed or expected[0] != observed[0][:len(expected[0])]:
            return None
        if expected[2] and expected[2] != observed[2]:
            return None
        return expected[1] == observed[1]

    change = _change(claim)
    if not change:
        return None
    key, amount = change
    reported = _change(evidence)
    if reported:
        return amount == reported[1] if key == reported[0] else None

    subject, target, scale = key
    endpoints = re.fullmatch(
        re.escape(subject) + r" (increase|reduce)" + re.escape(target)
        + rf" from ({_VALUE})(%|ms|days| [a-z]+)? to ({_VALUE})(%|ms|days| [a-z]+)?", evidence,
    )
    if not endpoints or endpoints[3] != endpoints[5]:
        return None
    start, end = Fraction(endpoints[2]), Fraction(endpoints[4])
    delta = end - start
    # An internally inconsistent direction cannot establish either verdict.
    if not start or (delta and (delta > 0) != (endpoints[1] == "increase")):
        return None
    if scale == "points":
        return delta == amount if endpoints[3] == "%" else None
    return delta * 100 == start * amount
