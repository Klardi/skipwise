"""The landing page's bridge (D27): a goal and a few skills in, a plan preview out.

`preview` runs the same rules the panel falls back on, with no AI and nothing saved, so it
can answer on every keystroke. `start` turns the same input into a saved profile and runs
the full panel on its goal.
"""

import re

from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session

from skipwise.agent.llm import JsonLlm
from skipwise.agent.rules import skills_named, understand_by_rules
from skipwise.db.repository import ProfileId
from skipwise.domain.gaps import GapAdjustments, GapAnalysis, analyze_gaps
from skipwise.domain.goals import Goal, GoalKind
from skipwise.domain.levels import SkillLevel
from skipwise.domain.path import PathStep, build_path, estimate_hours
from skipwise.domain.profile import KnownSkill, SkillProfile
from skipwise.domain.skills import Skill, SkillId
from skipwise.services import planner
from skipwise.services.knowledge import Knowledge

ASSUMED_LEVEL = SkillLevel.WORKING
"""A skill typed on the landing page counts as Working; the dashboard lets you adjust it."""

ROLE_WORDS = re.compile(
    r"\b(developer|engineer|architect|administrator|analyst|lead|hiring|role|position|"
    r"we are looking|you will|requirements)\b",
    re.I,
)
PROJECT_WORDS = re.compile(r"\b(build|app idea|side project|make an?|create an?|prototype)\b", re.I)
STACK_WORDS = re.compile(r"\b(move to|switch to|moving to|learn|from \w+ to)\b", re.I)


class BridgeInput(BaseModel):
    """What the landing page's composer sends: a goal, the skills you have, your years."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    goal: str = Field(default="", max_length=20_000)
    skills: str = Field(default="", max_length=2_000)
    years: int = Field(default=3, ge=0, le=60)


HOURS_PER_WEEK = 6
"""The pace the preview assumes; the dashboard lets you set your own."""


class HeadStart(BaseModel):
    """One link on the bridge map: a skill you know that shortens a step."""

    model_config = ConfigDict(frozen=True)

    source: str
    target: str
    hours_saved: int


class BridgePreview(BaseModel):
    """What one paste gives you, computed by the rules alone."""

    model_config = ConfigDict(frozen=True)

    kind: GoalKind
    known: tuple[Skill, ...]
    wanted: tuple[Skill, ...]
    analysis: GapAnalysis
    path: tuple[PathStep, ...]
    hours_from_scratch: int  # the same steps with no head start from known skills
    links: tuple[HeadStart, ...] = ()

    @property
    def hours(self) -> int:
        return sum(step.est_hours for step in self.path)

    @property
    def hours_saved(self) -> int:
        return max(0, self.hours_from_scratch - self.hours)

    @property
    def hours_per_week(self) -> int:
        return HOURS_PER_WEEK

    @property
    def weeks(self) -> int:
        return -(-self.hours // HOURS_PER_WEEK)  # rounded up

    @property
    def met_ids(self) -> frozenset[SkillId]:
        return frozenset(m.skill_id for m in self.analysis.met)

    @property
    def linked_targets(self) -> frozenset[str]:
        return frozenset(link.target for link in self.links)

    @property
    def linked_sources(self) -> frozenset[str]:
        return frozenset(link.source for link in self.links)

    @property
    def is_empty(self) -> bool:
        return not self.wanted


def guess_kind(goal_text: str) -> GoalKind:
    """A role if it reads like a job post, a project if it is about building something,
    a stack switch if it says so; a role otherwise."""
    if ROLE_WORDS.search(goal_text):
        return GoalKind.ROLE
    if PROJECT_WORDS.search(goal_text):
        return GoalKind.PROJECT
    if STACK_WORDS.search(goal_text):
        return GoalKind.STACK
    return GoalKind.ROLE


def profile_from(skills_text: str, years: int, kb: Knowledge, name: str = "") -> SkillProfile:
    ids = skills_named(skills_text, kb.graph, kb.catalog.aliases)
    return SkillProfile(
        display_name=name,
        years_experience=years,
        skills=tuple(KnownSkill(skill_id=i, level=ASSUMED_LEVEL) for i in dict.fromkeys(ids)),
    )


def preview(given: BridgeInput, kb: Knowledge) -> BridgePreview:
    kind = guess_kind(given.goal)
    years = given.years
    profile = profile_from(given.skills, years, kb)
    reading = understand_by_rules(Goal(kind=kind, text=given.goal), kb.graph, kb.catalog)
    # A stand-in example (nothing named yet) would mislead in a preview that updates live
    requirements = () if reading.from_example else reading.requirements
    analysis = analyze_gaps(profile.levels, requirements, GapAdjustments(), kb.graph, kb.pairs)
    path = build_path(analysis.gaps, kb.graph, years_experience=years)
    scratch = {
        step.skill_id: estimate_hours(
            step.from_level,
            step.target_level,
            has_transfer=False,
            years_experience=years,
            size=kb.graph.get(step.skill_id).size,
        )
        for step in path
    }
    links = tuple(
        HeadStart(
            source=step.transfer[0].name,
            target=step.name,
            hours_saved=scratch[step.skill_id] - step.est_hours,
        )
        for step in path
        if step.transfer
    )
    return BridgePreview(
        kind=kind,
        known=tuple(kb.graph.get(k.skill_id) for k in profile.skills),
        wanted=tuple(kb.graph.get(r.skill_id) for r in requirements),
        analysis=analysis,
        path=path,
        hours_from_scratch=sum(scratch.values()),
        links=links,
    )


def _parts(skills_text: str) -> list[str]:
    return [part.strip() for part in skills_text.split(",") if part.strip()]


def add_skill(skills_text: str, name: str) -> str:
    """The skills text with one more skill, unless it is already there."""
    parts = _parts(skills_text)
    if name.casefold() not in {p.casefold() for p in parts}:
        parts.append(name)
    return ", ".join(parts)


def drop_skill(skills_text: str, name: str, kb: Knowledge) -> str:
    """The skills text without every entry that names the skill, by name or alias."""
    target = kb.graph.find_by_name(name)
    if target is None:
        return skills_text
    return ", ".join(
        part
        for part in _parts(skills_text)
        if target.id not in skills_named(part, kb.graph, kb.catalog.aliases)
    )


def profile_name(wanted: tuple[Skill, ...], kind: GoalKind) -> str:
    """A readable default name, e.g. "Toward Shopify and Liquid"."""
    names = [s.name for s in wanted[:2]]
    if not names:
        return f"My next {kind.value}"
    return ("Toward " + " and ".join(names))[:80]


def start(session: Session, kb: Knowledge, given: BridgeInput, llm: JsonLlm | None) -> ProfileId:
    """Save a profile from the landing page and analyse its goal with the full panel."""
    kind = guess_kind(given.goal)
    goal = Goal(kind=kind, text=given.goal)
    wanted = tuple(
        kb.graph.get(r.skill_id)
        for r in understand_by_rules(goal, kb.graph, kb.catalog).requirements
    )
    profile = profile_from(given.skills, given.years, kb, profile_name(wanted, kind))
    profile_id = planner.create_profile(session, profile, kb)
    if given.goal:
        planner.set_goal(session, kb, profile_id, goal, llm)
    return profile_id
