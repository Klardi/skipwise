"""The analysis panel (D20): three analysts read a goal from different angles, a rule-based
reviewer checks their claims, and the result says who answered, what agrees and what not.

This module holds the report and the reviewer's checks; services/analysis.py runs the
analysts in order.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from skipwise.agent.analysts import NO_AI
from skipwise.agent.findings import (
    AgentSource,
    Evidenced,
    Priority,
    Seniority,
    StrategyRun,
    TransferRun,
    Understanding,
    UnderstandingRun,
)
from skipwise.domain.gaps import GapAnalysis, join_names
from skipwise.domain.goals import Goal, GoalKind, GoalReading
from skipwise.domain.levels import SkillLevel
from skipwise.domain.path import PathStep
from skipwise.domain.skills import SkillId

PENALTY = {"disagree": 15, "warn": 8}
RULES_ONLY_PENALTY = 10
MIN_CONFIDENCE = 20


class Verdict(StrEnum):
    AGREE = "agree"
    NOTE = "note"
    WARN = "warn"
    DISAGREE = "disagree"


class Check(BaseModel):
    model_config = ConfigDict(frozen=True)

    verdict: Verdict
    agent: str  # "requirements", "transfer", "strategy" or "panel"
    text: str


class Review(BaseModel):
    model_config = ConfigDict(frozen=True)

    checks: tuple[Check, ...]
    confidence: int

    @property
    def label(self) -> str:
        if self.confidence >= 75:  # noqa: PLR2004
            return "high"
        return "medium" if self.confidence >= 50 else "low"  # noqa: PLR2004

    @property
    def ordered(self) -> tuple[Check, ...]:
        """Disagreements first, then warnings, notes and agreements."""
        rank = {Verdict.DISAGREE: 0, Verdict.WARN: 1, Verdict.NOTE: 2, Verdict.AGREE: 3}
        return tuple(sorted(self.checks, key=lambda c: rank[c.verdict]))

    def count(self, verdict: Verdict) -> int:
        return sum(c.verdict is verdict for c in self.checks)


class PanelReport(BaseModel):
    """Everything the panel produced for one goal and one profile."""

    model_config = ConfigDict(frozen=True)

    understanding: UnderstandingRun
    transfer: TransferRun
    strategy: StrategyRun
    review: Review
    scope: tuple[SkillId, ...]  # the skills the goal covered: gaps and met requirements

    @property
    def runs(self) -> tuple[tuple[str, str, UnderstandingRun | TransferRun | StrategyRun], ...]:
        return (
            ("Requirements analyst", "Reads your goal like a recruiter", self.understanding),
            ("Transfer analyst", "Reads your skills like a mentor from your stack", self.transfer),
            ("Path strategist", "Plans the path like a tech lead", self.strategy),
        )

    @property
    def ai_count(self) -> int:
        return sum(run.source is AgentSource.LLM for _, _, run in self.runs)

    def reading(self) -> GoalReading:
        """The goal reading the gaps are built from, with the AI's failure if it had one."""
        run = self.understanding
        reading = run.finding.reading(run.source, run.finding.summary)
        if run.source is AgentSource.RULES and run.reason != NO_AI:
            return reading.model_copy(update={"fallback_reason": run.reason})
        return reading

    def is_stale(self, analysis: GapAnalysis) -> bool:
        """The gaps changed since the analysis (a skill added, removed or now required), so
        transfer and the plan may be out of date. Ticking a step or raising a level that
        turns a gap into a met requirement does not count."""
        return self.scope != scope_of(analysis)


def scope_of(analysis: GapAnalysis) -> tuple[SkillId, ...]:
    return tuple(sorted({g.skill_id for g in analysis.gaps} | {m.skill_id for m in analysis.met}))


def confidence(checks: list[Check], rules_only: int) -> int:
    """100, less for each disagreement and warning, and for analysts nobody cross-checked."""
    lost = sum(PENALTY.get(c.verdict.value, 0) for c in checks) + RULES_ONLY_PENALTY * rules_only
    return max(MIN_CONFIDENCE, 100 - lost)


def reconcile(ai: Understanding, rules: Understanding) -> tuple[Understanding, list[Check]]:
    """Merge the AI's reading with the rules' one, and say where they differ.

    - A skill the goal names but the AI left out is kept, with the rules' evidence.
    - A quote the AI made up (not in the goal) demotes its skill to a bonus, unless the
      rules found the skill too.
    - Where they disagree on whether a skill is wanted, the AI's reading is kept (it reads
      the whole context) and the disagreement is shown.
    """
    checks: list[Check] = []
    by_rules = {s.skill_id: s for s in rules.skills} if not rules.from_example else {}
    merged: list[Evidenced] = []
    for skill in ai.skills:
        seen = by_rules.get(skill.skill_id)
        if skill.evidence and not skill.quoted and seen is None:
            checks.append(
                _check(
                    Verdict.WARN,
                    f"The AI quoted “{skill.evidence}” for {skill.name}, but those words are not "
                    "in your goal. It is kept as a bonus, not a requirement.",
                )
            )
            skill = skill.model_copy(update={"priority": Priority.NICE})  # noqa: PLW2901
        if seen and (seen.priority is Priority.LEAVING) != (skill.priority is Priority.LEAVING):
            checks.append(
                _check(
                    Verdict.DISAGREE,
                    f"{skill.name}: the rules read it as {seen.priority.value}, the AI as "
                    f"{skill.priority.value}. The AI's reading is used.",
                )
            )
        merged.append(skill)

    in_ai = {s.skill_id for s in ai.skills}
    missed = [s for s in by_rules.values() if s.skill_id not in in_ai]
    merged += missed
    if missed:
        checks.append(
            _check(
                Verdict.NOTE,
                f"Named in your goal but left out by the AI, so kept: "
                f"{join_names([s.name for s in missed])}.",
            )
        )
    both = [s.name for s in ai.skills if s.skill_id in by_rules]
    if both:
        checks.append(
            _check(Verdict.AGREE, f"The AI and the rules both found {join_names(both[:6])}.")
        )
    inferred = [s.name for s in ai.skills if not s.evidence and s.skill_id not in by_rules]
    if inferred:
        checks.append(
            _check(
                Verdict.NOTE,
                f"Inferred by the AI, not named in your goal: {join_names(inferred[:5])}.",
            )
        )
    if (
        rules.seniority is not Seniority.UNSTATED
        and ai.seniority is not Seniority.UNSTATED
        and rules.seniority is not ai.seniority
    ):
        checks.append(
            _check(
                Verdict.DISAGREE,
                f"Seniority: the AI reads {ai.seniority.value}, the rules {rules.seniority.value}.",
            )
        )
    seniority = ai.seniority if ai.seniority is not Seniority.UNSTATED else rules.seniority
    return ai.model_copy(update={"skills": tuple(merged), "seniority": seniority}), checks


def _check(verdict: Verdict, text: str, agent: str = "requirements") -> Check:
    return Check(verdict=verdict, agent=agent, text=text)


def review_understanding(understanding: Understanding, goal: Goal) -> list[Check]:
    checks: list[Check] = []
    if understanding.from_example:
        checks.append(
            _check(
                Verdict.WARN,
                f"Your goal names no skill in the graph, so the example "
                f"{understanding.from_example!r} stands in. Name a technology for a real reading.",
            )
        )
    if understanding.dropped:
        checks.append(
            _check(
                Verdict.NOTE,
                f"Not in the skill graph, so dropped: {join_names(understanding.dropped[:5])}.",
            )
        )
    quoted = [s for s in understanding.skills if s.quoted]
    if quoted:
        checks.append(
            _check(
                Verdict.AGREE,
                f"{len(quoted)} of {len(understanding.skills)} skills are backed by your own "
                "words.",
            )
        )
    senior = understanding.seniority in {Seniority.SENIOR, Seniority.LEAD}
    low = [s.name for s in understanding.by_priority(Priority.MUST) if s.level < SkillLevel.STRONG]
    if goal.kind is GoalKind.ROLE and senior and low:
        checks.append(
            _check(
                Verdict.WARN,
                f"A {understanding.seniority.value} role, but {join_names(low[:4])} "
                "target below Strong. Raise them if the role leans on them.",
            )
        )
    return checks


def review_transfer(run: TransferRun, path: tuple[PathStep, ...]) -> list[Check]:
    if run.source is AgentSource.RULES:
        return []
    carries = run.finding.carries
    checks: list[Check] = []
    curated = [c for c in carries if c.curated]
    if curated:
        checks.append(
            _check(
                Verdict.AGREE,
                f"{len(curated)} of {len(carries)} transfers the AI sees match the skill graph.",
                "transfer",
            )
        )
    for c in [c for c in carries if not c.curated][:3]:
        checks.append(
            _check(
                Verdict.NOTE,
                f"{c.known} → {c.target}: the AI sees a transfer the skill graph does not, so "
                "the hours don't count it.",
                "transfer",
            )
        )
    confirmed = {(c.known_id, c.target_id) for c in carries}
    unconfirmed = [
        f"{t.name} → {s.name}"
        for s in path
        for t in s.transfer
        if (t.skill_id, s.skill_id) not in confirmed
    ]
    if unconfirmed:
        checks.append(
            _check(
                Verdict.WARN,
                f"The hours count a head start the AI does not confirm: "
                f"{join_names(unconfirmed[:3])}. Treat that saving with care.",
                "transfer",
            )
        )
    return checks


def review_strategy(run: StrategyRun, path: tuple[PathStep, ...]) -> list[Check]:
    if run.source is AgentSource.RULES or not path:
        return []
    plan = run.finding
    on_path = {s.skill_id: s for s in path}
    start = on_path.get(plan.start_id) if plan.start_id is not None else None
    if start is None:
        return [
            _check(
                Verdict.WARN,
                "The strategist's first step is not on your path; the path's own order applies.",
                "strategy",
            )
        ]
    waiting = [on_path[r].name for r in start.requires if r in on_path]
    if waiting:
        return [
            _check(
                Verdict.DISAGREE,
                f"The strategist starts with {start.name}, but it builds on "
                f"{join_names(waiting)}. The path keeps {waiting[0]} first.",
                "strategy",
            )
        ]
    if start.skill_id == path[0].skill_id:
        verdict, text = Verdict.AGREE, f"The strategist and the path both start with {start.name}."
    else:
        verdict, text = (
            Verdict.NOTE,
            f"The strategist would start with {start.name}; the path starts with "
            f"{path[0].name}, the quickest step. Both orders work.",
        )
    return [_check(verdict, text, "strategy")]
