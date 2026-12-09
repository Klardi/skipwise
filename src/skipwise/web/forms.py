"""Form bodies posted by the pages, validated before any use case runs."""

import re

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from skipwise.agent.llm import FailureMode
from skipwise.domain.goals import GoalKind
from skipwise.domain.levels import KnownLevel
from skipwise.services.bridge import BridgeInput
from skipwise.services.connection import ModelName

KEY_CHARS = re.compile(r"[A-Za-z0-9_-]+")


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


class BridgeForm(_Form, BridgeInput):
    """The landing page's composer (fields in services.bridge.BridgeInput)."""


class StepForm(_Form):
    done: bool = False


class KitForm(_Form):
    again: bool = False  # ask the LLM again even if a kit is stored


class SimulateForm(_Form):
    mode: FailureMode
    # Where to go back to without JavaScript: a local path only, never //other-host.
    back: str = Field(default="/", max_length=200, pattern=r"^/([^/].*)?$")


class KeyForm(_Form):
    """A new API key: one token of safe characters, so it can never break the .env file."""

    api_key: SecretStr = Field(min_length=20, max_length=300)

    @field_validator("api_key")
    @classmethod
    def one_safe_token(cls, key: SecretStr) -> SecretStr:
        if not KEY_CHARS.fullmatch(key.get_secret_value()):
            raise ValueError("letters, digits, '-' and '_' only")  # never echo the key
        return key


class BehaviourForm(_Form):
    enabled: bool = False  # an unticked checkbox sends nothing
    model: ModelName
