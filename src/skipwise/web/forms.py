"""Form bodies posted by the pages, validated before any use case runs."""

from pydantic import BaseModel, ConfigDict, Field

from skipwise.agent.llm import FailureMode
from skipwise.domain.goals import GoalKind
from skipwise.domain.levels import KnownLevel


class _Form(BaseModel):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True, extra="ignore")


class DetailsForm(_Form):
    display_name: str = Field(min_length=1, max_length=80)
    years_experience: int = Field(ge=0, le=60)


class PaceForm(_Form):
    hours_per_week: int = Field(ge=1, le=80)


class SkillLevelForm(_Form):
    skill_id: int
    level: KnownLevel


class GoalForm(_Form):
    kind: GoalKind
    text: str = Field(default="", max_length=20_000)


class StepForm(_Form):
    done: bool = False


class KitForm(_Form):
    again: bool = False  # ask the LLM again even if a kit is stored


class SimulateForm(_Form):
    mode: FailureMode
    # Where to go back to without JavaScript: a local path only, never //other-host.
    back: str = Field(default="/", max_length=200, pattern=r"^/([^/].*)?$")
