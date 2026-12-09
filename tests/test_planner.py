"""Planner use cases on in-memory SQLite: the demo story end to end, with no API key."""

from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from sqlmodel import Session

from skipwise.db.repository import create_tables, make_engine
from skipwise.domain.goals import Goal, GoalKind, GoalSource
from skipwise.domain.profile import KnownSkill, SkillProfile
from skipwise.domain.progress import StepNotFoundError
from skipwise.domain.skills import UnknownSkillError
from skipwise.services import planner
from skipwise.services.analysis import analyze as real_analyze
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


def test_view_has_readiness_and_a_ready_by_date(
    session: Session, kb: Knowledge, php_dev: int
) -> None:
    view = planner.get_view(session, kb, php_dev, today=date(2026, 12, 7))
    assert view.readiness is not None
    assert 0 < view.readiness.percent < 100
    assert view.readiness.saved_by_transfer > 0
    assert view.readiness.ready_by > date(2026, 12, 7)


def test_more_hours_per_week_brings_the_date_closer(
    session: Session, kb: Knowledge, php_dev: int
) -> None:
    today = date(2026, 12, 7)
    slow = planner.get_view(session, kb, php_dev, today=today).readiness
    planner.set_pace(session, php_dev, 20)
    fast = planner.get_view(session, kb, php_dev, today=today).readiness
    assert slow is not None
    assert fast is not None
    assert fast.ready_by < slow.ready_by
    assert fast.hours_left == slow.hours_left


def test_comparison_ranks_current_goal_among_the_closest_presets(
    session: Session, kb: Knowledge, php_dev: int
) -> None:
    options = planner.get_view(session, kb, php_dev).comparison
    assert len(options) == 4  # current goal + top 3 presets
    assert sum(o.is_current for o in options) == 1
    percents = [o.percent for o in options]
    assert percents == sorted(percents, reverse=True)


def test_a_preset_goal_is_not_listed_twice(session: Session, kb: Knowledge, php_dev: int) -> None:
    preset = kb.catalog.default_for(GoalKind.ROLE)
    planner.set_goal(session, kb, php_dev, preset.goal)
    options = planner.get_view(session, kb, php_dev).comparison
    assert [o.text for o in options].count(preset.text) == 1


def test_without_a_goal_the_comparison_suggests_presets(session: Session, kb: Knowledge) -> None:
    profile_id = planner.create_profile(session, SkillProfile(display_name="New"), kb)
    options = planner.get_view(session, kb, profile_id).comparison
    assert len(options) == 3
    assert not any(o.is_current for o in options)


def test_ticking_reports_the_step_hours_and_next_step(
    session: Session, kb: Knowledge, php_dev: int
) -> None:
    before = planner.get_view(session, kb, php_dev).summary
    planner.mark_step(session, kb, php_dev, PYTHON, done=True)
    change = planner.get_view(session, kb, php_dev).last_change
    assert change is not None
    assert change.completed == ("Python",)
    assert change.hours_before == before.hours_left
    assert change.hours_after < change.hours_before
    assert change.next_before == "Python"
    assert not change.is_empty

    planner.mark_step(session, kb, php_dev, PYTHON, done=False)
    change = planner.get_view(session, kb, php_dev).last_change
    assert change is not None
    assert change.reopened == ("Python",)


def test_raising_a_skill_to_target_covers_its_step(
    session: Session, kb: Knowledge, php_dev: int
) -> None:
    planner.set_skill(session, kb, php_dev, DJANGO, 3)
    change = planner.get_view(session, kb, php_dev).last_change
    assert change is not None
    assert change.covered == ("Django",)
    assert change.removed == ()


def test_a_new_goal_on_an_empty_path_is_a_first_path(session: Session, kb: Knowledge) -> None:
    profile_id = planner.create_profile(session, SkillProfile(display_name="X"), kb)
    planner.set_goal(session, kb, profile_id, Goal(kind=GoalKind.ROLE, text="Docker"))
    change = planner.get_view(session, kb, profile_id).last_change
    assert change is not None
    assert change.is_first


def test_removing_a_ticked_skill_reopens_its_step(
    session: Session, kb: Knowledge, php_dev: int
) -> None:
    """Found by the stress test: the profile and the path must never disagree (D11)."""
    planner.mark_step(session, kb, php_dev, PYTHON, done=True)
    planner.remove_skill(session, kb, php_dev, PYTHON)
    view = planner.get_view(session, kb, php_dev)
    python = next(t for t in view.steps if t.step.skill_id == PYTHON)
    assert not python.done
    assert view.last_change is not None
    assert view.last_change.reopened == ("Python",)


def test_lowering_a_ticked_skill_reopens_its_step(
    session: Session, kb: Knowledge, php_dev: int
) -> None:
    planner.mark_step(session, kb, php_dev, PYTHON, done=True)
    planner.set_skill(session, kb, php_dev, PYTHON, 1)
    view = planner.get_view(session, kb, php_dev)
    python = next(t for t in view.steps if t.step.skill_id == PYTHON)
    assert not python.done
    assert python.step.from_level == 1


def test_removing_an_unknown_gap_is_refused_and_cannot_break_the_page(
    session: Session, kb: Knowledge, php_dev: int
) -> None:
    """Found in review: a bad id used to be stored and broke every later page load."""
    with pytest.raises(UnknownSkillError):
        planner.remove_gap(session, kb, php_dev, 999999)
    session.rollback()
    planner.get_view(session, kb, php_dev)


def test_untick_keeps_a_level_set_by_hand_after_the_tick(
    session: Session, kb: Knowledge, php_dev: int
) -> None:
    """Found in review: unticking used to wipe a level the user set after ticking."""
    planner.mark_step(session, kb, php_dev, PYTHON, done=True)
    planner.set_skill(session, kb, php_dev, PYTHON, 5)
    planner.mark_step(session, kb, php_dev, PYTHON, done=False)
    assert planner.get_view(session, kb, php_dev).profile.levels[PYTHON] == 5


def test_steps_from_an_earlier_goal_are_kept_but_not_counted(
    session: Session, kb: Knowledge, php_dev: int
) -> None:
    """Found in review: finished steps of an old goal inflated the new goal's numbers."""
    planner.mark_step(session, kb, php_dev, PYTHON, done=True)
    planner.set_goal(session, kb, php_dev, Goal(kind=GoalKind.PROJECT, text="Tailwind"))
    view = planner.get_view(session, kb, php_dev)
    assert PYTHON in view.earlier
    assert any(t.step.skill_id == PYTHON and t.done for t in view.steps)
    assert view.summary.done_steps == 0
    assert view.summary.total_steps == len(view.steps) - 1


def test_an_edit_made_while_the_goal_is_analysed_is_kept(
    session: Session, kb: Knowledge, php_dev: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The analysis can take a minute; a level changed meanwhile must not be overwritten."""
    docker = kb.graph.find_by_name("Docker")
    assert docker is not None

    def slow_analyze(*args: Any, **kwargs: Any) -> Any:
        engine = session.get_bind()
        with Session(engine) as other:  # the user, in the same tab, while the AI thinks
            planner.set_skill(other, kb, php_dev, docker.id, 4)
        return real_analyze(*args, **kwargs)

    monkeypatch.setattr("skipwise.services.planner.analyze", slow_analyze)
    planner.set_goal(session, kb, php_dev, Goal(kind=GoalKind.STACK, text="Move to Go"))
    view = planner.get_view(session, kb, php_dev)
    assert view.profile.levels[docker.id] == 4
    assert view.profile.goal is not None
    assert view.profile.goal.text == "Move to Go"
