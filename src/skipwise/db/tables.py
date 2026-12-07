"""SQLModel tables. Only the repository module should import these."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


def _now() -> datetime:
    return datetime.now(UTC)


class ProfileRow(SQLModel, table=True):
    __tablename__ = "profile"

    id: int | None = Field(default=None, primary_key=True)
    display_name: str = Field(max_length=80)
    years_experience: int = 0
    hours_per_week: int = 6
    goal_kind: str | None = None
    goal_text: str = ""
    last_change: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=_now)


class ProfileSkillRow(SQLModel, table=True):
    __tablename__ = "profile_skill"

    profile_id: int = Field(foreign_key="profile.id", primary_key=True)
    skill_id: int = Field(primary_key=True)
    level: int


class GapEditRow(SQLModel, table=True):
    """A user's edit to the gap list: 'add' a skill at a level, or 'remove' one."""

    __tablename__ = "gap_edit"

    profile_id: int = Field(foreign_key="profile.id", primary_key=True)
    skill_id: int = Field(primary_key=True)
    action: str
    target_level: int | None = None


class PlanStepRow(SQLModel, table=True):
    """One tracked step of a profile's learning path, in path order."""

    __tablename__ = "plan_step"

    profile_id: int = Field(foreign_key="profile.id", primary_key=True)
    skill_id: int = Field(primary_key=True)
    position: int
    step: dict[str, Any] = Field(sa_column=Column(JSON, nullable=False))
    done: bool = False
    level_before: int | None = None
