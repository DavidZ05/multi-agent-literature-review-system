"""Conservative local checks. Never splice metrics or quantities across passages."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
import re

from src.literature_review.quantities import (
    _NUMBER, directions, numbers, quantitative_bindings, supports_anchors,
)
from .claims import _split_atomic_clauses
from .measures import compare_measure
from .models import VerificationStatus as Status
from .normalization import _NONASSERTION, concealed, contains_statement, equivalent, linked, statement, units
from .retrieval import RetrievalHit, _terms


@dataclass(frozen=True)
class Assessment:
    status: Status
    reason: str
    confidence: float


_NEGATIVE = re.compile(
    r"\b(?:not(?! only)|no|never|without|fail(?:s|ed)? to|cannot|neither)\b|n['\u2019]t\b", re.I,
)
_BROAD = re.compile(r"\b(?:all|every|always|universally|unconditionally|both)\b", re.I)
_LIMITED = re.compile(r"\b(?:only|some|subset|limited to|restricted to|may|might|could|"
                      r"possibly|potentially|rarely|sometimes|unlikely|if|when|unless|under)\b", re.I)
_SENTENCE = re.compile(r"(?<=[.!?;])(?<!\bet al\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bFig\.)(?<!\bvs\.)\s+", re.I)
_CAUSAL = re.compile(
    r"\b(?:caus(?:e[sd]?|ing|al(?:ly)?)|(?:leads?|led|leading) to|result(?:s|ed|ing)? (?:in|from)|"
    r"due to|because|induce[sd]?|trigger(?:s|ed|ing)?|brought about|attributable to)\b", re.I,
)
_CAUSE_VERB = re.compile(r"\bcaus(?:e[sd]?|ing)\b")
_ORDER = re.compile(
    r"\b(?:(?P<before>before|prior to|earlier than|precede[sd]?)|"
    r"after|subsequent to|later than|follow(?:s|ed|ing)?)\b", re.I,
)
_FUNCTION = set("a an the by of as in at for on with from to and or both only can could may might "
                "was were is are be been has have had did does do not that".split())
_WORD = re.compile(r"\b\w+\b")


def _content(text: str) -> set[str]:
    return set(_WORD.findall(text.casefold())) - _FUNCTION


def _events(text: str) -> tuple[set[str], set[str]] | None:
    match = _ORDER.search(text)
    if not match:
        return None
    left, right = text[:match.start()], text[match.end():]
    if not left.strip() and "," in right:
        right, left = right.split(",", 1)
    first, second = _content(left), _content(right)
    if first and second:
        before = bool(match["before"])
        if match[0].casefold() in {"followed", "preceded"} and re.match(r"\s+by\b", right, re.I):
            before = not before
        return (first, second) if before else (second, first)
    return None


def _roles(text: str, pivot: re.Match[str]) -> tuple[set[str], set[str], bool]:
    before, after = text[:pivot.start()], text[pivot.end():]
    # A passive moves the actor after "by", including reduced relative clauses.
    passive = bool(re.match(r"\s+by\b", after, re.I) and (
        pivot[0].endswith("ed") or re.search(r"\b(?:was|were|is|are|be|been)\s+$", before)
    ))
    if passive:
        return _content(after), _content(before), True
    return _content(before), _content(after), False


def _relation_guard(claim: str, sentence: str) -> Assessment | None:
    expected = _events(claim)
    if expected:
        observed = _events(sentence)
        if observed:
            a, b = expected
            x, y = observed
            if (a - x) & y and (b - y) & x:
                return Assessment(Status.CONTRADICTED, "The event order is reversed.", 0.85)
            if a & x and b & y:
                return None
        return Assessment(Status.PARTIALLY_SUPPORTED, "The event order is not established.", 0.75)

    # Require two distinct participants on opposite sides of a shared predicate.
    # Repeated predicates have ambiguous bindings; do not infer a reversal.
    # Use the participle as the common pivot so "caused by" retains its voice.
    claim = _CAUSE_VERB.sub("caused", claim.casefold())
    sentence = _CAUSE_VERB.sub("caused", sentence.casefold())
    counts = Counter(_WORD.findall(sentence))
    pivots = {m[0]: m for m in _WORD.finditer(sentence) if counts[m[0]] == 1}
    claim_counts = Counter(_WORD.findall(claim))
    for match in _WORD.finditer(claim):
        word = match[0]
        if word in _FUNCTION or word not in pivots or claim_counts[word] != 1:
            continue
        actor, target, passive = _roles(claim, match)
        if not actor or not target:
            continue
        other, obj, other_passive = _roles(sentence, pivots[word])
        if (actor - other) & obj and (target - obj) & other:
            return Assessment(Status.CONTRADICTED, "The participants' roles are reversed.", 0.8)
        if passive != other_passive and target & obj and not actor & other:
            return Assessment(Status.PARTIALLY_SUPPORTED, "The actor is not established.", 0.75)
    return None


def _polarity_clause(claim: str, sentence: str) -> str | None:
    """Keep a negated predicate and its object together across coordination."""
    if not _NEGATIVE.search(sentence):
        return sentence
    clauses = _split_atomic_clauses(sentence)
    if len(clauses) == 1:
        return sentence
    terms = _content(_NEGATIVE.sub(" ", claim))
    matches = []
    for clause in clauses:
        words = _content(clause)
        # "did not use" and "used" differ in polarity, not in predicate.
        if all(any(term + ending in words for ending in ("", "s", "d", "ed"))
               for term in terms):
            matches.append(clause)
    if len(matches) != 1:
        return None
    # Without a contrast, the first negation may govern both predicates.
    if (matches[0] != clauses[0] and _NEGATIVE.search(clauses[0])
            and not _NEGATIVE.search(matches[0])
            and not re.search(r"\b(?:but|whereas|while)\b", sentence, re.I)):
        return None
    return matches[0]


def _missing_qualification(claim: str, sentence: str) -> bool:
    words = set(_WORD.findall(sentence.casefold()))
    # Protect named modifiers and coordinated lists without a language or domain dictionary.
    for match in _WORD.finditer(claim):
        term = match[0].casefold()
        if term in words:
            continue
        if ((match.start() and match[0].istitle() and term not in _FUNCTION)
                or term.endswith("ly") or term in {"exclusive", "significant", "universal"}):
            return True
    for match in re.finditer(r"\b(?:by|from|among|across|under|with|in|for|through|during|"
                             r"relative to|compared (?:with|to))\b([^,;.!?]+)", claim, re.I):
        if _content(match[1]) - words:
            return True
    return any(_content(m[0]) - words for m in re.finditer(
        r"\b\w+(?:,\s*\w+)*,?\s+(?:and|as well as)\s+(?:the\s+)?\w+", claim, re.I
    ))


def _local_anchors(claim: str, sentence: str) -> bool:
    if supports_anchors(claim, sentence):
        return True
    if numbers(claim) or len(directions(claim)) != 1 or len(directions(sentence)) < 2:
        return False
    # Only carry a shared subject into a direction-led conjunct. An intervening
    # subject, polarity change or metric cannot supply the missing anchor.
    if re.search(r"\b(?:while|whereas|although|when|which|who|because)\b", sentence, re.I):
        return False
    parts = re.split(r"\s+(?:and|but)\s+", sentence, flags=re.I)
    first = next((m for m in _WORD.finditer(parts[0]) if directions(m[0])), None)
    if not first or len(directions(parts[0])) != 1 or _NEGATIVE.search(parts[0]):
        return False
    subject = parts[0][:first.start()]
    for part in parts[1:]:
        verb = _WORD.match(part)
        if not verb or not directions(verb[0]) or len(directions(part)) != 1:
            break
        if supports_anchors(claim, subject + part):
            return True
    return False


_MEASURE = re.compile(
    r"(?<![\w.])(?:(at least|fewer than|less than|at most|more than|greater than)\s+)?"
    r"([+\-\u2212]?(?:\d+(?:\.\d+)?|\.\d+))(%|ms|s|days|kb|mb|gb|kib)?(?!\w)"
)
_BOUNDS = {"at least": ">=", "fewer than": "<", "less than": "<", "at most": "<=",
           "more than": ">", "greater than": ">"}


def _numeric_conflict(claim: str, sentence: str) -> bool:
    # Compare aligned slots only. A different metric, population or missing
    # unit is incomplete evidence, not proof of a conflicting measurement.
    expected, observed = quantitative_bindings(claim), quantitative_bindings(sentence)
    if len(expected) != 1 or len(observed) != 1:
        return False
    a, b = expected[0].casefold(), observed[0].casefold()
    # A relative percent is not an absolute delta. Only compare when both
    # endpoints are stated for the very same change.
    change = re.fullmatch(r"(.+) by (\d+(?:\.\d+)?) percentage points?", a)
    if change and len(directions(a)) == len(directions(b)) == 1:
        endpoints = re.fullmatch(
            re.escape(change[1]) + r"(?: by \d+(?:\.\d+)?%(?: relative to [\w ]+)?,?)?"
            r" from (\d+(?:\.\d+)?)% to (\d+(?:\.\d+)?)%", b,
        )
        if endpoints:
            return abs(Decimal(endpoints[2]) - Decimal(endpoints[1])) != Decimal(change[2])
    if _MEASURE.sub("#", a) != _MEASURE.sub("#", b):
        return False
    for left, right in zip(_MEASURE.finditer(a), _MEASURE.finditer(b)):
        x, y = (Decimal(m[2].replace("\u2212", "-")) for m in (left, right))
        if left[3] != right[3]:
            units = {left[3], right[3]}
            if (not left[1] and not right[1] and x == y != 0
                    and (units <= {"ms", "s"} or units <= {"kb", "mb", "gb"})):
                return True
            continue
        if not left[1] and not right[1]:
            if x != y:
                return True
        elif x == y and {_BOUNDS.get(left[1]), _BOUNDS.get(right[1])} in (
                {">=", "<"}, {"<=", ">"}):
            return True
    return False


_OPPOSITES = (
    re.compile(r"\b(retained|kept|preserved)\b|\b(removed|discarded|deleted)\b", re.I),
    re.compile(r"\b(included|accepted|allowed)\b|\b(excluded|rejected|forbidden)\b", re.I),
    re.compile(r"\b(more|greater)\b|\b(less|fewer)\b", re.I),
)


def opposite(a: str, b: str) -> bool:
    if bool(_NEGATIVE.search(a)) != bool(_NEGATIVE.search(b)):
        return True
    before, after = directions(a), directions(b)
    if len(before) == len(after) == 1 and before != after:
        return True
    for pattern in _OPPOSITES:
        left, right = list(pattern.finditer(a)), list(pattern.finditer(b))
        if len(left) == len(right) == 1 and left[0].lastindex != right[0].lastindex:
            # Require the surrounding terms to match, not just an antonym
            # somewhere else in the same sentence.
            if _content(pattern.sub("", a)) <= _content(pattern.sub("", b)):
                return True
    return False


def assess_passage(claim: str, passage: str, coverage: float,
                   supported: float, partial: float) -> Assessment:
    passage = passage.strip()
    sentences = _SENTENCE.split(passage)
    if len(sentences) == 1:
        return _assess_sentence(claim, passage, coverage, supported, partial)
    terms = set(_terms(claim))
    checks = []
    resolved_sentences = []
    boundaries = iter(_SENTENCE.finditer(passage))
    for index, sentence in enumerate(sentences):
        local = len(terms.intersection(_terms(sentence))) / max(1, len(terms))
        checks.append(_assess_sentence(claim, sentence, min(coverage, local), supported, partial))
        if index and not re.search(r"\n\s*\n", next(boundaries)[0]):
            resolved = linked(sentences[index - 1], sentence)
            if resolved:
                resolved_sentences.append(resolved)
                if equivalent(claim, resolved):
                    checks.append(_assess_sentence(claim, resolved, coverage, supported, partial))
    passed = [check for check in checks if check.status == Status.SUPPORTED]
    if passed and (any(check.status in {Status.CONTRADICTED, Status.UNCERTAIN} for check in checks)
                   or (numbers(claim) and _competing_quantity(claim, sentences + resolved_sentences))):
        return Assessment(Status.UNCERTAIN, "Sentences give competing evidence.", 0.5)
    if passed:
        return max(passed, key=lambda check: check.confidence)
    for status in (Status.CONTRADICTED, Status.PARTIALLY_SUPPORTED):
        for check in checks:
            if check.status == status:
                return check
    return checks[0]


def _competing_quantity(claim: str, sentences: list[str]) -> bool:
    # Compare whole normalized templates, including conditions, not a union of values.
    def template(text: str) -> str:
        return _NUMBER.sub("#", statement(text))

    target = template(claim)
    return any(numbers(s) and not equivalent(claim, s) and (
        template(s) == target or _numeric_conflict(claim, s)
    ) for s in sentences)


def _assess_sentence(claim: str, passage: str, coverage: float,
                     supported: float, partial: float) -> Assessment:
    if coverage < partial:
        return Assessment(Status.NOT_FOUND, "Insufficient material-term coverage.", 0.8)
    local = _polarity_clause(claim, passage)
    if local is None:
        return Assessment(Status.UNCERTAIN, "The scope of negation is ambiguous.", 0.5)
    passage = local
    if coverage >= supported and claim.lstrip().casefold().startswith("no ") and concealed(claim, passage):
        return Assessment(Status.SUPPORTED, "Universal concealment establishes non-visibility.", 0.85)
    if _CAUSAL.search(claim) and not _CAUSAL.search(passage):
        return Assessment(Status.PARTIALLY_SUPPORTED, "The causal relationship is not established.", 0.8)
    if opposite(claim, passage):
        if (bool(_NEGATIVE.search(claim)) != bool(_NEGATIVE.search(passage))
                and len(_content(statement(_NEGATIVE.sub(" ", claim))) - _content(statement(passage))) > 1
                and not equivalent(_NEGATIVE.sub(" ", claim), _NEGATIVE.sub(" ", passage))):
            return Assessment(Status.PARTIALLY_SUPPORTED, "Negation may concern another predicate.", 0.7)
        return Assessment(Status.CONTRADICTED, "Possible opposite polarity or direction.", 0.85)
    expected, observed = statement(claim), statement(passage)
    if expected != observed and re.search(r"\b(?:or|either)\b(?! \d+ per \d+)", observed):
        return Assessment(Status.PARTIALLY_SUPPORTED, "The source presents alternatives.", 0.8)
    comparison = compare_measure(expected, observed)
    if (comparison is not None and not _NEGATIVE.search(claim + " " + passage)
            and not _NONASSERTION.search(observed)):
        if comparison:
            return Assessment(Status.SUPPORTED, "The aligned measurements agree exactly.", 0.9)
        return Assessment(Status.CONTRADICTED, "The aligned measurements disagree.", 0.9)
    if numbers(claim) and (_numeric_conflict(claim, passage)
                           or _numeric_conflict(units(claim), units(passage))):
        return Assessment(Status.CONTRADICTED, "Conflicting quantities for the same statement.", 0.9)
    if expected != observed and _NONASSERTION.search(observed) and not _NONASSERTION.search(expected):
        return Assessment(Status.PARTIALLY_SUPPORTED, "The observation or its exact scope is not established.", 0.8)
    # A conversion is accepted only with full retrieval coverage. A partial hit
    # cannot use arithmetic to fill in a missing actor, metric or condition.
    conversion = numbers(claim) != numbers(passage) and bool(numbers(claim))
    if (coverage >= supported and (not conversion or coverage == 1)
            and equivalent(claim, passage)):
        return Assessment(Status.SUPPORTED, "The normalized statement and its anchors match.", 0.9)
    relation = _relation_guard(claim, passage)
    if relation:
        return relation
    if coverage < supported:
        return Assessment(Status.PARTIALLY_SUPPORTED, "Only some material terms are covered.", 0.7)
    if (not numbers(claim) and not directions(claim) and not _events(claim)
            and not contains_statement(claim, passage)):
        relation = _relation_guard(statement(claim), statement(passage))
        if relation:
            return relation
        return Assessment(Status.PARTIALLY_SUPPORTED, "The ordered statement is not established.", 0.75)
    if directions(claim) and not numbers(claim) and not _events(claim):
        if not contains_statement(claim, re.sub(r"\boverall\b", "", passage, flags=re.I)):
            return Assessment(Status.PARTIALLY_SUPPORTED, "The trend is not tied to the claimed subject.", 0.8)
    if not _local_anchors(claim, passage):
        return Assessment(Status.PARTIALLY_SUPPORTED,
                          "The numbers, units, direction and metric are not jointly established.", 0.85)
    if ((_BROAD.search(claim) and not _BROAD.search(passage))
            or (_LIMITED.search(passage) and not _LIMITED.search(claim))
            or (not numbers(claim) and _missing_qualification(claim, passage))):
        return Assessment(Status.PARTIALLY_SUPPORTED, "Check the population, scope and qualifications.", 0.8)
    return Assessment(Status.SUPPORTED, "Material terms and protected anchors match.", min(0.95, 0.55 + coverage / 2))


def assess_passages(claim: str, hits: tuple[RetrievalHit, ...],
                    supported: float, partial: float) -> tuple[Assessment, list[dict]]:
    checks = [assess_passage(claim, hit.chunk.text, hit.claim_coverage, supported, partial)
              for hit in hits]
    audit = [{"chunk_id": hit.chunk.chunk_id, "status": check.status.value,
              "coverage": hit.claim_coverage, "reason": check.reason}
             for hit, check in zip(hits, checks, strict=True)]
    passed = [check for check in checks if check.status == Status.SUPPORTED]
    if passed:
        quantitative = bool(numbers(claim))
        for hit, check in zip(hits, checks, strict=True):
            if check.status == Status.SUPPORTED:
                continue
            text = hit.chunk.text.strip()
            # Replacing a value or direction can itself lower coverage. The
            # support threshold must not discard an explicit counterexample.
            if (check.status in (Status.CONTRADICTED, Status.UNCERTAIN)
                    or (quantitative and _competing_quantity(claim, _SENTENCE.split(text)))
                    or (quantitative and hit.claim_coverage >= supported and numbers(text)
                        and not supports_anchors(claim, text) and not equivalent(claim, text))):
                return Assessment(Status.UNCERTAIN, "Passages give competing evidence; inspect the conditions.", 0.5), audit
        return max(passed, key=lambda check: check.confidence), audit
    for status in (Status.CONTRADICTED, Status.UNCERTAIN, Status.PARTIALLY_SUPPORTED):
        for check in checks:
            if check.status == status:
                return check, audit
    return checks[0], audit
