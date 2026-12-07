"""Goals: the text matcher, the preset fallback and the shipped catalog."""

import pytest
from pydantic import ValidationError

from skipwise.domain.goals import (
    DEFAULT_TARGET,
    Goal,
    GoalCatalog,
    GoalKind,
    GoalSource,
    SkillRequirement,
    UnknownCatalogSkillError,
    load_goal_catalog,
    match_skills_in_text,
    merge_requirements,
    parse_goal_catalog,
    read_goal,
)
from skipwise.domain.levels import SkillLevel
from skipwise.domain.skills import SkillGraph


@pytest.fixture(scope="module")
def catalog(graph: SkillGraph) -> GoalCatalog:
    return load_goal_catalog(graph)


def names(reqs: tuple[SkillRequirement, ...], graph: SkillGraph) -> set[str]:
    return {graph.get(r.skill_id).name for r in reqs}


def test_matches_skill_names_case_insensitively(graph: SkillGraph, catalog: GoalCatalog) -> None:
    found = match_skills_in_text(
        "We use fastapi and PostgreSQL.", GoalKind.ROLE, graph, catalog.aliases
    )
    assert names(found, graph) == {"FastAPI", "PostgreSQL"}


def test_longer_names_win_over_names_inside_them(graph: SkillGraph, catalog: GoalCatalog) -> None:
    found = match_skills_in_text(
        "React Native apps, JavaScript, Azure DevOps", GoalKind.ROLE, graph, catalog.aliases
    )
    assert names(found, graph) == {"React Native", "JavaScript", "Azure DevOps"}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("I want to move to Go", {"Golang"}),
        ("Postgres and K8s", {"PostgreSQL", "Kubernetes"}),
        ("let's go and explore", set()),  # aliases are case-sensitive
        ("Node.js and Node", {"Node.js"}),
    ],
)
def test_aliases(graph: SkillGraph, catalog: GoalCatalog, text: str, expected: set[str]) -> None:
    assert names(match_skills_in_text(text, GoalKind.STACK, graph, catalog.aliases), graph) == (
        expected
    )


def test_symbols_in_names_match_as_whole_words(graph: SkillGraph, catalog: GoalCatalog) -> None:
    found = match_skills_in_text("C#, C++ and .NET Core", GoalKind.ROLE, graph, catalog.aliases)
    assert names(found, graph) == {"C#", "C++", ".NET Core"}


@pytest.mark.parametrize("kind", list(GoalKind))
def test_target_level_depends_on_goal_kind(
    graph: SkillGraph, catalog: GoalCatalog, kind: GoalKind
) -> None:
    (req,) = match_skills_in_text("Docker", kind, graph, catalog.aliases)
    assert req.target_level == DEFAULT_TARGET[kind]


def test_read_goal_uses_matches_when_there_are_some(
    graph: SkillGraph, catalog: GoalCatalog
) -> None:
    reading = read_goal(Goal(kind=GoalKind.PROJECT, text="A Flask app"), graph, catalog)
    assert reading.source is GoalSource.MATCHED
    assert names(reading.requirements, graph) == {"Flask"}
    assert reading.requirements[0].target_level == SkillLevel.BEGINNER


@pytest.mark.parametrize("text", ["", "something I can't name yet"])
def test_read_goal_falls_back_to_the_kinds_default_preset(
    graph: SkillGraph, catalog: GoalCatalog, text: str
) -> None:
    reading = read_goal(Goal(kind=GoalKind.STACK, text=text), graph, catalog)
    assert reading.source is GoalSource.PRESET
    assert reading.requirements == catalog.default_for(GoalKind.STACK).requirements


def test_every_kind_has_presets(catalog: GoalCatalog) -> None:
    for kind in GoalKind:
        assert len(catalog.for_kind(kind)) >= 2


def test_each_preset_text_mentions_every_skill_it_requires(
    graph: SkillGraph, catalog: GoalCatalog
) -> None:
    """Pasting a preset's text must find at least the skills the preset lists."""
    for preset in catalog.presets:
        found = match_skills_in_text(preset.text, preset.kind, graph, catalog.aliases)
        assert names(preset.requirements, graph) <= names(found, graph), preset.id


def test_catalog_rejects_unknown_skill_names(graph: SkillGraph) -> None:
    presets = (
        '[{"id": "x", "kind": "role", "title": "X", "text": "",'
        ' "requirements": [{"skill": "COBOL", "level": 3}]}]'
    )
    with pytest.raises(UnknownCatalogSkillError, match="COBOL"):
        parse_goal_catalog(presets, '{"aliases": {}}', graph)


def test_catalog_needs_a_preset_for_every_kind(graph: SkillGraph) -> None:
    presets = (
        '[{"id": "x", "kind": "role", "title": "X", "text": "",'
        ' "requirements": [{"skill": "Python", "level": 3}]}]'
    )
    with pytest.raises(ValueError, match="project"):
        parse_goal_catalog(presets, '{"aliases": {}}', graph)


def test_goal_rejects_unknown_kind() -> None:
    with pytest.raises(ValidationError):
        Goal.model_validate({"kind": "hobby", "text": "x"})


def test_merge_keeps_highest_target_per_skill() -> None:
    merged = merge_requirements(
        [
            SkillRequirement(skill_id=1, target_level=2, reason="a"),
            SkillRequirement(skill_id=1, target_level=4, reason="b"),
            SkillRequirement(skill_id=2, target_level=3),
        ]
    )
    assert {(r.skill_id, r.target_level, r.reason) for r in merged} == {(1, 4, "b"), (2, 3, "")}
