"""Progress: marking steps, the next step, and replanning without losing work."""

import pytest

from skipwise.domain.levels import SkillLevel
from skipwise.domain.path import PathStep
from skipwise.domain.progress import (
    StepNotFoundError,
    mark,
    next_step,
    replan,
    summarize,
    track,
)

PYTHON, FASTAPI, DJANGO, DOCKER = 75, 430, 57, 13


def step(
    skill_id: int, name: str, hours: int, target: int = 3, requires: int | None = None
) -> PathStep:
    return PathStep(
        skill_id=skill_id,
        name=name,
        from_level=SkillLevel.NONE,
        target_level=target,
        est_hours=hours,
        base_hours=hours,
        requires=(requires,) if requires else (),
    )


@pytest.fixture
def path() -> tuple[PathStep, ...]:
    return (
        step(PYTHON, "Python", 10),
        step(FASTAPI, "FastAPI", 20, requires=PYTHON),
        step(DJANGO, "Django", 30, requires=PYTHON),
    )


def test_fresh_path_starts_at_the_first_step(path: tuple[PathStep, ...]) -> None:
    summary = summarize(track(path))
    assert (summary.done_steps, summary.percent, summary.hours_left) == (0, 0, 60)
    assert summary.next_step == path[0]


def test_marking_done_moves_next_and_hours(path: tuple[PathStep, ...]) -> None:
    steps = mark(track(path), PYTHON, done=True)
    summary = summarize(steps)
    assert (summary.done_steps, summary.percent, summary.hours_done, summary.hours_left) == (
        1,
        33,
        10,
        50,
    )
    assert summary.next_step is not None
    assert summary.next_step.name == "FastAPI"


def test_locked_steps_are_skipped_for_next(path: tuple[PathStep, ...]) -> None:
    """Django done out of order: FastAPI is still locked behind Python, so Python is next."""
    steps = mark(track(path), DJANGO, done=True)
    assert next_step(steps) == path[0]


def test_unmarking_and_finishing(path: tuple[PathStep, ...]) -> None:
    steps = track(path)
    for skill_id in (PYTHON, FASTAPI, DJANGO):
        steps = mark(steps, skill_id, done=True)
    assert summarize(steps).next_step is None
    assert summarize(steps).percent == 100
    assert summarize(mark(steps, DJANGO, done=False)).next_step == path[2]


def test_marking_an_unknown_step_raises(path: tuple[PathStep, ...]) -> None:
    with pytest.raises(StepNotFoundError):
        mark(track(path), DOCKER, done=True)


def test_replan_keeps_done_work_and_reports_the_change(path: tuple[PathStep, ...]) -> None:
    current = mark(track(path), PYTHON, done=True)
    new_path = (
        step(PYTHON, "Python", 10),  # already done at the same level: stays done
        step(FASTAPI, "FastAPI", 40, target=4, requires=PYTHON),  # higher target
        step(DOCKER, "Docker", 5),  # new; Django is gone
    )
    merged, change = replan(current, new_path)

    assert [(t.step.name, t.done) for t in merged] == [
        ("Python", True),
        ("FastAPI", False),
        ("Docker", False),
    ]
    assert change.added == ("Docker",)
    assert change.removed == ("Django",)
    assert change.retargeted == ("FastAPI",)
    assert change.kept_done == 1
    assert (change.hours_before, change.hours_after) == (50, 45)
    assert (change.next_before, change.next_after) == ("FastAPI", "FastAPI")
    assert not change.is_empty


def test_done_skill_reopens_once_from_the_level_reached(path: tuple[PathStep, ...]) -> None:
    current = mark(track(path), PYTHON, done=True)  # Python reached level 3
    merged, change = replan(current, (step(PYTHON, "Python", 71, target=4),))
    (reopened,) = merged  # one step per skill, never a done and an open copy
    assert (reopened.done, reopened.step.from_level, reopened.step.target_level) == (False, 3, 4)
    assert (reopened.step.base_hours, reopened.step.est_hours) == (40, 40)  # 3 -> 4 only
    assert change.retargeted == ("Python",)
    assert change.kept_done == 0


def test_replan_never_duplicates_a_skill(path: tuple[PathStep, ...]) -> None:
    current = mark(mark(track(path), PYTHON, done=True), FASTAPI, done=True)
    new_path = (step(PYTHON, "Python", 71, target=4), step(FASTAPI, "FastAPI", 20, requires=PYTHON))
    merged, _ = replan(current, new_path)
    ids = [t.step.skill_id for t in merged]
    assert len(ids) == len(set(ids))


def test_replan_with_the_same_path_changes_nothing(path: tuple[PathStep, ...]) -> None:
    current = mark(track(path), PYTHON, done=True)
    _, change = replan(current, path)
    assert change.is_empty


def test_same_target_with_new_hours_is_re_estimated(path: tuple[PathStep, ...]) -> None:
    current = mark(track(path), PYTHON, done=True)
    shorter_fastapi = step(FASTAPI, "FastAPI", 12, requires=PYTHON)  # a new head start
    _, change = replan(current, (path[0], shorter_fastapi, path[2]))
    assert change.re_estimated == ("FastAPI",)
    assert change.retargeted == ()
    assert (change.hours_before, change.hours_after) == (50, 42)


def test_the_first_replan_is_marked_first(path: tuple[PathStep, ...]) -> None:
    _, change = replan((), path)
    assert change.is_first
    assert len(change.added) == 3


def test_skills_now_met_are_covered_not_removed(path: tuple[PathStep, ...]) -> None:
    current = track(path)
    _, change = replan(current, path[:2], met=frozenset({DJANGO}))
    assert change.covered == ("Django",)
    assert change.removed == ()
    assert not change.is_first
