"""Planner use cases: edit a profile, its goal and its gaps, track progress, and replan.

Every change that can affect the path ends in `_replan`, which rebuilds the path from the
profile and keeps finished work (D8). Each use case commits once, at the end.
"""

from datetime import date
from typing import NamedTuple

from pydantic import BaseModel, ConfigDict
from sqlmodel import Session

from skipwise.agent.llm import JsonLlm
from skipwise.agent.panel import PanelReport
from skipwise.agent.schemas import KitResult
from skipwise.db import repository as repo
from skipwise.db.repository import ProfileId
from skipwise.domain.gaps import GapAdjustments, GapAnalysis, analyze_gaps
from skipwise.domain.goals import (
    Goal,
    GoalKind,
    GoalPreset,
    GoalReading,
    SkillRequirement,
    read_goal,
)
from skipwise.domain.levels import SkillLevel
from skipwise.domain.path import PathStep, build_path
from skipwise.domain.profile import SkillProfile
from skipwise.domain.progress import (
    PathChange,
    ProgressSummary,
    StepNotFoundError,
    TrackedStep,
    is_unlocked,
    mark,
    replan,
    summarize,
    track,
)
from skipwise.domain.readiness import Readiness, assess
from skipwise.domain.skills import Skill, SkillId
from skipwise.services.analysis import analyze
from skipwise.services.knowledge import Knowledge


class GoalOption(BaseModel):
    """One goal in the comparison: how ready the profile is for it."""

    model_config = ConfigDict(frozen=True)

    title: str
    kind: GoalKind
    text: str
    percent: int
    hours_left: int
    gap_count: int
    is_current: bool


class ProfileView(BaseModel):
    """Everything the profile page shows, computed from stored state."""

    model_config = ConfigDict(frozen=True)

    id: ProfileId
    profile: SkillProfile
    reading: GoalReading | None
    analysis: GapAnalysis | None
    removed: tuple[Skill, ...]
    steps: tuple[TrackedStep, ...]
    unlocked: frozenset[SkillId]
    earlier: frozenset[SkillId]  # finished steps an earlier goal needed, not this one
    kits: dict[SkillId, KitResult]  # stored build kits that still fit their step
    panel: PanelReport | None  # the analysis panel's report for the current goal (D20)
    panel_stale: bool  # the gaps changed since that report was made
    blockers: dict[SkillId, tuple[str, ...]]
    summary: ProgressSummary
    readiness: Readiness | None
    comparison: tuple[GoalOption, ...]
    last_change: PathChange | None


def _analyze(
    kb: Knowledge, profile: SkillProfile, session: Session, profile_id: ProfileId
) -> tuple[GoalReading, GapAnalysis] | None:
    if profile.goal is None:
        return None
    reading = repo.get_goal_reading(session, profile_id, profile.goal) or read_goal(
        profile.goal, kb.graph, kb.catalog
    )
    edits = repo.get_adjustments(session, profile_id)
    return reading, analyze_gaps(profile.levels, reading.requirements, edits, kb.graph, kb.pairs)


class _Tick(NamedTuple):
    """A step just ticked or unticked, and the path as the user saw it before."""

    before: tuple[TrackedStep, ...]
    name: str
    done: bool


def _replan(
    session: Session, kb: Knowledge, profile_id: ProfileId, *, tick: _Tick | None = None
) -> None:
    """Rebuild the path and record what changed.

    A tick is saved before the replan, so its change is compared with the path that was
    on screen: hours and next step before, and the step completed or reopened.

    A finished step whose skill the profile no longer has at the step's target (the user
    removed or lowered it) is reopened, so the profile and the path never disagree (D11).
    """
    profile = repo.get_profile(session, profile_id)
    shown = repo.get_steps(session, profile_id)
    levels_before = repo.get_levels_before(session, profile_id)
    stale = tuple(
        t.step
        for t in shown
        if t.done and profile.levels.get(t.step.skill_id, 0) < t.step.target_level
    )
    current = shown
    for step in stale:
        current = mark(current, step.skill_id, done=False)
        levels_before.pop(step.skill_id, None)
    analyzed = _analyze(kb, profile, session, profile_id)
    if analyzed is None:
        repo.save_steps(session, profile_id, (), {})
        repo.save_last_change(session, profile_id, None)
        return
    _, analysis = analyzed
    new_path = build_path(analysis.gaps, kb.graph, years_experience=profile.years_experience)
    met = frozenset(m.skill_id for m in analysis.met)
    merged, change = replan(current, new_path, met=met)
    if stale:
        change = change.model_copy(
            update={
                "reopened": tuple(s.name for s in stale),
                "hours_before": summarize(shown).hours_left,
                "next_before": _step_name(summarize(shown).next_step),
            }
        )
    if tick is not None:
        seen = summarize(tick.before)
        change = change.model_copy(
            update={
                "completed": (tick.name,) if tick.done else (),
                "reopened": () if tick.done else (tick.name,),
                "hours_before": seen.hours_left,
                "next_before": _step_name(seen.next_step),
            }
        )
    repo.save_steps(session, profile_id, merged, levels_before)
    repo.save_last_change(session, profile_id, change)


def _fitting_kits(
    kits: dict[SkillId, KitResult], steps: tuple[TrackedStep, ...]
) -> dict[SkillId, KitResult]:
    """Kits written for the step as it is now; a retargeted step needs a new kit."""
    by_skill = {t.step.skill_id: t.step for t in steps}
    return {sid: kit for sid, kit in kits.items() if sid in by_skill and kit.fits(by_skill[sid])}


def _step_name(step: PathStep | None) -> str | None:
    return step.name if step else None


def _preset_option(
    preset: GoalPreset, profile: SkillProfile, kb: Knowledge, today: date
) -> GoalOption:
    analysis = analyze_gaps(
        profile.levels, preset.requirements, GapAdjustments(), kb.graph, kb.pairs
    )
    steps = track(build_path(analysis.gaps, kb.graph, years_experience=profile.years_experience))
    readiness = assess(
        analysis,
        steps,
        years_experience=profile.years_experience,
        hours_per_week=profile.hours_per_week,
        today=today,
    )
    return GoalOption(
        title=preset.title,
        kind=preset.kind,
        text=preset.text,
        percent=readiness.percent,
        hours_left=readiness.hours_left,
        gap_count=len(analysis.gaps),
        is_current=profile.goal == preset.goal,
    )


def compare_goals(
    profile: SkillProfile, current: GoalOption | None, kb: Knowledge, today: date, *, top: int = 3
) -> tuple[GoalOption, ...]:
    """The current goal plus the closest fictional presets, most ready first (D14)."""
    presets = [_preset_option(p, profile, kb, today) for p in kb.catalog.presets]
    others = sorted(
        (o for o in presets if not o.is_current), key=lambda o: (-o.percent, o.hours_left)
    )[:top]
    options = [*([current] if current else []), *others]
    return tuple(sorted(options, key=lambda o: (-o.percent, o.hours_left)))


def _blockers(steps: tuple[TrackedStep, ...]) -> dict[SkillId, tuple[str, ...]]:
    """For each open step: the names of the open steps it still waits for."""
    open_names = {t.step.skill_id: t.step.name for t in steps if not t.done}
    return {
        t.step.skill_id: tuple(open_names[r] for r in t.step.requires if r in open_names)
        for t in steps
        if not t.done
    }


def get_view(
    session: Session, kb: Knowledge, profile_id: ProfileId, *, today: date | None = None
) -> ProfileView:
    today = today or date.today()
    profile = repo.get_profile(session, profile_id)
    analyzed = _analyze(kb, profile, session, profile_id)
    steps = repo.get_steps(session, profile_id)
    needed = (
        {g.skill_id for g in analyzed[1].gaps} | {m.skill_id for m in analyzed[1].met}
        if analyzed
        else set()
    )
    earlier = frozenset(t.step.skill_id for t in steps if t.done and t.step.skill_id not in needed)
    relevant = tuple(t for t in steps if t.step.skill_id not in earlier)
    panel = repo.get_panel(session, profile_id, profile.goal) if profile.goal else None
    readiness = (
        assess(
            analyzed[1],
            relevant,
            years_experience=profile.years_experience,
            hours_per_week=profile.hours_per_week,
            today=today,
        )
        if analyzed
        else None
    )
    current = (
        GoalOption(
            title="Your goal",
            kind=profile.goal.kind,
            text=profile.goal.text,
            percent=readiness.percent,
            hours_left=readiness.hours_left,
            gap_count=len(analyzed[1].gaps),
            is_current=True,
        )
        if analyzed and readiness and profile.goal
        else None
    )
    return ProfileView(
        id=profile_id,
        profile=profile,
        reading=analyzed[0] if analyzed else None,
        analysis=analyzed[1] if analyzed else None,
        removed=tuple(
            sorted(
                (
                    kb.graph.get(s)
                    for s in repo.get_adjustments(session, profile_id).removed
                    if s in kb.graph  # a skill dropped from skills.json must not break the page
                ),
                key=lambda s: s.name,
            )
        ),
        steps=steps,
        unlocked=frozenset(t.step.skill_id for t in steps if is_unlocked(t.step, steps)),
        earlier=earlier,
        kits=_fitting_kits(repo.get_kits(session, profile_id), steps),
        panel=panel,
        panel_stale=panel is not None and analyzed is not None and panel.is_stale(analyzed[1]),
        blockers=_blockers(steps),
        summary=summarize(relevant),
        readiness=readiness,
        comparison=compare_goals(profile, current, kb, today),
        last_change=repo.get_last_change(session, profile_id),
    )


def create_profile(session: Session, profile: SkillProfile, kb: Knowledge) -> ProfileId:
    profile.check_against(kb.graph)
    profile_id = repo.create_profile(session, profile)
    _replan(session, kb, profile_id)
    session.commit()
    return profile_id


def update_details(
    session: Session, kb: Knowledge, profile_id: ProfileId, *, display_name: str, years: int
) -> None:
    """Name and years of experience; years change the hour estimates."""
    profile = repo.get_profile(session, profile_id)
    updated = SkillProfile.model_validate(
        {**profile.model_dump(), "display_name": display_name, "years_experience": years}
    )
    repo.save_profile(session, profile_id, updated)
    _replan(session, kb, profile_id)
    session.commit()


def set_pace(session: Session, profile_id: ProfileId, hours_per_week: int) -> None:
    """Hours per week only move the ready-by date, so no replan is needed."""
    profile = repo.get_profile(session, profile_id)
    updated = SkillProfile.model_validate(
        {**profile.model_dump(), "hours_per_week": hours_per_week}
    )
    repo.save_profile(session, profile_id, updated)
    session.commit()


def set_skill(
    session: Session, kb: Knowledge, profile_id: ProfileId, skill_id: SkillId, level: int
) -> None:
    kb.graph.get(skill_id)
    profile = repo.get_profile(session, profile_id)
    repo.save_profile(session, profile_id, profile.with_skill(skill_id, level))
    _replan(session, kb, profile_id)
    session.commit()


def remove_skill(session: Session, kb: Knowledge, profile_id: ProfileId, skill_id: SkillId) -> None:
    profile = repo.get_profile(session, profile_id)
    repo.save_profile(session, profile_id, profile.without_skill(skill_id))
    _replan(session, kb, profile_id)
    session.commit()


def set_goal(
    session: Session,
    kb: Knowledge,
    profile_id: ProfileId,
    goal: Goal,
    llm: JsonLlm | None = None,
) -> None:
    """Set the goal and have the panel analyse it (D20): with the AI when an LLM is given
    (D17), with the rules alone otherwise.

    The analysts run before anything is written, so no write waits on the network. The
    read transaction ends before they start, and only the goal is written afterwards, so an
    edit made while the AI was thinking (a level change, a ticked step) is kept.
    """
    profile = repo.get_profile(session, profile_id)
    edits = repo.get_adjustments(session, profile_id)
    session.rollback()  # nothing written yet: release the read before the slow part
    report = analyze(goal, profile, edits, kb, llm)
    repo.save_goal(session, profile_id, goal)
    repo.save_goal_reading(session, profile_id, goal, report.reading())
    repo.save_panel(session, profile_id, goal, report)
    _replan(session, kb, profile_id)
    session.commit()


def reanalyze(session: Session, kb: Knowledge, profile_id: ProfileId, llm: JsonLlm | None) -> None:
    """Run the panel again for the current goal, for example after the skills changed."""
    goal = repo.get_profile(session, profile_id).goal
    if goal is None:
        raise NoGoalError(profile_id)
    set_goal(session, kb, profile_id, goal, llm)


class NoGoalError(LookupError):
    """The profile has no goal to analyse."""

    def __init__(self, profile_id: ProfileId) -> None:
        super().__init__(f"profile {profile_id} has no goal yet")


def add_gap(
    session: Session, kb: Knowledge, profile_id: ProfileId, skill_id: SkillId, level: int
) -> None:
    """Add a skill the goal did not ask for (or undo removing one)."""
    kb.graph.get(skill_id)
    edits = repo.get_adjustments(session, profile_id)
    if skill_id in edits.removed:
        edits = edits.model_copy(update={"removed": edits.removed - {skill_id}})
    else:
        edits = edits.add(
            SkillRequirement(skill_id=skill_id, target_level=level, reason="Added by you.")
        )
    repo.save_adjustments(session, profile_id, edits)
    _replan(session, kb, profile_id)
    session.commit()


def remove_gap(session: Session, kb: Knowledge, profile_id: ProfileId, skill_id: SkillId) -> None:
    kb.graph.get(skill_id)
    edits = repo.get_adjustments(session, profile_id).remove(skill_id)
    repo.save_adjustments(session, profile_id, edits)
    _replan(session, kb, profile_id)
    session.commit()


def mark_step(
    session: Session, kb: Knowledge, profile_id: ProfileId, skill_id: SkillId, *, done: bool
) -> None:
    """Tick or untick a step, and keep the profile true to it (D11).

    Ticking raises the skill in the profile to the step's target and remembers the level
    it had; unticking restores that level. Then the path is replanned, because a newly
    learned skill can give a head start on other steps.
    """
    steps = repo.get_steps(session, profile_id)
    tracked = next((t for t in steps if t.step.skill_id == skill_id), None)
    if tracked is None:
        raise StepNotFoundError(skill_id)
    if tracked.done == done:
        return  # already in that state, e.g. a double click
    profile = repo.get_profile(session, profile_id)
    levels_before = repo.get_levels_before(session, profile_id)
    current_level = profile.levels.get(skill_id, SkillLevel.NONE)

    if done:
        levels_before[skill_id] = current_level
        new_level = max(current_level, tracked.step.target_level)
        profile = profile.with_skill(skill_id, new_level)
    else:
        before = levels_before.pop(skill_id, int(tracked.step.from_level))
        set_by_tick = max(before, tracked.step.target_level)
        if current_level == set_by_tick:  # untouched since the tick: undo it
            profile = (
                profile.with_skill(skill_id, before) if before else profile.without_skill(skill_id)
            )
        # otherwise the user changed the level by hand after ticking; keep their value

    repo.save_profile(session, profile_id, profile)
    repo.save_steps(session, profile_id, mark(steps, skill_id, done=done), levels_before)
    _replan(session, kb, profile_id, tick=_Tick(before=steps, name=tracked.step.name, done=done))
    session.commit()
