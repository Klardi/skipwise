"""What the analysis panel found (D20), after validation against the skill graph.

The analysts answer in plain names (see analysts.py); these models hold the checked result,
with skill ids, and record what each one dropped and which source produced it.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from skipwise.domain.goals import GoalReading, GoalSource, SkillRequirement
from skipwise.domain.levels import KnownLevel
from skipwise.domain.skills import SkillId


class Seniority(StrEnum):
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"
    LEAD = "lead"
    UNSTATED = "unstated"


class Priority(StrEnum):
    MUST = "must"  # the goal requires it
    NICE = "nice"  # a bonus: shown, offered, not in the path
    LEAVING = "leaving"  # the stack being left, or something the goal rules out


class Strength(StrEnum):
    STRONG = "strong"
    PARTIAL = "partial"
    WEAK = "weak"


class AgentSource(StrEnum):
    LLM = "llm"
    RULES = "rules"


class Evidenced(BaseModel):
    """One skill the goal talks about, how much it matters, and the words that show it."""

    model_config = ConfigDict(frozen=True)

    skill_id: SkillId
    name: str
    priority: Priority
    level: KnownLevel
    evidence: str = ""  # a phrase from the goal text, or "" when inferred
    quoted: bool = False  # the evidence really appears in the goal text
    reason: str = ""


class Understanding(BaseModel):
    """The requirements analyst's reading of the goal."""

    model_config = ConfigDict(frozen=True)

    summary: str
    seniority: Seniority
    domain: str = ""
    skills: tuple[Evidenced, ...]
    from_example: str | None = None  # the preset title when nothing in the goal was known
    dropped: tuple[str, ...] = ()

    def by_priority(self, priority: Priority) -> tuple[Evidenced, ...]:
        return tuple(s for s in self.skills if s.priority is priority)

    @property
    def requirements(self) -> tuple[SkillRequirement, ...]:
        """What the path is built from: the must-haves, or the nice-to-haves if none."""
        chosen = self.by_priority(Priority.MUST) or self.by_priority(Priority.NICE)
        return tuple(
            SkillRequirement(
                skill_id=s.skill_id,
                target_level=s.level,
                reason=s.reason or (f"Your goal says “{s.evidence}”." if s.evidence else ""),
            )
            for s in chosen
        )

    def reading(self, source: AgentSource, note: str) -> GoalReading:
        if source is AgentSource.LLM:
            kind = GoalSource.LLM
        else:
            kind = GoalSource.PRESET if self.from_example else GoalSource.MATCHED
        return GoalReading(requirements=self.requirements, source=kind, note=note)


class Carry(BaseModel):
    """A known skill that carries over to a skill on the path, and what exactly carries."""

    model_config = ConfigDict(frozen=True)

    known_id: SkillId
    known: str
    target_id: SkillId
    target: str
    strength: Strength
    carries: str
    does_not: str = ""
    curated: bool  # the skill graph or the curated pairs agree, so the hours count it


class TransferView(BaseModel):
    model_config = ConfigDict(frozen=True)

    carries: tuple[Carry, ...]
    habits: tuple[str, ...] = ()  # habits from the old stack that would hurt in the new one
    dropped: tuple[str, ...] = ()


class Milestone(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str
    skill_ids: tuple[SkillId, ...]
    outcome: str
    hours: int


class Strategy(BaseModel):
    """The path strategist's plan: where to start, the milestones, the risks."""

    model_config = ConfigDict(frozen=True)

    start_id: SkillId | None
    start_reason: str
    milestones: tuple[Milestone, ...]
    risks: tuple[str, ...] = ()
    dropped: tuple[str, ...] = ()

    def milestone_of(self, skill_id: SkillId) -> tuple[int, Milestone] | None:
        return next(
            ((i, m) for i, m in enumerate(self.milestones, 1) if skill_id in m.skill_ids), None
        )


class AgentRun(BaseModel):
    """Who answered for one analyst, and why: the AI, or the rules with the AI's failure."""

    model_config = ConfigDict(frozen=True)

    source: AgentSource
    reason: str
    model: str | None = None
    seconds: float | None = None


class UnderstandingRun(AgentRun):
    finding: Understanding


class TransferRun(AgentRun):
    finding: TransferView


class StrategyRun(AgentRun):
    finding: Strategy
