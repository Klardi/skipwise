"""The agent's data: what a build kit is written from, the kit itself, and its provenance."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from skipwise.domain.goals import GoalKind
from skipwise.domain.levels import KnownLevel, SkillLevel
from skipwise.domain.path import PathStep
from skipwise.domain.skills import SkillId
from skipwise.domain.transfer import TransferSource


class KnownSkillName(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    level: SkillLevel


class KitBrief(BaseModel):
    """Everything a kit is written from: the step, the developer, and what transfers."""

    model_config = ConfigDict(frozen=True)

    skill_id: SkillId
    skill: str
    from_level: SkillLevel
    target_level: KnownLevel
    hours: int
    hours_saved: int
    why: str
    needed_for: tuple[str, ...]
    requires: tuple[str, ...]
    transfer: tuple[TransferSource, ...]
    strongest: tuple[KnownSkillName, ...]
    years: int
    goal_kind: GoalKind | None
    goal_text: str
    goal_stack: tuple[str, ...] = ()  # the goal's other skills: where the project should be built

    @property
    def anchor(self) -> str:
        """The known skill to explain the new one through: best transfer, else strongest."""
        if self.transfer:
            return max(self.transfer, key=lambda t: t.level).name
        return self.strongest[0].name if self.strongest else "what you already know"


class BuildKit(BaseModel):
    """The kit itself. Also the schema the LLM must answer with."""

    model_config = ConfigDict(frozen=True)

    title: str = Field(min_length=3, max_length=100, description="Short project name")
    project: str = Field(
        min_length=40,
        max_length=1200,
        description="2-4 sentences: what to build, sized to the step's hours, and why it "
        "exercises this skill",
    )
    carries_over: tuple[str, ...] = Field(
        min_length=1,
        max_length=6,
        description="Concrete mappings from skills the developer knows, like 'Laravel route "
        "-> FastAPI path operation'",
    )
    watch_out: tuple[str, ...] = Field(
        max_length=4, description="What does NOT carry over: traps for this developer"
    )
    prompt: str = Field(
        min_length=200,
        max_length=4000,
        description="Ready to paste into a coding agent, first person, as the developer",
    )
    checklist: tuple[str, ...] = Field(
        min_length=3,
        max_length=8,
        description="Yes/no checks for reviewing what was built with the agent",
    )


class KitSource(StrEnum):
    LLM = "llm"
    FALLBACK = "fallback"


class KitResult(BaseModel):
    """A kit and where it came from: which source, why, and for which version of the step."""

    model_config = ConfigDict(frozen=True)

    kit: BuildKit
    source: KitSource
    reason: str
    model: str | None = None
    from_level: SkillLevel
    target_level: KnownLevel

    def fits(self, step: PathStep) -> bool:
        """Still about the same step: same start and target level."""
        return (self.from_level, self.target_level) == (step.from_level, step.target_level)
