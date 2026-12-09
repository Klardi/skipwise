"""Deterministic build kits from curated templates: what the user gets when the LLM can't.

Templates live in data/kit_templates.json: a shared prompt and checklist, one template per
skill category, and hand-written templates for a few skills. Placeholders like `$skill` and
`$anchor` are filled from the developer's profile, so even the fallback is personal.
"""

import json
from collections.abc import Mapping
from importlib import resources
from string import Template

from pydantic import BaseModel, ConfigDict, Field

from skipwise.agent.schemas import BuildKit, KitBrief
from skipwise.domain.gaps import join_names
from skipwise.domain.goals import GoalKind
from skipwise.domain.levels import SkillLevel
from skipwise.domain.skills import SkillGraph
from skipwise.domain.transfer import TransferVia

PLACEHOLDERS = frozenset(
    {"skill", "target", "start", "hours", "anchor", "known", "years", "goal", "needed_for", "stack"}
    | {"title", "project", "focus", "hand_written"}
)
GENERAL = "general"


class UnknownTemplateSkillError(ValueError):
    """The template file names a skill that is not in the skill graph."""


class CategoryTemplate(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str
    project: str
    focus: str
    hand_written: str
    carries_over: tuple[str, ...] = ()
    watch_out: tuple[str, ...] = ()
    checklist: tuple[str, ...] = ()


class TemplateFile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    prompt: str
    checklist: tuple[str, ...] = Field(min_length=1)
    categories: dict[str, CategoryTemplate]
    members: dict[str, tuple[str, ...]]
    skills: dict[str, CategoryTemplate] = {}


class KitTemplates:
    """The template file, checked against the skill graph, with a lookup by skill name."""

    def __init__(self, data: TemplateFile, graph: SkillGraph) -> None:
        if GENERAL not in data.categories:
            raise ValueError(f"kit templates need a {GENERAL!r} category")
        named = [n for names in data.members.values() for n in names] + list(data.skills)
        unknown = sorted(n for n in named if graph.find_by_name(n) is None)
        if unknown:
            raise UnknownTemplateSkillError(f"not in the skill graph: {', '.join(unknown)}")
        if extra := set(data.members) - set(data.categories):
            raise ValueError(f"members of unknown categories: {', '.join(sorted(extra))}")
        self.data = data
        self._category: Mapping[str, str] = {
            n.casefold(): cat for cat, names in data.members.items() for n in names
        }
        self._root: Mapping[str, str] = {
            s.name.casefold(): (graph.ancestors(s.id) or [s])[-1].name for s in graph
        }

    def category_for(self, skill: str) -> str:
        """The template a skill uses: its own, its category's, its root's, or general."""
        key = skill.casefold()
        if any(name.casefold() == key for name in self.data.skills):
            return f"hand-written {skill}"
        root = self._root.get(key, skill).casefold()
        return self._category.get(key) or self._category.get(root) or GENERAL

    def describe(self, skill: str) -> str:
        """The template's name for people: 'web framework', 'hand-written FastAPI'."""
        return self.category_for(skill).replace("_", " ")

    def template_for(self, skill: str) -> CategoryTemplate:
        own = next(
            (t for n, t in self.data.skills.items() if n.casefold() == skill.casefold()), None
        )
        return own or self.data.categories[self.category_for(skill)]


def load_kit_templates(graph: SkillGraph) -> KitTemplates:
    text = resources.files("skipwise.data").joinpath("kit_templates.json").read_text("utf-8")
    return KitTemplates(TemplateFile.model_validate(json.loads(text)), graph)


_GOAL_PHRASE = {
    GoalKind.ROLE: "the role you are aiming for",
    GoalKind.PROJECT: "your project",
    GoalKind.STACK: "your move to a new stack",
}
_VIA_PHRASE = {
    TransferVia.CROSS_STACK: "a close cross-stack match, so most concepts map one to one",
    TransferVia.SIBLING: "the same family, so the core ideas are shared",
}


def _values(brief: KitBrief) -> dict[str, str]:
    goal = _GOAL_PHRASE[brief.goal_kind] if brief.goal_kind else "your goal"
    return {
        "skill": brief.skill,
        "target": SkillLevel(brief.target_level).label,
        "start": "from scratch"
        if brief.from_level == SkillLevel.NONE
        else f"(I'm at {brief.from_level.label} now)",
        "hours": str(brief.hours),
        "anchor": brief.anchor,
        "stack": (
            f"Build it with {join_names(brief.goal_stack[:4])}, the stack I'm moving to, "
            "not the one I already know."
            if brief.goal_stack
            else "Keep the stack small and standard for this skill."
        ),
        "known": join_names(tuple(k.name for k in brief.strongest[:3])) or "general programming",
        "years": str(brief.years),
        "goal": goal,
        "needed_for": join_names(brief.needed_for) or goal,
    }


def _fill(text: str, values: Mapping[str, str]) -> str:
    return Template(text).safe_substitute(values)


def fallback_kit(brief: KitBrief, templates: KitTemplates) -> BuildKit:
    """A personal kit with no LLM: the skill's template filled from the brief."""
    template = templates.template_for(brief.skill)
    values = _values(brief)
    values |= {
        "title": _fill(template.title, values),
        "project": _fill(template.project, values),
        "focus": _fill(template.focus, values),
        "hand_written": _fill(template.hand_written, values),
    }
    transfer = tuple(f"{t.name} ({t.level.label}): {_VIA_PHRASE[t.via]}." for t in brief.transfer)
    return BuildKit(
        title=values["title"],
        project=values["project"],
        carries_over=(transfer + tuple(_fill(c, values) for c in template.carries_over))[:6]
        or (f"Your {values['known']} experience: planning, debugging and reading code.",),
        watch_out=tuple(_fill(w, values) for w in template.watch_out)[:4],
        prompt=_fill(templates.data.prompt, values),
        checklist=tuple(_fill(c, values) for c in (*templates.data.checklist, *template.checklist))[
            :8
        ],
    )
