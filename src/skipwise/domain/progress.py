"""Progress through a path, and what happens when the path changes."""

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from skipwise.domain.levels import SkillLevel
from skipwise.domain.path import PathStep, base_hours
from skipwise.domain.skills import SkillId


class TrackedStep(BaseModel):
    model_config = ConfigDict(frozen=True)

    step: PathStep
    done: bool = False


class ProgressSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    total_steps: int
    done_steps: int
    hours_done: int
    hours_left: int
    percent: int
    next_step: PathStep | None


class PathChange(BaseModel):
    """What a replan did, in words a user can read."""

    model_config = ConfigDict(frozen=True)

    is_first: bool = False  # the very first path for a goal: everything is new
    completed: tuple[str, ...] = ()  # steps just marked done
    reopened: tuple[str, ...] = ()  # steps just marked open again
    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()  # dropped from the goal or by the user
    covered: tuple[str, ...] = ()  # left the path because the profile now meets them
    retargeted: tuple[str, ...] = ()
    re_estimated: tuple[str, ...] = ()  # same target, new hours (e.g. a new head start)
    kept_done: int = 0
    hours_before: int = 0
    hours_after: int = 0
    next_before: str | None = None
    next_after: str | None = None

    @property
    def is_empty(self) -> bool:
        return (
            not (
                self.added
                or self.removed
                or self.covered
                or self.retargeted
                or self.re_estimated
                or self.completed
                or self.reopened
            )
            and self.next_before == self.next_after
            and self.hours_before == self.hours_after
        )


def track(path: Sequence[PathStep]) -> tuple[TrackedStep, ...]:
    """Start tracking a fresh path with nothing done."""
    return tuple(TrackedStep(step=step) for step in path)


def is_unlocked(step: PathStep, steps: Sequence[TrackedStep]) -> bool:
    """True when no prerequisite of the step is still open in the path."""
    open_ids = {t.step.skill_id for t in steps if not t.done}
    return not any(req in open_ids for req in step.requires)


def next_step(steps: Sequence[TrackedStep]) -> PathStep | None:
    """The first open step whose prerequisites in the path are all done."""
    return next((t.step for t in steps if not t.done and is_unlocked(t.step, steps)), None)


def summarize(steps: Sequence[TrackedStep]) -> ProgressSummary:
    total, done = len(steps), sum(t.done for t in steps)
    return ProgressSummary(
        total_steps=total,
        done_steps=done,
        percent=round(100 * done / total) if total else 0,
        hours_done=sum(t.step.est_hours for t in steps if t.done),
        hours_left=sum(t.step.est_hours for t in steps if not t.done),
        next_step=next_step(steps),
    )


class StepNotFoundError(KeyError):
    """Raised when marking a skill that has no step in the path."""


def mark(steps: Sequence[TrackedStep], skill_id: SkillId, *, done: bool) -> tuple[TrackedStep, ...]:
    """A copy with one step marked done or open. Locked steps can be marked too: people
    sometimes learn things out of order, and the path should not argue with them."""
    if not any(t.step.skill_id == skill_id for t in steps):
        raise StepNotFoundError(skill_id)
    return tuple(
        t.model_copy(update={"done": done}) if t.step.skill_id == skill_id else t for t in steps
    )


def replan(
    current: Sequence[TrackedStep],
    new_path: Sequence[PathStep],
    *,
    met: frozenset[SkillId] = frozenset(),
) -> tuple[tuple[TrackedStep, ...], PathChange]:
    """Swap in a freshly built path without losing finished work.

    Done steps stay, in their old order, ahead of the new open steps. A done skill comes
    back only if the new path asks for a higher level than was reached: its done step is
    replaced by one open step that starts from the level already reached, so every skill
    appears at most once. Open steps that leave the path because their skill is now in
    `met` are reported as covered, not removed.
    """
    done_target = {t.step.skill_id: t.step.target_level for t in current if t.done}
    old_open = {t.step.skill_id: t.step for t in current if not t.done}

    new_open = [
        _resume_from(step, done_target[step.skill_id]) if step.skill_id in done_target else step
        for step in new_path
        if step.target_level > done_target.get(step.skill_id, 0)
    ]
    new_open_ids = {s.skill_id for s in new_open}
    done = [t for t in current if t.done and t.step.skill_id not in new_open_ids]
    merged = (*done, *track(new_open))
    retargeted = tuple(
        s.name
        for s in new_open
        if s.skill_id in done_target
        or (s.skill_id in old_open and old_open[s.skill_id].target_level != s.target_level)
    )

    gone = [(sid, s) for sid, s in old_open.items() if sid not in new_open_ids]
    change = PathChange(
        is_first=not current,
        added=tuple(
            s.name for s in new_open if s.skill_id not in old_open and s.skill_id not in done_target
        ),
        removed=tuple(s.name for sid, s in gone if sid not in met),
        covered=tuple(s.name for sid, s in gone if sid in met),
        retargeted=retargeted,
        re_estimated=tuple(
            s.name
            for s in new_open
            if s.skill_id in old_open
            and s.name not in retargeted
            and old_open[s.skill_id].est_hours != s.est_hours
        ),
        kept_done=len(done),
        hours_before=summarize(current).hours_left,
        hours_after=summarize(merged).hours_left,
        next_before=_name(next_step(current)),
        next_after=_name(next_step(merged)),
    )
    return merged, change


def _resume_from(step: PathStep, reached: int) -> PathStep:
    """The step re-estimated to start from a level already reached, same discounts applied."""
    if step.from_level >= reached:
        return step
    ratio = step.est_hours / step.base_hours if step.base_hours else 1.0
    remaining = base_hours(reached, step.target_level)
    return step.model_copy(
        update={
            "from_level": SkillLevel(reached),
            "base_hours": remaining,
            "est_hours": max(1, round(remaining * ratio)),
        }
    )


def _name(step: PathStep | None) -> str | None:
    return step.name if step else None
