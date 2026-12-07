"""Planner use cases on in-memory SQLite: the demo story end to end, with no API key."""

from collections.abc import Iterator

import pytest
from sqlmodel import Session

from skipwise.db.repository import create_tables, make_engine
from skipwise.domain.goals import Goal, GoalKind, GoalSource
from skipwise.domain.profile import KnownSkill, SkillProfile
from skipwise.domain.progress import StepNotFoundError
from skipwise.services import planner
from skipwise.services.knowledge import Knowledge, load_knowledge
from tests.conftest import REPO_ROOT

PHP, LARAVEL, PYTHON, FASTAPI, DJANGO, DOCKER, PANDAS = 1, 4, 75, 430, 57, 13, 173


@pytest.fixture(scope="module")
def kb() -> Knowledge:
    return load_knowledge(REPO_ROOT / "skills.json")


@pytest.fixture
def session() -> Iterator[Session]:
    engine = make_engine("sqlite://")
    create_tables(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture
def php_dev(session: Session, kb: Knowledge) -> int:
    profile = SkillProfile(
        display_name="JS/PHP developer",
        years_experience=8,
        skills=(KnownSkill(skill_id=PHP, level=4), KnownSkill(skill_id=LARAVEL, level=4)),
    )
    profile_id = planner.create_profile(session, profile, kb)
    planner.set_goal(
        session,
        kb,
        profile_id,
        Goal(kind=GoalKind.ROLE, text="Python backend role: FastAPI and Django."),
    )
    return profile_id


def step_names(view: planner.ProfileView) -> list[str]:
    return [t.step.name for t in view.steps]


def test_profile_without_goal_has_no_path(session: Session, kb: Knowledge) -> None:
    profile_id = planner.create_profile(session, SkillProfile(display_name="New"), kb)
    view = planner.get_view(session, kb, profile_id)
    assert (view.reading, view.analysis, view.steps) == (None, None, ())


def test_goal_produces_gaps_and_a_path(session: Session, kb: Knowledge, php_dev: int) -> None:
    view = planner.get_view(session, kb, php_dev)
    assert view.reading is not None
    assert view.reading.source is GoalSource.MATCHED
    assert step_names(view)[0] == "Python"
    assert set(step_names(view)) == {"Python", "FastAPI", "Django"}
    assert view.summary.next_step is not None
    assert view.unlocked == frozenset({PYTHON})
    assert view.last_change is not None
    assert set(view.last_change.added) == {"Python", "FastAPI", "Django"}


def test_unknown_goal_text_falls_back_to_a_preset(session: Session, kb: Knowledge) -> None:
    profile_id = planner.create_profile(session, SkillProfile(display_name="X"), kb)
    planner.set_goal(session, kb, profile_id, Goal(kind=GoalKind.STACK, text="something new"))
    view = planner.get_view(session, kb, profile_id)
    assert view.reading is not None
    assert view.reading.source is GoalSource.PRESET
    assert view.steps


def test_ticking_raises_the_profile_and_unticking_restores_it(
    session: Session, kb: Knowledge, php_dev: int
) -> None:
    planner.mark_step(session, kb, php_dev, PYTHON, done=True)
    view = planner.get_view(session, kb, php_dev)
    assert view.profile.levels[PYTHON] == 3  # role goals target Working
    assert view.summary.done_steps == 1
    assert {FASTAPI, DJANGO} <= view.unlocked

    planner.mark_step(session, kb, php_dev, PYTHON, done=False)
    view = planner.get_view(session, kb, php_dev)
    assert PYTHON not in view.profile.levels
    assert view.summary.done_steps == 0


def test_learning_a_sibling_re_estimates_another_step(
    session: Session, kb: Knowledge, php_dev: int
) -> None:
    """Django and FastAPI share a parent: finishing Django gives FastAPI a head start.
    FastAPI already has one from Laravel, so its hours stay; Pandas has none until Django."""
    planner.add_gap(session, kb, php_dev, PANDAS, 2)
    before = {t.step.name: t.step.est_hours for t in planner.get_view(session, kb, php_dev).steps}
    planner.mark_step(session, kb, php_dev, PYTHON, done=True)
    planner.mark_step(session, kb, php_dev, DJANGO, done=True)
    view = planner.get_view(session, kb, php_dev)
    after = {t.step.name: t.step.est_hours for t in view.steps}
    assert after["Pandas"] < before["Pandas"]
    assert view.last_change is not None
    assert "Pandas" in view.last_change.re_estimated


def test_gap_edits_replan_and_keep_done_work(session: Session, kb: Knowledge, php_dev: int) -> None:
    planner.mark_step(session, kb, php_dev, PYTHON, done=True)
    planner.remove_gap(session, kb, php_dev, DJANGO)
    planner.add_gap(session, kb, php_dev, DOCKER, 2)
    view = planner.get_view(session, kb, php_dev)
    assert [s.name for s in view.removed] == ["Django"]
    assert "Django" not in step_names(view)
    assert "Docker" in step_names(view)
    assert view.steps[0].step.name == "Python"
    assert view.steps[0].done
    assert view.last_change is not None
    assert view.last_change.added == ("Docker",)

    planner.add_gap(session, kb, php_dev, DJANGO, 3)  # undo the removal
    assert "Django" in step_names(planner.get_view(session, kb, php_dev))


def test_more_experience_shortens_the_path(session: Session, kb: Knowledge, php_dev: int) -> None:
    hours_at_8 = planner.get_view(session, kb, php_dev).summary.hours_left
    planner.update_details(session, kb, php_dev, display_name="Senior", years=12)
    view = planner.get_view(session, kb, php_dev)
    assert view.summary.hours_left < hours_at_8
    assert view.last_change is not None
    assert view.last_change.re_estimated


def test_marking_a_skill_not_in_the_path_raises(
    session: Session, kb: Knowledge, php_dev: int
) -> None:
    with pytest.raises(StepNotFoundError):
        planner.mark_step(session, kb, php_dev, DOCKER, done=True)
