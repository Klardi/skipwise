"""The rule-based analysts: what each AI analyst falls back to (D20).

Each function answers the same question as its AI analyst, with no network: they are the
floor the panel always stands on, and the baseline the reviewer compares the AI with.
"""

import re
from collections.abc import Iterator, Mapping, Sequence

from skipwise.agent.findings import (
    Carry,
    Evidenced,
    Milestone,
    Priority,
    Seniority,
    Strategy,
    Strength,
    TransferView,
    Understanding,
)
from skipwise.domain.gaps import GapAnalysis, join_names
from skipwise.domain.goals import DEFAULT_TARGET, Goal, GoalCatalog, GoalKind
from skipwise.domain.levels import SkillLevel
from skipwise.domain.path import PathStep
from skipwise.domain.skills import SkillGraph, SkillId
from skipwise.domain.transfer import TransferPairs, TransferVia

NICE_WORDS = re.compile(
    r"nice[ -]to[ -]have|\bbonus\b|\ba plus\b|\bpreferred\b|\boptional\b|\bideally\b", re.I
)
NEGATION = re.compile(r"\b(?:no|not|without|never|don't|avoid)\b(?:\W+\w+){0,2}\W*$", re.I)
LEAVING = re.compile(
    r"\b(?:from|leaving|away from|off)\s+(?P<old>[^.,;\n]{1,40}?)\s+(?:to|into|towards)\b", re.I
)
SENIORITY: tuple[tuple[re.Pattern[str], Seniority], ...] = (
    (re.compile(r"\b(?:lead|principal|staff|head of|architect)\b", re.I), Seniority.LEAD),
    (re.compile(r"\b(?:senior|sr\.?)\s", re.I), Seniority.SENIOR),
    (re.compile(r"\b(?:junior|jr\.?|entry[- ]level|graduate)\b", re.I), Seniority.JUNIOR),
    (re.compile(r"\b(?:mid[- ]level|intermediate|medior)\b", re.I), Seniority.MID),
)
YEARS = re.compile(r"\b(\d{1,2})\+?\s*(?:years|yrs)\b", re.I)
SENIOR_YEARS, MID_YEARS = 6, 3
EVIDENCE_LIMIT = 160
LONG_STEP_SHARE = 0.3
MAX_RISKS = 3


def sentences(text: str) -> Iterator[tuple[str, bool]]:
    """Each sentence of the text, and whether it sits under a "nice to have" heading."""
    in_nice_section = False
    for line in text.splitlines():
        stripped = line.strip(" \t-*•")
        if not stripped:
            in_nice_section = False
            continue
        bullet = line.lstrip()[:1] in {"-", "*", "•"}
        is_heading = stripped.endswith(":") or (not bullet and len(stripped) < 30)  # noqa: PLR2004
        if is_heading:
            in_nice_section = bool(NICE_WORDS.search(stripped))
        for part in re.split(r"(?<=[.!?;])\s+", stripped):
            if part:
                yield part, in_nice_section


def read_seniority(text: str) -> Seniority:
    for pattern, seniority in SENIORITY:
        if pattern.search(text):
            return seniority
    years = [int(y) for y in YEARS.findall(text)]
    if years and max(years) >= SENIOR_YEARS:
        return Seniority.SENIOR
    if years and max(years) >= MID_YEARS:
        return Seniority.MID
    return Seniority.UNSTATED


def target_for(kind: GoalKind, seniority: Seniority, priority: Priority) -> int:
    """The kind's default target, moved by seniority for a role, one lower when optional."""
    level = int(DEFAULT_TARGET[kind])
    if kind is GoalKind.ROLE and seniority in {Seniority.SENIOR, Seniority.LEAD}:
        level = SkillLevel.STRONG
    elif kind is GoalKind.ROLE and seniority is Seniority.JUNIOR:
        level = SkillLevel.BEGINNER
    if priority is Priority.NICE:
        level -= 1
    return max(SkillLevel.AWARE, level)


EVERYDAY_WORDS = frozenset({"Design", "Mobile", "Bootstrap", "Oracle"})
"""Skill names that are also everyday words: they count only when capitalised as here."""


type Phrase = tuple[re.Pattern[str], SkillId]

MID_SENTENCE = r"(?<=[\w,;:)]\s)"
"""Only after a word and a space: "Make sure..." opening a sentence is not the tool Make."""


def _pattern(phrase: str, *, any_case: bool, mid_sentence: bool = False) -> re.Pattern[str]:
    start = MID_SENTENCE if mid_sentence else ""
    flags = re.IGNORECASE if any_case else 0
    return re.compile(rf"{start}(?<![\w.]){re.escape(phrase)}(?!\w)", flags)


def phrases(
    graph: SkillGraph, aliases: Mapping[str, SkillId], *, prose: bool = True
) -> list[Phrase]:
    """A pattern for every name and alias to look for, longest first.

    Skill names match in any case, except everyday words ("design the API" is not Design).
    Names that are ordinary English (Make, Unity, Swift) must also be capitalised and not
    open a sentence (in `prose`; a list of skills has no sentences). Aliases are
    case-sensitive, so "Go" counts and "go" does not.
    Categories are never looked for: nobody learns "Backend Development" as one step.
    """
    skills = [s for s in graph if not s.is_category]
    learnable = {s.id for s in skills}
    found = [
        (
            s.name,
            _pattern(
                s.name,
                any_case=not (s.name in EVERYDAY_WORDS or s.ordinary_word),
                mid_sentence=prose and s.ordinary_word,
            ),
            s.id,
        )
        for s in skills
    ] + [
        (alias, _pattern(alias, any_case=False), skill_id)
        for alias, skill_id in aliases.items()
        if skill_id in learnable
    ]
    found.sort(key=lambda p: len(p[0]), reverse=True)
    return [(pattern, skill_id) for _, pattern, skill_id in found]


def _mentions(sentence: str, wanted: list[Phrase]) -> Iterator[tuple[SkillId, int]]:
    """Skills named in a sentence, with where each is named; longer names win overlaps."""
    taken: list[tuple[int, int]] = []
    seen: set[SkillId] = set()
    for pattern, skill_id in wanted:
        for match in pattern.finditer(sentence):
            span = match.span()
            if any(span[0] < end and start < span[1] for start, end in taken):
                continue
            taken.append(span)
            if skill_id not in seen:
                seen.add(skill_id)
                yield skill_id, span[0]


def skills_named(
    text: str, graph: SkillGraph, aliases: Mapping[str, SkillId]
) -> tuple[SkillId, ...]:
    """Every learnable skill a list like "PHP, Swift, Unity" names, in order."""
    found = sorted(_mentions(text, phrases(graph, aliases, prose=False)), key=lambda hit: hit[1])
    return tuple(skill_id for skill_id, _ in found)


def _leaving_ids(text: str, wanted: list[Phrase]) -> set[SkillId]:
    return {sid for m in LEAVING.finditer(text) for sid, _ in _mentions(m.group("old"), wanted)}


def understand_by_rules(goal: Goal, graph: SkillGraph, catalog: GoalCatalog) -> Understanding:
    """Skills named in the goal, sentence by sentence, with the sentence as the evidence."""
    wanted = phrases(graph, catalog.aliases)
    seniority = read_seniority(goal.text)
    leaving = _leaving_ids(goal.text, wanted)
    found: dict[SkillId, Evidenced] = {}
    ruled_out: list[str] = []
    for sentence, in_nice_section in sentences(goal.text):
        for skill_id, at in _mentions(sentence, wanted):
            if skill_id in found:
                continue
            name = graph.get(skill_id).name
            if NEGATION.search(sentence[:at]):
                priority, reason = Priority.LEAVING, "Your goal rules it out."
                ruled_out.append(name)
            elif skill_id in leaving:
                priority, reason = Priority.LEAVING, "The stack you are moving away from."
            elif in_nice_section or NICE_WORDS.search(sentence):
                priority, reason = Priority.NICE, "Your goal lists it as a bonus."
            else:
                priority, reason = Priority.MUST, f"Your goal names {name}."
            found[skill_id] = Evidenced(
                skill_id=skill_id,
                name=name,
                priority=priority,
                level=target_for(goal.kind, seniority, priority),
                evidence=sentence[:EVIDENCE_LIMIT],
                quoted=True,
                reason=reason,
            )
    if found:
        musts = [s.name for s in found.values() if s.priority is Priority.MUST]
        summary = (
            f"A {_seniority_words(seniority)}{goal.kind.value} goal that names "
            f"{len(found)} known skill(s)"
            + (f"; it needs {join_names(musts[:4])}." if musts else ".")
        )
        return Understanding(summary=summary, seniority=seniority, skills=tuple(found.values()))
    preset = catalog.default_for(goal.kind)
    return Understanding(
        summary=f"No known skill is named in your goal, so the example {preset.title!r} "
        "stands in until you name one.",
        seniority=seniority,
        skills=tuple(
            Evidenced(
                skill_id=r.skill_id,
                name=graph.get(r.skill_id).name,
                priority=Priority.MUST,
                level=r.target_level,
                reason=r.reason or f"Part of the example {preset.title!r}.",
            )
            for r in preset.requirements
        ),
        from_example=preset.title,
    )


def _seniority_words(seniority: Seniority) -> str:
    return "" if seniority is Seniority.UNSTATED else f"{seniority.value} "


def transfer_by_rules(analysis: GapAnalysis, graph: SkillGraph) -> TransferView:
    """The skill graph's own transfer, graded by how close the pair is and how well known."""
    carries: list[Carry] = []
    for gap in analysis.gaps:
        for source in gap.transfer:
            if source.via is TransferVia.CROSS_STACK:
                strength = (
                    Strength.STRONG if source.level >= SkillLevel.WORKING else Strength.PARTIAL
                )
                carries_text = (
                    f"A curated cross-stack pair: {source.name} concepts map onto {gap.name}."
                )
            else:
                parent = graph.parent(gap.skill_id)
                strength = Strength.PARTIAL if source.level >= SkillLevel.WORKING else Strength.WEAK
                carries_text = (
                    f"Same family in the skill graph ({parent.name if parent else 'siblings'})."
                )
            carries.append(
                Carry(
                    known_id=source.skill_id,
                    known=source.name,
                    target_id=gap.skill_id,
                    target=gap.name,
                    strength=strength,
                    carries=carries_text,
                    curated=True,
                )
            )
    return TransferView(carries=tuple(carries))


def strategy_by_rules(path: Sequence[PathStep]) -> Strategy:
    """Start with the first step the path allows; milestones by thirds of the hours."""
    if not path:
        return Strategy(start_id=None, start_reason="Nothing to learn.", milestones=())
    first = path[0]
    unlocks = [s.name for s in path if first.skill_id in s.requires]
    start_reason = f"{first.name} comes first: nothing it builds on is missing" + (
        f", and it unlocks {join_names(unlocks[:3])}." if unlocks else ", and it is a quick win."
    )
    return Strategy(
        start_id=first.skill_id,
        start_reason=start_reason,
        milestones=_thirds(path),
        risks=_risks(path),
    )


def _thirds(path: Sequence[PathStep]) -> tuple[Milestone, ...]:
    total = sum(s.est_hours for s in path)
    groups: list[list[PathStep]] = [[]]
    done = 0
    for step in path:
        if groups[-1] and done >= total * len(groups) / 3 and len(groups) < 3:  # noqa: PLR2004
            groups.append([])
        groups[-1].append(step)
        done += step.est_hours
    titles = ("Foundations", "Core skills", "Finish line")
    return tuple(
        Milestone(
            title=titles[i] if len(groups) > 1 else "The whole path",
            skill_ids=tuple(s.skill_id for s in group),
            outcome=f"You can work with {join_names([s.name for s in group])} on your own.",
            hours=sum(s.est_hours for s in group),
        )
        for i, group in enumerate(groups)
    )


def _risks(path: Sequence[PathStep]) -> tuple[str, ...]:
    total = sum(s.est_hours for s in path)
    risks: list[str] = []
    longest = max(path, key=lambda s: s.est_hours)
    if len(path) > 1 and longest.est_hours > total * LONG_STEP_SHARE:
        risks.append(
            f"{longest.name} is {longest.est_hours} h of the {total} h: split it into "
            "smaller projects so progress stays visible."
        )
    cold = [s.name for s in path if not s.transfer and s.target_level >= SkillLevel.WORKING]
    if cold:
        risks.append(
            f"Nothing you know carries over to {join_names(cold[:3])}: expect a slower start."
        )
    if total > 200:  # noqa: PLR2004
        risks.append(f"{total} h is a long road: consider narrowing the goal to its must-haves.")
    return tuple(risks[:MAX_RISKS])


def pair_is_curated(
    known: SkillId, target: SkillId, graph: SkillGraph, pairs: TransferPairs
) -> bool:
    """The graph (siblings) or the curated pairs say the two transfer."""
    parent = graph.parent(target)
    siblings = parent is not None and graph.parent(known) == parent
    return siblings or known in pairs.get(target, frozenset())
