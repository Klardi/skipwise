"""Skill levels shared by profiles, goals and paths."""

from enum import IntEnum
from typing import Annotated

from pydantic import Field


class SkillLevel(IntEnum):
    """How well someone knows a skill. 0 means not at all."""

    NONE = 0
    AWARE = 1
    BEGINNER = 2
    WORKING = 3
    STRONG = 4
    EXPERT = 5

    @property
    def label(self) -> str:
        return self.name.capitalize()


type KnownLevel = Annotated[int, Field(ge=SkillLevel.AWARE, le=SkillLevel.EXPERT)]
"""A level someone can claim for a skill, or a goal can ask for: 1 to 5."""

HOURS_TO_REACH: dict[SkillLevel, int] = {
    SkillLevel.AWARE: 3,
    SkillLevel.BEGINNER: 8,
    SkillLevel.WORKING: 20,
    SkillLevel.STRONG: 40,
    SkillLevel.EXPERT: 80,
}
"""Rough hours to climb into each level from the one below, used for path estimates."""
