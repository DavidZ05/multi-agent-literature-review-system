"""Local English equivalences. Retrieval stems are not entailment rules.

Only whole ordered statements are compared after rewriting. This is not a
parser: ambiguous pronouns, implicit baselines, rounded conversions, compound
units and arbitrary nominalizations should be left for review.
"""

from __future__ import annotations

from decimal import Decimal, localcontext
import re

from src.literature_review.quantities import numbers


_UNITS = {
    "s": ("ms", 1000), "second": ("ms", 1000), "sec": ("ms", 1000),
    "ms": ("ms", 1), "millisecond": ("ms", 1), "microsecond": ("ms", "0.001"),
    "min": ("ms", 60000), "minute": ("ms", 60000), "hour": ("ms", 3600000),
    "KB": ("KB", 1), "MB": ("KB", 1000), "GB": ("KB", 1000000),
    "KiB": ("KiB", 1), "MiB": ("KiB", 1024), "GiB": ("KiB", 1048576),
    "day": ("days", 1), "week": ("days", 7),
}
_MEASUREMENT = re.compile(
    r"(?<![\w./+\-\u2212])([+\-\u2212]?(?:\d{1,24}(?:\.\d{1,24})?|\.\d{1,24}))\s*"
    r"((?:microsecond|millisecond|second|sec|minute|hour|day|week)s?|ms|s|min|[KMG]i?B)\b"
    r"(?!\s*(?:[/^]|\bper\b))"
)


def _convert(match: re.Match[str]) -> str:
    value, unit = match.groups()
    suffix, factor = _UNITS[unit if unit in _UNITS else unit[:-1]]
    with localcontext() as ctx:
        ctx.prec = 64
        result = Decimal(value.replace("\u2212", "-")) * Decimal(factor)
        if suffix == "ms" and result and result % 86400000 == 0:
            result, suffix = result / 86400000, "days"
        return format(result.normalize(), "f") + suffix


def units(text: str) -> str:
    text = re.sub(r"\b(?:a|an|one) (second|minute|hour|day|week) and a half\b",
                  r"1.5 \1", text, flags=re.I)
    text = re.sub(r"\bhalf (?:a |an |one )(second|minute|hour|day|week)\b",
                  r"0.5 \1", text, flags=re.I)
    text = re.sub(r"(?<=\d)\s*(?:percent\b|%)", "%", text, flags=re.I)
    return _MEASUREMENT.sub(_convert, text)


# Closed word families avoid suffix stripping on identifiers and antonyms.
_FAMILIES = (
    "use uses used using utilize utilizes utilized utilizing employ employs employed employing",
    "evaluate evaluates evaluated evaluating assess assesses assessed assessing",
    "propose proposes proposed proposing", "introduce introduces introduced introducing",
    "show shows showed shown demonstrate demonstrates demonstrated",
    "report reports reported reporting", "measure measures measured measuring",
    "achieve achieves achieved attain attains attained reach reaches reached",
    "reduce reduces reduced reducing lower lowers lowered lowering decrease decreases decreased decreasing "
    "fall falls fell fallen decline declines declined",
    "increase increases increased increasing raise raises raised raising rises rose risen rise",
    "improve improves improved improving enhance enhances enhanced enhancing boost boosts boosted",
    "outperform outperforms outperformed surpass surpasses surpassed",
    "cause causes caused causing", "require requires required need needs needed",
    "remove removes removed removing discard discards discarded delete deletes deleted",
    "retain retains retained keep keeps kept preserve preserves preserved",
    "select selects selected selecting choose chooses chose chosen",
    "collect collects collected collecting", "update updates updated updating",
    "supervise supervises supervised", "train trains trained", "predict predicts predicted",
    "retrieve retrieves retrieved retrieving", "store stores stored storing",
    "support supports supported", "record records recorded recording",
    "exclude excludes excluded", "include includes included", "reject rejects rejected",
    "identify identifies identified", "detect detects detected", "compute computes computed",
    "compare compares compared", "perform performs performed", "obtain obtains obtained",
    "see sees saw seen", "sort sorts sorted sorting",
    "resolve resolves resolved", "certify certifies certified", "code codes coded",
    "approve approves approved", "conduct conducts conducted", "assign assigns assigned",
    "count counts counted", "last lasts lasted",
)
_VERBS = {form: group.split()[0] for group in _FAMILIES for form in group.split()}
_NOUNS = """model method experiment trial sample result dataset participant subject
    reviewer author paper study document query entry task system network algorithm
    sentence passage token error cost score measurement benchmark patient user
    improvement reduction observation parameter feature example label""".split()
_PLURALS = {word[:-1] + "ies" if word.endswith("y") else word + "s": word for word in _NOUNS}
_LEXICAL = {
    **_VERBS, **_PLURALS, "reduction": "reduce", "reductions": "reduce",
    "improvement": "improve", "improvements": "improve", "evaluation": "evaluate",
    "assessment": "evaluate", "retrieval": "retrieve", "training": "train",
    "prediction": "predict", "detection": "detect", "selection": "select",
    "researchers": "team", "investigators": "team", "redundant": "duplicate",
    "entries": "record", "entry": "record", "weekly": "week",
    "hidden": "see", "withheld": "see",
    "each": "every", "doubled": "increase", "tripled": "increase", "halved": "reduce",
    "statistically": "statistical", "significance": "significant",
    "independently": "independent", "pair": "two", "stayed": "remained",
}


def stem(token: str) -> str:
    return _LEXICAL.get(token, token)


_WORD = re.compile(r"\b[a-z]+\b")
_FRONT = re.compile(r"^((?:on|in|under|at|with|during|for|among|when|if|across|after|before) [^,;]+), (.+)$")
_PASSIVE = re.compile(
    r"(.+?) (?:was|were|is|are|has been|have been) (not |never )?"
    r"(formally )?([a-z]+ed|chosen|kept|seen)( separately)? by "
    r"([a-z][\w-]*(?: [\w-]+)*?)( (?:by|to|from|on|in|under|at|during|with|for|when|if) .+)?"
)
_REPORT = re.compile(
    r"^(?:we|the authors|the study|the (?:randomized )?trial|the results|our results|results|experiments) "
    r"(?:found|showed|show|demonstrated|confirmed|established|indicate|reported|revealed) (?:that )?"
)


def statement(text: str) -> str:
    """Preserve the full predicate, argument order, signs, bounds and conditions."""
    text = " ".join(units(text).rstrip(" .;").split())
    text = re.sub(r"^\.(?=\d)", "0.", text)
    # Compound rates bypass unit conversion; keep MB/s distinct from Mb/s.
    text = re.sub(r"(?<=\d)\s*((?:[kKMGTPEZYRQ]i?)?B)(ps)?\b", r" \1_bytes\2", text)
    text = text.casefold()
    text = _REPORT.sub("", text)
    text = _FRONT.sub(r"\2 \1", text)
    text = re.sub(r"\b(?:did|does|do)n['\u2019]t\b|\b(?:did|does|do) not\b", "not", text)
    text = re.sub(r"\b(was|were|is|are)n['\u2019]t\b", r"\1 not", text)
    text = re.sub(r"\b(?:was|were|is|are) statistically significant\b",
                  "reached statistical significance", text)
    text = re.sub(r"\beach (?!other\b)", "every ", text)
    text = re.sub(r"\bran for (?=\d+(?:\.\d+)?(?:ms|days)\b)", "lasted ", text)
    text = re.sub(r"\b(?:compared (?:to|with)|relative to)\b", "relative to", text)
    text = re.sub(r"\b(?:resulted in|leads? to|led to)\b", "caused", text)
    text = re.sub(r"\b(?:data sets?)\b", lambda m: m[0].replace(" ", ""), text)
    text = re.sub(r"\b(?:every (?:seven days|7days|week)|weekly)\b", "weekly", text)
    text = re.sub(r"\b(?:every (?:day|1days)|daily)\b", "daily", text)
    text = re.sub(r"\bthe ", "", text)
    text = re.sub(r"\b(?:was|were|is|are) (reduced|decreased|increased|improved) "
                  r"(?=(?:by|to|from) [+\-\d])", r"\1 ", text)
    text = re.sub(r"\b(?:caused|showed|show|produced) (?:a |an )?"
                  r"(reduction|decrease|increase|improvement) in ",
                  lambda m: {"reduction": "reduce", "improvement": "improve"}.get(m[1], m[1]) + " ", text)
    text = re.sub(r"^([\w -]+) determined sort order of ([\w -]+)$",
                  r"\2 were sorted by \1", text)
    text = re.sub(r"^(?:researchers|investigators|research team)\b", "team", text)
    text = re.sub(r"\b(?:redundant|duplicate) (?:entries|records)\b", "duplicate records", text)
    passive = _PASSIVE.fullmatch(text)
    if passive and passive[4] in _VERBS and not re.search(r"\b(and|or|but|while|which|that)\b", text):
        target, negation, modifier, verb, manner, actor, tail = passive.groups()
        actor = re.sub(r"^a pair of ([a-z]+s) working independently$", r"two independent \1", actor)
        text = f"{actor} {negation or ''}{modifier or ''}{verb} {target}{manner or ''}{tail or ''}"
    return _WORD.sub(lambda m: _VERBS.get(m[0], m[0]), text)


def equivalent(claim: str, evidence: str) -> bool:
    """Directional entailments: an omitted actor is never supplied by the claim."""
    expected, observed = statement(claim), statement(evidence)
    if expected == observed:
        return True
    if not (_NONASSERTION.search(observed) or re.search(
            r"\b(?:not|no|never|only|without|except|unless|if|when|may|might|could|some|subset)\b", observed)):
        if (observed.replace(" formally ", " ").removesuffix(" separately") == expected
                and re.search(r"\b(?:was|were|is|are) (?:formally )?\w+ed (?:separately )?by ", evidence, re.I)):
            return True
        if re.search(r"\b(?:was|were|is|are) \w+ed by ", claim, re.I) and re.fullmatch(
                re.escape(expected) + r" under [\w -]+ (?:rules|regulations|guidelines)", observed):
            return True
        population = re.search(r"\bin (\w+) [a-z]+s$", expected)
        if population and numbers(population[1]) and re.fullmatch(
                re.escape(expected) + r" from [a-z -]+", observed) and numbers(expected) == numbers(observed):
            return True
    if re.match(r"^team (?:remove|select|exclude|retain) ", expected):
        return re.sub(r" from (?:their|our) (?:collection|dataset|corpus)$", "", observed) == expected
    periodic = re.fullmatch(r"([\w -]+) received (weekly|daily) update", expected)
    if periodic:
        target, interval = periodic.groups()
        return bool(re.fullmatch(r"[\w-]+ update " + re.escape(target) + " " + interval, observed))
    return False


_NONASSERTION = re.compile(
    r"\b(?:whether|assume[sd]?|suppose[sd]?|hypothesiz(?:e[sd]?|ing)|hypothesis|"
    r"speculate[sd]?|suggest(?:s|ed)?|plan(?:s|ned)?|hope[sd]?|expect(?:s|ed)?|"
    r"unclear|unknown|unconfirmed|disputed|would|should|unless|except|hardly|barely|"
    r"approximately|roughly|nearly|almost|about|less than|more than|at most|at least)\b"
)


def contains_statement(claim: str, evidence: str) -> bool:
    """Extra context may surround a fact, but cannot supply scattered arguments."""
    evidence = re.sub(r"^(?:results|findings|discussion)[ \t]*\n", "", evidence, flags=re.I)
    expected, observed = statement(claim), statement(evidence)
    if _NONASSERTION.search(observed):
        return False
    # A trailing type label can describe a named method. Only strip it
    # after the full subject, immediately before a trend predicate.
    trend = r"(?:improve|reduce|increase|outperform)"
    subject = re.match(r"^(.+?) " + trend + r" ", expected)
    if subject:
        observed = re.sub(r"^" + re.escape(subject[1]) + r" (?:method|approach) (?=" + trend + r" )",
                          lambda _: subject[1] + " ", observed)
    if re.match(r"(?:(?:during|in|for|at|on) [\w -]+? |.+? (?:and|but) )?"
                + re.escape(expected) + r"(?![\w-])", observed):
        return True
    parts = re.split(r" (?:and|but) ", observed)
    if len(parts) != 2 or re.search(r"\b(?:although|whereas|while|which|who|because)\b", observed):
        return False
    pivot = next((m for m in _WORD.finditer(parts[0]) if m[0] in _VERBS), None)
    if not pivot or not pivot.start() or not parts[1] or parts[1].split()[0] not in _VERBS:
        return False
    second = parts[0][:pivot.start()] + parts[1]
    return second == expected or second.startswith(expected + " across ")


_SETUP = re.compile(
    r"(?:we (?:evaluated|tested|assessed) (?P<object>[\w -]+?)|"
    r"(?P<subject>[\w -]+?) (?:was|is) (?:evaluated|tested|assessed))"
    r"(?P<condition> (?:on|in|under|with|at) [\w% -]+)?\.", re.I,
)
_LINK = re.compile(r"(?:it|this (?:model|method|system|approach)) "
                   r"((?:improved|reduced|increased|decreased|achieved|reached|outperformed|"
                   r"enhanced|attained|lowered|raised|used|required) .+)", re.I)
_AMBIGUOUS = re.compile(
    r"\b(?:and|or|but|not|no|only|never|without|except|unless|if|when|while|versus|vs|"
    r"than|against|which|that|compared|could|may|might|another|also)\b", re.I,
)


def linked(first: str, second: str) -> str | None:
    """Resolve one adjacent evaluation subject or an explicit delta anaphor."""
    if len(first) > 300 or len(second) > 300 or _AMBIGUOUS.search(first + " " + second):
        return None
    setup, result = _SETUP.fullmatch(first), _LINK.fullmatch(second)
    if setup and result:
        subject = setup["object"] or setup["subject"]
        if len(subject.split()) <= 6 and not re.search(r"\b(?:by|for|of|with|on|in|at)\b", subject, re.I):
            return subject + " " + result[1].rstrip(".") + (setup["condition"] or "")
    delta = re.fullmatch(r"(?:this|the) (reduction|increase|decrease|improvement) "
                         r"(?:was|amounted to) (\d+(?:\.\d+)?\s*(?:%|percent|ms|s|seconds?)?)\.", second, re.I)
    if delta and re.fullmatch(r"[\w -]+ (?:reduced|increased|decreased|improved) [\w -]+\.", first, re.I):
        verb = {"reduction": "reduced", "increase": "increased", "decrease": "decreased",
                "improvement": "improved"}[delta[1].casefold()]
        if f" {verb} " in first.casefold():
            return first[:-1] + " by " + delta[2]
    return None


def concealed(claim: str, evidence: str) -> bool:
    """A universal withholding statement entails a negative visibility claim."""
    match = re.fullmatch(r"no (\w+) see ([\w -]+)", statement(claim))
    if not match:
        return False
    person, item = map(re.escape, match.groups())
    return bool(re.fullmatch(item + r" (?:was|were) (?:hidden|withheld) from every " + person,
                             statement(evidence)))
