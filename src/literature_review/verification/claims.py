from __future__ import annotations

import re

from src.literature_review.citations import CITATION_PATTERN
from src.literature_review.profiles import ReviewProfile
from src.literature_review.verification.models import AtomicClaim, ClaimType


_CITATION = CITATION_PATTERN
_SENTENCE_BOUNDARY = re.compile(
    r"(?<=[.!?])(?<!\bet al\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bFig\.)(?<!\bvs\.)"
    r"\s+(?=[A-Z0-9`*])"
)
_VERBS = (
    r"show(?:s|ed|n)?|report(?:s|ed)?|introduce[sd]?|"
    r"proposes?|proposed|evaluates?|evaluated|improves?|improved|"
    r"reduces?|reduced|increases?|increased|decreases?|decreased|"
    r"demonstrates?|demonstrated|finds?|found|uses?|used|stores?|stored|"
    r"retrieve[sd]?|(?:out|under)?perform(?:s|ed)?|achieve[sd]?|"
    r"support(?:s|ed)?|maintain(?:s|ed)?|enable[sd]?|require[sd]?|"
    r"lower(?:s|ed)?|raise[sd]?|exceed(?:s|ed)?|match(?:es|ed)?|"
    r"reach(?:es|ed)?|preserve[sd]?|enhance[sd]?|provide[sd]?|"
    r"generate[sd]?|handle[sd]?|predict(?:s|ed)?|rose|fell"
)
_FACTUAL_CUES = re.compile(rf"\b(?:{_VERBS}|is|are|was|were|has|have|had)\b", re.I)
_AUX = (
    r"can|cannot|may|might|could|will|would|must|should|shall|"
    r"does|do|did|has|have|had|is|are|was|were|be|been|"
    r"(?:does|do|did|has|have|had|is|are|was|were|could|would|should|ca|wo)n['\u2019]t"
)
_MODIFIER = (
    r"not|never|only|also|even|often|sometimes|rarely|generally|consistently|significantly|"
    r"substantially|slightly|typically|potentially|always|necessarily|reliably|"
    r"fails? to|failed to|unlikely to|likely to|shown to|reported to|found to"
)
_PREDICATE = re.compile(
    rf"(?<![\w\[-])(?:(?:{_MODIFIER})\s+){{0,4}}(?P<verb>{_AUX}|{_VERBS})(?![\w\]-])",
    re.I,
)
_AUXILIARY = re.compile(_AUX, re.I)
_BASE_AUX = re.compile(
    r"\b(?:do|does|did|can|cannot|may|might|could|would|will|to|must|should)\b", re.I
)
_SHARED_PREFIX = re.compile(rf"(?:(?:{_AUX}|{_MODIFIER})\s+){{1,8}}", re.I)
_CONDITION = re.compile(r"^(?:when|if|unless|although|while|because|even if|provided that)\b", re.I)
_NESTED = re.compile(r"\b(?:that|which|who|whether|unless|when|if|not only)\b", re.I)
_TRAILING_CONDITION = re.compile(r"\b(?:unless|when|if|only (?:under|in|on|for))\b", re.I)
_SEPARATOR = re.compile(
    r"[()\[\]{}\"\u201c\u201d]|;\s*|,\s+(?:(?:and|but|whereas|while|or)\s+)?"
    r"|\s+(?:and|but|whereas|while|or)\s+",
    re.I,
)
_MAX_CLAUSES = 12
_MAX_BOUNDARIES = 64
_MAX_SENTENCE_LENGTH = 4096
_OPINION_CUES = re.compile(
    r"\b(?:we argue|we recommend|should|could|may be|in our view|future work)\b",
    re.IGNORECASE,
)
_TRANSITION_CUES = re.compile(
    r"^(?:however|therefore|moreover|in contrast|first|second|finally|in summary)\b",
    re.IGNORECASE,
)
_SCOPE_CUES = re.compile(
    r"\b(?:this (?:survey|review|section|project)|research question|"
    r"out of scope|does not claim|we (?:include|exclude|focus|limit))\b",
    re.IGNORECASE,
)


class ClaimExtractor:
    def extract(
        self,
        run_id: str,
        markdown: str,
        *,
        draft_version: int,
        review_profile: ReviewProfile | None = None,
    ) -> tuple[AtomicClaim, ...]:
        section = "Preamble"
        scope = review_profile.scope_lines if review_profile else frozenset()
        fence = ""
        claims: list[AtomicClaim] = []
        paragraphs: list[tuple[str, str]] = []
        buffer: list[str] = []

        def flush() -> None:
            paragraph = " ".join(part.strip() for part in buffer if part.strip())
            buffer.clear()
            if paragraph:
                paragraphs.append((section, paragraph))

        for raw_line in markdown.splitlines():
            line = raw_line.strip()
            if fence:
                if line.startswith(fence) and not line.strip(fence[0]):
                    fence = ""
                continue
            marker = re.match(r"`{3,}|~{3,}", line)
            if marker:
                flush()
                fence = marker.group()
                continue
            heading = re.match(r"^#{1,6}\s+(.+?)\s*$", line)
            if heading:
                flush()
                section = heading.group(1).strip()
                continue
            # Filter all bibliography formats before table and bullet handling.
            if section.casefold() == "references":
                continue
            if not line or line in scope:
                flush()
                continue
            if line.startswith("|") and line.endswith("|"):
                flush()
                if re.fullmatch(r"\|?[\s|:-]+\|?", line):
                    continue
                cells = [cell.strip() for cell in line.strip("|").split("|")]
                row = " ".join(cell for cell in cells if cell)
                if row:
                    paragraphs.append((section, row))
                continue
            if line.startswith(("- ", "* ")):
                flush()
                paragraphs.append((section, line[2:].strip()))
                continue
            buffer.append(line)
        flush()

        for paragraph_number, (paragraph_section, paragraph) in enumerate(paragraphs):
            for sentence_number, sentence in enumerate(_split_sentences(paragraph)):
                for clause_number, clause in enumerate(_split_atomic_clauses(sentence)):
                    citation_keys = tuple(dict.fromkeys(_CITATION.findall(clause)))
                    text = _strip_trailing_references(clause) if citation_keys else clause
                    claim_type = _classify(text, citation_keys)
                    requires_citation = claim_type in {
                        ClaimType.FACTUAL,
                        ClaimType.SYNTHESIS,
                    }
                    claims.append(
                        AtomicClaim.create(
                            run_id=run_id,
                            draft_version=draft_version,
                            text=text,
                            claim_type=claim_type,
                            citation_keys=citation_keys,
                            section=paragraph_section,
                            paragraph_index=paragraph_number,
                            sentence_index=sentence_number,
                            original_text=sentence,
                            clause_index=clause_number,
                            requires_citation=requires_citation,
                        )
                    )
        return tuple(claims)


def _split_sentences(paragraph: str) -> list[str]:
    return _SENTENCE_BOUNDARY.split(paragraph)


def _strip_trailing_references(clause: str) -> str:
    """Keep inline attribution, Markdown links, and citation-only subjects intact."""
    body = clause.rstrip(".!?")
    end = len(body)
    for match in reversed(list(_CITATION.finditer(body))):
        gap = body[match.end():end].strip(" \t,")
        if gap and not (end < len(body) and gap.lower() == "and"):
            break
        end = match.start()
    content = body[:end].rstrip(" \t,")
    return content + clause[len(body):] if content else clause


def _separators(sentence: str) -> list[re.Match[str]]:
    boundaries = []
    depth = 0
    quoted = False
    for match in _SEPARATOR.finditer(sentence):
        token = match[0]
        if token in '"\u201c\u201d':
            quoted = not quoted
        elif not quoted:
            if token in "([{":
                depth += 1
            elif token in ")]}":
                depth = max(0, depth - 1)
            elif not depth:
                boundaries.append(match)
                if len(boundaries) == _MAX_BOUNDARIES:
                    break
    return boundaries


def _shared_subject(left: str, predicate: re.Match[str], following: re.Match[str],
                    joiner: str) -> str:
    # Never move a reference from the original subject to a new claim.
    subject = _CITATION.sub("", left[:predicate.start()]).strip()
    if not subject or len(subject) > 180:
        return ""
    verb = following["verb"].lower()
    if _AUXILIARY.fullmatch(verb) and verb not in {"be", "been"}:
        return subject
    prefix = _SHARED_PREFIX.match(left, predicate.start())
    if prefix:
        # Contrast starts a new predicate, not a continuation of "never" or "not".
        if joiner in {"but", "whereas", "while", ";"}:
            modal = re.match(r"(?:may|might|can|could|would|will|should|must)\b", prefix[0], re.I)
            if modal and not verb.endswith(("s", "ed")):
                return subject + " " + modal[0]
            return subject
        # "did not improve ... but reduced ..." changes to a finite verb,
        # unlike "did not improve ... or reduce ...".
        if verb.endswith("s") and _AUXILIARY.fullmatch(predicate["verb"]):
            return subject
        if (
            _BASE_AUX.search(prefix[0]) and verb.endswith(("s", "ed"))
            and not re.search(r"\b(?:have|been|be)\b", prefix[0], re.I)
        ):
            return subject
        subject += " " + prefix[0].strip()
    return subject


def _split_atomic_clauses(sentence: str) -> list[str]:
    if len(sentence) > _MAX_SENTENCE_LENGTH:
        return [sentence]
    boundaries = _separators(sentence)
    clauses: list[str] = []
    start = 0
    prefix = ""
    for index, boundary in enumerate(boundaries):
        if len(clauses) == _MAX_CLAUSES - 1:
            break
        stop = boundaries[index + 1].start() if index + 1 < len(boundaries) else len(sentence)
        left = (prefix + sentence[start:boundary.start()]).strip()
        right = sentence[boundary.end():stop].strip()
        if not left or not right:
            continue
        joiner = boundary[0].strip().lstrip(",").strip().lower()
        # A fronted condition is part of the shared subject context, not a claim.
        offset = 0
        if _CONDITION.match(left):
            offset = left.find(",") + 1
            if not offset and joiner != ";":
                continue
        predicate = _PREDICATE.search(left, offset)
        following = _PREDICATE.search(right)
        next_prefix = ""
        # Preserve explicit contrasts even when the domain verbs are unfamiliar.
        independent = joiner == ";" or (
            joiner in {"whereas", "while", "but"}
            and _CITATION.search(left) is not None
            and _CITATION.search(right) is not None
        )
        if not independent:
            if not predicate or not following or not left[predicate.end():].strip():
                continue
            if _NESTED.search(left, offset):
                continue
            if not _CITATION.search(left) and _TRAILING_CONDITION.search(right):
                continue
            if joiner == "or" and not re.search(r"\b(?:not|never|cannot)\b", left, re.I):
                continue
            # Paired measurements with one reference need joint anchor checking.
            if (
                joiner == "and" and following.start() and not _CITATION.search(left)
                and re.search(r"\b\d", left) and re.search(r"\b\d", right)
            ):
                continue
        if predicate and following and following.start() == 0:
            subject = _shared_subject(left, predicate, following, joiner)
            if not subject and not independent:
                continue
            if subject:
                next_prefix = subject + " "
        clauses.append(left)
        prefix = next_prefix
        start = boundary.end()
    tail = (prefix + sentence[start:]).strip()
    if tail:
        clauses.append(tail)
    return clauses


def _classify(text: str, citation_keys: tuple[str, ...]) -> ClaimType:
    if len(citation_keys) > 1:
        return ClaimType.SYNTHESIS
    if citation_keys or _FACTUAL_CUES.search(text) or re.search(r"\b\d+(?:\.\d+)?%?\b", text):
        return ClaimType.FACTUAL
    if _SCOPE_CUES.search(text):
        return ClaimType.SCOPE
    if _OPINION_CUES.search(text):
        return ClaimType.OPINION
    if _TRANSITION_CUES.search(text) or len(text.split()) < 6:
        return ClaimType.TRANSITION
    return ClaimType.OPINION


__all__ = ["ClaimExtractor"]
