"""Coach use cases: a build kit per path step, and the whole plan as a Markdown file.

A developer should leave with a plan they can start in their coding agent right away, so
the export always works: it uses stored kits and fills the rest from templates, with no
LLM call (and so no wait and no failure) at download time.
"""

from collections.abc import Sequence
from datetime import date
from typing import NamedTuple

from pydantic import BaseModel, ConfigDict
from sqlmodel import Session

from skipwise.agent.fallback import fallback_kit
from skipwise.agent.findings import AgentSource, Priority
from skipwise.agent.kits import brief_for, write_kit
from skipwise.agent.llm import JsonLlm
from skipwise.agent.panel import PanelReport
from skipwise.agent.schemas import KitResult, KitSource
from skipwise.db import repository as repo
from skipwise.db.repository import ProfileId
from skipwise.domain.levels import SkillLevel
from skipwise.domain.path import PathStep
from skipwise.domain.profile import SkillProfile
from skipwise.domain.progress import StepNotFoundError, TrackedStep
from skipwise.domain.skills import SkillId
from skipwise.services import planner
from skipwise.services.knowledge import Knowledge


class StepKit(BaseModel):
    model_config = ConfigDict(frozen=True)

    profile_id: ProfileId
    step: PathStep
    result: KitResult
    kept_previous: bool = False  # a fresh attempt failed, so the stored AI kit was kept


class _Slot(NamedTuple):
    """One step of a profile's path, and the kit stored for it (if any)."""

    profile_id: ProfileId
    profile: SkillProfile
    step: PathStep
    stored: KitResult | None
    goal_stack: tuple[str, ...]


def _slot(session: Session, profile_id: ProfileId, skill_id: SkillId) -> _Slot:
    profile = repo.get_profile(session, profile_id)
    steps = repo.get_steps(session, profile_id)
    tracked = next((t for t in steps if t.step.skill_id == skill_id), None)
    if tracked is None:
        raise StepNotFoundError(skill_id)
    stored = repo.get_kits(session, profile_id).get(skill_id)
    stack = _goal_stack(session, profile_id, profile, steps)
    return _Slot(profile_id, profile, tracked.step, stored, stack)


def _goal_stack(
    session: Session,
    profile_id: ProfileId,
    profile: SkillProfile,
    steps: Sequence[TrackedStep],
) -> tuple[str, ...]:
    """The goal's skills: what the panel read as must-haves and bonuses, then the path."""
    panel = repo.get_panel(session, profile_id, profile.goal) if profile.goal else None
    read = panel.understanding.finding.skills if panel else ()
    names = [s.name for s in read if s.priority is not Priority.LEAVING]
    return tuple(dict.fromkeys([*names, *(t.step.name for t in steps)]))


def kit_for_step(
    session: Session, kb: Knowledge, llm: JsonLlm, profile_id: ProfileId, skill_id: SkillId
) -> StepKit:
    """The stored kit if it still fits the step, else a new one (LLM first, then template)."""
    slot = _slot(session, profile_id, skill_id)
    if slot.stored is not None and slot.stored.fits(slot.step):
        return StepKit(profile_id=profile_id, step=slot.step, result=slot.stored)
    return _write(session, kb, llm, slot)


def rewrite_kit(
    session: Session, kb: Knowledge, llm: JsonLlm, profile_id: ProfileId, skill_id: SkillId
) -> StepKit:
    """Always ask again, for example after the LLM failed or the developer wants another idea."""
    return _write(session, kb, llm, _slot(session, profile_id, skill_id))


def _write(session: Session, kb: Knowledge, llm: JsonLlm, slot: _Slot) -> StepKit:
    """Write a new kit and store it. A failed attempt never replaces a stored AI kit: the
    template kit is shown with the reason, and the AI kit stays for next time."""
    brief = brief_for(slot.step, slot.profile, kb.graph, goal_stack=slot.goal_stack)
    result = write_kit(brief, llm, kb.templates)
    stored = slot.stored
    keep_stored = (
        result.source is KitSource.FALLBACK
        and stored is not None
        and stored.source is KitSource.LLM
        and stored.fits(slot.step)
    )
    if not keep_stored:
        repo.save_kit(session, slot.profile_id, slot.step.skill_id, result)
        session.commit()
    return StepKit(
        profile_id=slot.profile_id, step=slot.step, result=result, kept_previous=keep_stored
    )


def stored_or_template_kit(
    session: Session, kb: Knowledge, profile_id: ProfileId, skill_id: SkillId
) -> StepKit:
    """A kit without calling the LLM: the stored one if it fits, else the template's."""
    slot = _slot(session, profile_id, skill_id)
    return StepKit(
        profile_id=profile_id,
        step=slot.step,
        result=_stored_or_template(session, kb, profile_id, slot.step),
    )


def _stored_or_template(
    session: Session, kb: Knowledge, profile_id: ProfileId, step: PathStep
) -> KitResult:
    stored = repo.get_kits(session, profile_id).get(step.skill_id)
    if stored is not None and stored.fits(step):
        return stored
    profile = repo.get_profile(session, profile_id)
    category = kb.templates.describe(step.name)
    stack = _goal_stack(session, profile_id, profile, repo.get_steps(session, profile_id))
    return KitResult(
        kit=fallback_kit(brief_for(step, profile, kb.graph, goal_stack=stack), kb.templates),
        source=KitSource.FALLBACK,
        reason=f"No AI kit written for this step yet; built from the {category} template.",
        from_level=step.from_level,
        target_level=step.target_level,
    )


def _fence(text: str) -> str:
    """A code fence longer than any backtick run in the text, so the block can't break."""
    longest = max((len(run) for run in text.split("\n") if set(run) == {"`"}), default=0)
    ticks = "`" * max(4, longest + 1)
    return f"{ticks}text\n{text}\n{ticks}"


def _panel_lines(panel: PanelReport, kb: Knowledge) -> list[str]:
    """What the analysis panel understood, and the strategist's plan (D20)."""
    understanding, plan = panel.understanding.finding, panel.strategy.finding
    sources = ", ".join(
        f"{name}: {'AI' if run.source is AgentSource.LLM else 'rules'}"
        for name, _, run in panel.runs
    )
    lines = [
        "## What the analysis understood",
        "",
        understanding.summary,
        "",
        f"*Confidence:* {panel.review.confidence}% ({panel.review.label}) · {sources}",
        "",
    ]
    musts = [s.name for s in understanding.by_priority(Priority.MUST)]
    nice = [s.name for s in understanding.by_priority(Priority.NICE)]
    if musts:
        lines.append(f"- **Must-haves:** {', '.join(musts)}")
    if nice:
        lines.append(f"- **Bonuses:** {', '.join(nice)}")
    if plan.start_id is not None and plan.start_id in kb.graph:
        lines.append(f"- **Start with {kb.graph.get(plan.start_id).name}:** {plan.start_reason}")
    for number, milestone in enumerate(plan.milestones, start=1):
        names = ", ".join(kb.graph.get(s).name for s in milestone.skill_ids if s in kb.graph)
        lines.append(
            f"- **Milestone {number}, {milestone.title}** ({milestone.hours} h): {names}. "
            f"{milestone.outcome}"
        )
    lines += [f"- **Risk:** {risk}" for risk in plan.risks]
    return [*lines, ""]


def export_plan(
    session: Session, kb: Knowledge, profile_id: ProfileId, *, today: date | None = None
) -> str:
    """The plan as Markdown: headline numbers, then every open step with its build kit."""
    view = planner.get_view(session, kb, profile_id, today=today)
    profile = view.profile
    lines = [f"# Skipwise plan: {profile.display_name}", ""]
    if profile.goal:
        first = profile.goal.text.strip().splitlines()[0][:200] if profile.goal.text.strip() else ""
        lines += [f"**Goal ({profile.goal.kind.value}):** {first}", ""]
    if view.readiness:
        r = view.readiness
        lines += [
            f"**Readiness:** {r.percent}% · {r.hours_left} h left · ready by "
            f"{r.ready_by:%d %b %Y} at {profile.hours_per_week} h/week",
            f"**Saved:** {r.saved_by_transfer} h by what transfers, "
            f"{r.saved_by_experience} h by {profile.years_experience} years of experience",
            "",
        ]
    if view.panel:
        lines += _panel_lines(view.panel, kb)
    lines += [
        "How to use it: take the steps in order. For each one, open your coding agent (for "
        "example Claude Code) in a fresh folder, paste the prompt, build in small steps, and "
        "review the result with the checklist before you tick the step in Skipwise.",
        "",
    ]
    open_steps = [t.step for t in view.steps if not t.done]
    for number, step in enumerate(open_steps, start=1):
        result = _stored_or_template(session, kb, profile_id, step)
        kit = result.kit
        source = f"AI ({result.model})" if result.source is KitSource.LLM else "template"
        saved = f", {step.hours_saved} h saved" if step.hours_saved else ""
        lines += [
            f"## {number}. {step.name}: {step.from_level.label} → "
            f"{SkillLevel(step.target_level).label} ({step.est_hours} h{saved})",
            "",
            f"*Why:* {step.why}  ",
            f"*Kit source:* {source}",
            "",
            f"### Project: {kit.title}",
            "",
            kit.project,
            "",
            "### What carries over",
            "",
            *(f"- {line}" for line in kit.carries_over),
            "",
        ]
        if kit.watch_out:
            lines += ["### Watch out", "", *(f"- {line}" for line in kit.watch_out), ""]
        lines += [
            "### Prompt for your coding agent",
            "",
            _fence(kit.prompt),
            "",
            "### Review checklist",
            "",
            *(f"- [ ] {item}" for item in kit.checklist),
            "",
        ]
    done = [t.step.name for t in view.steps if t.done]
    if done:
        lines += [f"Already done: {', '.join(done)}.", ""]
    if not open_steps:
        lines += ["Nothing left to learn for this goal.", ""]
    return "\n".join(lines)
