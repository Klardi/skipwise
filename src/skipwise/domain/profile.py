"""The skill profile: what someone knows, for how long they have been building, and their goal."""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator

from skipwise.domain.goals import Goal
from skipwise.domain.levels import KnownLevel
from skipwise.domain.skills import SkillGraph, SkillId, UnknownSkillError


class KnownSkill(BaseModel):
    model_config = ConfigDict(frozen=True)

    skill_id: SkillId
    level: KnownLevel


class SkillProfile(BaseModel):
    """Skills with levels, overall years of experience, and the goal to reach."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    display_name: str = Field(default="", max_length=80)
    years_experience: int = Field(default=0, ge=0, le=60)
    hours_per_week: int = Field(default=6, ge=1, le=80)
    skills: tuple[KnownSkill, ...] = ()
    goal: Goal | None = None

    @field_validator("skills")
    @classmethod
    def _one_entry_per_skill(cls, skills: tuple[KnownSkill, ...]) -> tuple[KnownSkill, ...]:
        seen: set[SkillId] = set()
        for known in skills:
            if known.skill_id in seen:
                raise ValueError(f"skill {known.skill_id} is listed twice")
            seen.add(known.skill_id)
        return skills

    @property
    def levels(self) -> Mapping[SkillId, int]:
        """Skill id to level, for lookups in gap analysis. Unknown skills are absent."""
        return MappingProxyType({k.skill_id: k.level for k in self.skills})

    def check_against(self, graph: SkillGraph) -> None:
        """Raise UnknownSkillError if the profile names a skill the graph does not have."""
        for known in self.skills:
            if known.skill_id not in graph:
                raise UnknownSkillError(known.skill_id)

    def with_skill(self, skill_id: SkillId, level: int) -> Self:
        """A copy with the skill set to this level (added, or replaced if already known)."""
        others = tuple(k for k in self.skills if k.skill_id != skill_id)
        return self.model_copy(
            update={"skills": (*others, KnownSkill(skill_id=skill_id, level=level))}
        )

    def without_skill(self, skill_id: SkillId) -> Self:
        return self.model_copy(
            update={"skills": tuple(k for k in self.skills if k.skill_id != skill_id)}
        )
