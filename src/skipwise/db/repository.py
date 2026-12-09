"""Load and save domain models. Rows never leave this module; callers commit the session."""

import logging
from collections.abc import Mapping, Sequence

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import Engine, event, inspect, text
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, col, create_engine, delete, select

from skipwise.agent.panel import PanelReport
from skipwise.agent.schemas import KitResult
from skipwise.db.tables import (
    BuildKitRow,
    GapEditRow,
    GoalAnalysisRow,
    GoalReadingRow,
    PlanStepRow,
    ProfileRow,
    ProfileSkillRow,
)
from skipwise.domain.gaps import GapAdjustments
from skipwise.domain.goals import Goal, GoalKind, GoalReading, SkillRequirement
from skipwise.domain.path import PathStep
from skipwise.domain.profile import KnownSkill, SkillProfile
from skipwise.domain.progress import PathChange, TrackedStep
from skipwise.domain.skills import SkillId

type ProfileId = int


logger = logging.getLogger(__name__)


class ProfileNotFoundError(LookupError):
    def __init__(self, profile_id: ProfileId) -> None:
        super().__init__(f"no profile with id {profile_id}")
        self.profile_id = profile_id


class ProfileListItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: ProfileId
    display_name: str
    years_experience: int
    goal_kind: GoalKind | None


def make_engine(url: str) -> Engine:
    """An engine for the URL; in-memory SQLite shares one connection so tables persist.

    File databases run in WAL mode with a busy timeout, so a read never blocks a write and
    two requests writing at once wait for each other instead of failing as "locked".
    """
    if not url.startswith("sqlite"):
        return create_engine(url)
    in_memory = url in {"sqlite://", "sqlite:///:memory:"}
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool if in_memory else None,
    )
    if not in_memory:
        event.listen(engine, "connect", _tune_sqlite)
    return engine


def _tune_sqlite(dbapi_connection: DBAPIConnection, _record: object) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


def ping(engine: Engine) -> None:
    """Raise if the database can't answer a trivial query (used by the health check)."""
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))


class OutdatedSchemaError(RuntimeError):
    """The database was created by an older version. Migrations are out of scope (D13)."""


def create_tables(engine: Engine) -> None:
    """Create missing tables, then refuse to run on a table that lacks a column."""
    SQLModel.metadata.create_all(engine)
    inspector = inspect(engine)
    for table in SQLModel.metadata.sorted_tables:
        existing = {c["name"] for c in inspector.get_columns(table.name)}
        missing = sorted(c.name for c in table.columns if c.name not in existing)
        if missing:
            raise OutdatedSchemaError(
                f"table {table.name!r} lacks column(s) {', '.join(missing)}: the database was "
                f"created by an older version. Delete it (for example skipwise.db) and restart."
            )


def _profile_row(session: Session, profile_id: ProfileId) -> ProfileRow:
    row = session.get(ProfileRow, profile_id)
    if row is None:
        raise ProfileNotFoundError(profile_id)
    return row


def list_profiles(session: Session) -> list[ProfileListItem]:
    rows = session.exec(select(ProfileRow).order_by(col(ProfileRow.created_at))).all()
    return [
        ProfileListItem(
            id=row.id or 0,
            display_name=row.display_name,
            years_experience=row.years_experience,
            goal_kind=GoalKind(row.goal_kind) if row.goal_kind else None,
        )
        for row in rows
    ]


def create_profile(session: Session, profile: SkillProfile) -> ProfileId:
    row = ProfileRow(display_name=profile.display_name, years_experience=profile.years_experience)
    session.add(row)
    session.flush()  # assigns row.id
    assert row.id is not None
    save_profile(session, row.id, profile)
    return row.id


def get_profile(session: Session, profile_id: ProfileId) -> SkillProfile:
    row = _profile_row(session, profile_id)
    skills = session.exec(
        select(ProfileSkillRow).where(ProfileSkillRow.profile_id == profile_id)
    ).all()
    return SkillProfile(
        display_name=row.display_name,
        years_experience=row.years_experience,
        hours_per_week=row.hours_per_week,
        skills=tuple(KnownSkill(skill_id=s.skill_id, level=s.level) for s in skills),
        goal=Goal(kind=GoalKind(row.goal_kind), text=row.goal_text) if row.goal_kind else None,
    )


def save_profile(session: Session, profile_id: ProfileId, profile: SkillProfile) -> None:
    row = _profile_row(session, profile_id)
    row.display_name = profile.display_name
    row.years_experience = profile.years_experience
    row.hours_per_week = profile.hours_per_week
    row.goal_kind = profile.goal.kind.value if profile.goal else None
    row.goal_text = profile.goal.text if profile.goal else ""
    session.add(row)
    session.exec(delete(ProfileSkillRow).where(col(ProfileSkillRow.profile_id) == profile_id))
    session.add_all(
        ProfileSkillRow(profile_id=profile_id, skill_id=k.skill_id, level=k.level)
        for k in profile.skills
    )


def save_goal(session: Session, profile_id: ProfileId, goal: Goal) -> None:
    """Write the goal alone, leaving the skills and details as they are in the database."""
    row = _profile_row(session, profile_id)
    row.goal_kind, row.goal_text = goal.kind.value, goal.text
    session.add(row)


def get_adjustments(session: Session, profile_id: ProfileId) -> GapAdjustments:
    rows = session.exec(select(GapEditRow).where(GapEditRow.profile_id == profile_id)).all()
    return GapAdjustments(
        added=tuple(
            SkillRequirement(
                skill_id=r.skill_id, target_level=r.target_level or 3, reason="Added by you."
            )
            for r in rows
            if r.action == "add"
        ),
        removed=frozenset(r.skill_id for r in rows if r.action == "remove"),
    )


def save_adjustments(session: Session, profile_id: ProfileId, edits: GapAdjustments) -> None:
    session.exec(delete(GapEditRow).where(col(GapEditRow.profile_id) == profile_id))
    session.add_all(
        GapEditRow(
            profile_id=profile_id, skill_id=r.skill_id, action="add", target_level=r.target_level
        )
        for r in edits.added
    )
    session.add_all(
        GapEditRow(profile_id=profile_id, skill_id=skill_id, action="remove")
        for skill_id in edits.removed
    )


def get_steps(session: Session, profile_id: ProfileId) -> tuple[TrackedStep, ...]:
    rows = _step_rows(session, profile_id)
    return tuple(TrackedStep(step=PathStep.model_validate(r.step), done=r.done) for r in rows)


def get_levels_before(session: Session, profile_id: ProfileId) -> dict[SkillId, int]:
    """For done steps: the profile level the skill had before the step was ticked."""
    return {
        r.skill_id: r.level_before
        for r in _step_rows(session, profile_id)
        if r.level_before is not None
    }


def save_steps(
    session: Session,
    profile_id: ProfileId,
    steps: Sequence[TrackedStep],
    levels_before: Mapping[SkillId, int],
) -> None:
    session.exec(delete(PlanStepRow).where(col(PlanStepRow.profile_id) == profile_id))
    session.add_all(
        PlanStepRow(
            profile_id=profile_id,
            skill_id=t.step.skill_id,
            position=position,
            step=t.step.model_dump(mode="json"),
            done=t.done,
            level_before=levels_before.get(t.step.skill_id) if t.done else None,
        )
        for position, t in enumerate(steps)
    )


def get_last_change(session: Session, profile_id: ProfileId) -> PathChange | None:
    data = _profile_row(session, profile_id).last_change
    return PathChange.model_validate(data) if data else None


def save_last_change(session: Session, profile_id: ProfileId, change: PathChange | None) -> None:
    row = _profile_row(session, profile_id)
    row.last_change = change.model_dump(mode="json") if change else None
    session.add(row)


def _step_rows(session: Session, profile_id: ProfileId) -> Sequence[PlanStepRow]:
    return session.exec(
        select(PlanStepRow)
        .where(PlanStepRow.profile_id == profile_id)
        .order_by(col(PlanStepRow.position))
    ).all()


def get_goal_reading(session: Session, profile_id: ProfileId, goal: Goal) -> GoalReading | None:
    """The stored reading, but only if it was made for exactly this goal."""
    row = session.get(GoalReadingRow, profile_id)
    if row is None or (row.goal_kind, row.goal_text) != (goal.kind.value, goal.text):
        return None
    return GoalReading.model_validate(row.reading)


def save_goal_reading(
    session: Session, profile_id: ProfileId, goal: Goal, reading: GoalReading
) -> None:
    row = session.get(GoalReadingRow, profile_id) or GoalReadingRow(
        profile_id=profile_id, goal_kind="", goal_text="", reading={}
    )
    row.goal_kind, row.goal_text = goal.kind.value, goal.text
    row.reading = reading.model_dump(mode="json")
    session.add(row)


def get_kits(session: Session, profile_id: ProfileId) -> dict[SkillId, KitResult]:
    rows = session.exec(select(BuildKitRow).where(BuildKitRow.profile_id == profile_id))
    return {row.skill_id: KitResult.model_validate(row.result) for row in rows}


def save_kit(session: Session, profile_id: ProfileId, skill_id: SkillId, kit: KitResult) -> None:
    row = session.get(BuildKitRow, (profile_id, skill_id)) or BuildKitRow(
        profile_id=profile_id, skill_id=skill_id, result={}
    )
    row.result = kit.model_dump(mode="json")
    session.add(row)


def get_panel(session: Session, profile_id: ProfileId, goal: Goal) -> PanelReport | None:
    """The stored panel report, but only if it was made for exactly this goal."""
    row = session.get(GoalAnalysisRow, profile_id)
    if row is None or (row.goal_kind, row.goal_text) != (goal.kind.value, goal.text):
        return None
    try:
        return PanelReport.model_validate(row.report)
    except ValidationError:  # written by an older version: run the analysis again
        logger.warning("stored analysis for profile %s is outdated; ignoring it", profile_id)
        return None


def save_panel(session: Session, profile_id: ProfileId, goal: Goal, report: PanelReport) -> None:
    row = session.get(GoalAnalysisRow, profile_id) or GoalAnalysisRow(
        profile_id=profile_id, goal_kind="", goal_text="", report={}
    )
    row.goal_kind, row.goal_text = goal.kind.value, goal.text
    row.report = report.model_dump(mode="json")
    session.add(row)
