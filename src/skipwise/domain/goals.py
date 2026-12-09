"""Goals: free text plus a kind, read into the skills they require.

Reading a goal is deterministic here: skill names (and a few aliases) found in the text.
When nothing matches, the default preset for the goal's kind stands in, so a path can
always be built. LLM extraction is layered on top elsewhere and falls back to this.
"""

import re
from collections.abc import Mapping, Sequence
from enum import StrEnum
from importlib.resources import files
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from skipwise.domain.levels import KnownLevel, SkillLevel
from skipwise.domain.skills import SkillGraph, SkillId


class GoalKind(StrEnum):
    ROLE = "role"
    PROJECT = "project"
    STACK = "stack"


DEFAULT_TARGET: Mapping[GoalKind, SkillLevel] = MappingProxyType(
    {
        GoalKind.ROLE: SkillLevel.WORKING,  # a job expects day-to-day fluency
        GoalKind.PROJECT: SkillLevel.BEGINNER,  # enough to build the thing
        GoalKind.STACK: SkillLevel.STRONG,  # a move means making it your main stack
    }
)
"""Target level for a skill found in goal text, by goal kind."""


class Goal(BaseModel):
    """What the user wants to reach: a job post, a project idea, or a stack to move to."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    kind: GoalKind
    text: str = Field(default="", max_length=20_000)


class SkillRequirement(BaseModel):
    """One skill a goal needs, at a target level."""

    model_config = ConfigDict(frozen=True)

    skill_id: SkillId
    target_level: KnownLevel
    reason: str = ""


class GoalPreset(BaseModel):
    """A fictional example goal, with requirements resolved to skill ids."""

    model_config = ConfigDict(frozen=True)

    id: str
    kind: GoalKind
    title: str
    text: str
    requirements: tuple[SkillRequirement, ...]

    @property
    def goal(self) -> Goal:
        return Goal(kind=self.kind, text=self.text)


class GoalSource(StrEnum):
    LLM = "llm"  # an LLM read the goal; only skills in the graph are kept
    MATCHED = "matched"  # skill names found in the goal text
    PRESET = "preset"  # nothing matched, so the kind's default preset stands in


class GoalReading(BaseModel):
    """The skills a goal requires, and where that answer came from."""

    model_config = ConfigDict(frozen=True)

    requirements: tuple[SkillRequirement, ...]
    source: GoalSource
    note: str
    fallback_reason: str | None = None  # why the LLM's reading was not used, if it was tried


class UnknownCatalogSkillError(ValueError):
    """A preset or alias names a skill that is not in the skill graph."""


class _RawRequirement(BaseModel):
    skill: str
    level: KnownLevel
    reason: str = ""


class _RawPreset(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9-]+$")
    kind: GoalKind
    title: str
    text: str
    requirements: list[_RawRequirement] = Field(min_length=1)


class _RawAliases(BaseModel):
    aliases: dict[str, str]


_RAW_PRESETS = TypeAdapter(list[_RawPreset])


class GoalCatalog:
    """Fictional presets per goal kind, plus the aliases the text matcher understands."""

    def __init__(self, presets: Sequence[GoalPreset], aliases: Mapping[str, SkillId]) -> None:
        self.presets = tuple(presets)
        self.aliases: Mapping[str, SkillId] = MappingProxyType(dict(aliases))
        missing = [kind for kind in GoalKind if not self.for_kind(kind)]
        if missing:
            raise ValueError(f"no preset for goal kind(s): {', '.join(missing)}")

    def for_kind(self, kind: GoalKind) -> tuple[GoalPreset, ...]:
        return tuple(p for p in self.presets if p.kind == kind)

    def default_for(self, kind: GoalKind) -> GoalPreset:
        """The first preset of a kind is its default."""
        return self.for_kind(kind)[0]

    def get(self, preset_id: str) -> GoalPreset | None:
        return next((p for p in self.presets if p.id == preset_id), None)


def _resolve(name: str, graph: SkillGraph, where: str) -> SkillId:
    skill = graph.find_by_name(name)
    if skill is None:
        raise UnknownCatalogSkillError(f"{where}: unknown skill {name!r}")
    return skill.id


def parse_goal_catalog(
    presets_json: str | bytes, aliases_json: str | bytes, graph: SkillGraph
) -> GoalCatalog:
    """Validate presets and aliases, resolving every skill name against the graph."""
    presets = [
        GoalPreset(
            id=raw.id,
            kind=raw.kind,
            title=raw.title,
            text=raw.text,
            requirements=tuple(
                SkillRequirement(
                    skill_id=_resolve(req.skill, graph, f"preset {raw.id!r}"),
                    target_level=req.level,
                    reason=req.reason,
                )
                for req in raw.requirements
            ),
        )
        for raw in _RAW_PRESETS.validate_json(presets_json)
    ]
    aliases = {alias: skill.id for skill in graph for alias in skill.aliases} | {
        alias: _resolve(name, graph, f"alias {alias!r}")
        for alias, name in _RawAliases.model_validate_json(aliases_json).aliases.items()
    }  # the curated file wins over the extension's aliases
    return GoalCatalog(presets, aliases)


def load_goal_catalog(graph: SkillGraph) -> GoalCatalog:
    """The catalog shipped inside the package, in skipwise/data/."""
    data = files("skipwise") / "data"
    return parse_goal_catalog(
        (data / "goal_presets.json").read_bytes(),
        (data / "skill_aliases.json").read_bytes(),
        graph,
    )


def match_skills_in_text(
    text: str, kind: GoalKind, graph: SkillGraph, aliases: Mapping[str, SkillId]
) -> tuple[SkillRequirement, ...]:
    """Every skill whose name or alias appears in the text as a whole word.

    Longer names are matched first and removed from the text, so "React Native" is not
    also read as "React", and "JavaScript" never counts as "Java". Skill names match in
    any case; aliases are case-sensitive, so "Go" counts but "go" does not.
    """
    patterns: list[tuple[str, SkillId, int]] = [
        (skill.name, skill.id, re.IGNORECASE) for skill in graph
    ] + [(alias, skill_id, 0) for alias, skill_id in aliases.items()]
    remaining = text
    found: dict[SkillId, str] = {}
    for phrase, skill_id, flags in sorted(patterns, key=lambda p: len(p[0]), reverse=True):
        pattern = re.compile(rf"(?<![\w.]){re.escape(phrase)}(?!\w)", flags)
        if pattern.search(remaining):
            found.setdefault(skill_id, phrase)
            remaining = pattern.sub(" ", remaining)
    target = DEFAULT_TARGET[kind]
    return tuple(
        SkillRequirement(
            skill_id=skill_id,
            target_level=target,
            reason=f"Your goal mentions {graph.get(skill_id).name}.",
        )
        for skill_id in sorted(found)
    )


def read_goal(goal: Goal, graph: SkillGraph, catalog: GoalCatalog) -> GoalReading:
    """Deterministic goal reading, with the kind's default preset as the safety net."""
    matched = match_skills_in_text(goal.text, goal.kind, graph, catalog.aliases)
    if matched:
        return GoalReading(
            requirements=matched,
            source=GoalSource.MATCHED,
            note=f"Found {len(matched)} skill(s) by name in your goal.",
        )
    preset = catalog.default_for(goal.kind)
    return GoalReading(
        requirements=preset.requirements,
        source=GoalSource.PRESET,
        note=f"No known skill names in your goal, so the example {preset.title!r} is used.",
    )


def merge_requirements(requirements: Sequence[SkillRequirement]) -> tuple[SkillRequirement, ...]:
    """One requirement per skill, keeping the highest target level (first seen wins ties)."""
    best: dict[SkillId, SkillRequirement] = {}
    for req in requirements:
        current = best.get(req.skill_id)
        if current is None or req.target_level > current.target_level:
            best[req.skill_id] = req
    return tuple(best.values())
