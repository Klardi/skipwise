"""Repository: domain models survive a round trip through SQLite."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlmodel import Session

from skipwise.db.repository import (
    OutdatedSchemaError,
    ProfileNotFoundError,
    create_profile,
    create_tables,
    get_adjustments,
    get_last_change,
    get_levels_before,
    get_profile,
    get_steps,
    list_profiles,
    make_engine,
    save_adjustments,
    save_last_change,
    save_profile,
    save_steps,
)
from skipwise.domain.gaps import GapAdjustments
from skipwise.domain.goals import Goal, GoalKind, SkillRequirement
from skipwise.domain.levels import SkillLevel
from skipwise.domain.path import PathStep
from skipwise.domain.profile import KnownSkill, SkillProfile
from skipwise.domain.progress import PathChange, TrackedStep
from skipwise.domain.transfer import TransferSource, TransferVia

PHP, PYTHON, DOCKER = 1, 75, 13


@pytest.fixture
def session() -> Iterator[Session]:
    engine = make_engine("sqlite://")
    create_tables(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture
def profile() -> SkillProfile:
    return SkillProfile(
        display_name="Demo developer",
        years_experience=8,
        skills=(KnownSkill(skill_id=PHP, level=4),),
        goal=Goal(kind=GoalKind.STACK, text="Move to Python"),
    )


def test_profile_round_trip(session: Session, profile: SkillProfile) -> None:
    profile_id = create_profile(session, profile)
    session.commit()
    assert get_profile(session, profile_id) == profile
    assert [p.display_name for p in list_profiles(session)] == ["Demo developer"]


def test_saving_replaces_skills_and_goal(session: Session, profile: SkillProfile) -> None:
    profile_id = create_profile(session, profile)
    updated = profile.without_skill(PHP).with_skill(PYTHON, 2).model_copy(update={"goal": None})
    save_profile(session, profile_id, updated)
    session.commit()
    assert get_profile(session, profile_id) == updated


def test_missing_profile_raises(session: Session) -> None:
    with pytest.raises(ProfileNotFoundError):
        get_profile(session, 42)


def test_adjustments_round_trip(session: Session, profile: SkillProfile) -> None:
    profile_id = create_profile(session, profile)
    edits = GapAdjustments().add(
        SkillRequirement(skill_id=DOCKER, target_level=2, reason="Added by you.")
    )
    save_adjustments(session, profile_id, edits.remove(PYTHON))
    session.commit()
    assert get_adjustments(session, profile_id) == edits.remove(PYTHON)


def test_steps_round_trip_in_order(session: Session, profile: SkillProfile) -> None:
    profile_id = create_profile(session, profile)
    python = PathStep(
        skill_id=PYTHON,
        name="Python",
        from_level=SkillLevel.NONE,
        target_level=4,
        est_hours=43,
        base_hours=71,
        transfer=(
            TransferSource(
                skill_id=PHP, name="PHP", level=SkillLevel.STRONG, via=TransferVia.CROSS_STACK
            ),
        ),
    )
    docker = python.model_copy(update={"skill_id": DOCKER, "name": "Docker", "transfer": ()})
    steps = (TrackedStep(step=python, done=True), TrackedStep(step=docker))
    save_steps(session, profile_id, steps, {PYTHON: 0, DOCKER: 1})
    session.commit()
    assert get_steps(session, profile_id) == steps
    assert get_levels_before(session, profile_id) == {PYTHON: 0}  # only for done steps


def test_last_change_round_trip(session: Session, profile: SkillProfile) -> None:
    profile_id = create_profile(session, profile)
    assert get_last_change(session, profile_id) is None
    change = PathChange(added=("Docker",), hours_before=10, hours_after=15, next_after="Docker")
    save_last_change(session, profile_id, change)
    session.commit()
    assert get_last_change(session, profile_id) == change


def test_an_outdated_database_is_refused_with_a_clear_message(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE profile (id INTEGER PRIMARY KEY, display_name TEXT)"))
    with pytest.raises(OutdatedSchemaError, match="Delete it"):
        create_tables(engine)
