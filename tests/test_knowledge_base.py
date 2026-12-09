"""The extended knowledge base (D24): platforms beyond the organisers' 100 skills."""

import json
from pathlib import Path

import pytest

from skipwise.agent.rules import understand_by_rules
from skipwise.domain.goals import Goal, GoalKind
from skipwise.domain.path import estimate_hours
from skipwise.domain.skills import (
    InvalidSkillGraphError,
    Skill,
    SkillGraph,
    SkillKind,
    SkillSize,
    parse_skill_graph,
)
from skipwise.services.knowledge import EXTENSION, Knowledge, load_knowledge

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def kb() -> Knowledge:
    return load_knowledge(REPO_ROOT / "skills.json")


def skill(graph: SkillGraph, name: str) -> Skill:
    return next(s for s in graph if s.name == name)


def names(kb: Knowledge, text: str) -> set[str]:
    found = understand_by_rules(Goal(kind=GoalKind.ROLE, text=text), kb.graph, kb.catalog)
    return {kb.graph.get(s.skill_id).name for s in found.skills}


def test_the_organisers_skills_keep_their_ids(kb: Knowledge) -> None:
    for raw in json.loads((REPO_ROOT / "skills.json").read_text()):
        assert kb.graph.get(raw["id"]).name == raw["name"]


@pytest.mark.parametrize(
    "name",
    [
        "Shopify",
        "Liquid",
        "SwiftUI",
        "Jetpack Compose",
        "Kotlin Multiplatform",
        "Salesforce",
        "Unity",
        "Rust",
    ],
)
def test_platforms_and_stacks_beyond_the_100_are_known(kb: Knowledge, name: str) -> None:
    assert skill(kb.graph, name).history


def test_a_category_parent_is_not_a_prerequisite(kb: Knowledge) -> None:
    shopify = skill(kb.graph, "Shopify")
    parent = kb.graph.parent(shopify.id)
    assert parent is not None
    assert parent.is_category
    assert parent not in kb.graph.prerequisites(shopify.id)


def test_prerequisites_follow_the_parent_and_builds_on(kb: Knowledge) -> None:
    prerequisites = {s.name for s in kb.graph.prerequisites(skill(kb.graph, "SwiftUI").id)}
    assert {"iOS", "Swift"} <= prerequisites


def test_a_skipped_skill_hides_what_is_only_reached_through_it(kb: Knowledge) -> None:
    swiftui = skill(kb.graph, "SwiftUI")
    ios = skill(kb.graph, "iOS")
    left = kb.graph.prerequisites(swiftui.id, skip=frozenset({ios.id}))
    assert ios not in left


def test_related_skills_are_linked_both_ways(kb: Knowledge) -> None:
    for s in kb.graph:
        for other in s.related:
            assert s.id in kb.graph.related(other)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Shopify developer building Online Store 2.0 themes in Liquid", {"Shopify", "Liquid"}),
        ("iOS engineer with SwiftUI", {"iOS", "SwiftUI"}),
        ("Android: Jetpack Compose and Kotlin", {"Jetpack Compose", "Kotlin"}),
    ],
)
def test_the_rules_read_platform_goals(kb: Knowledge, text: str, expected: set[str]) -> None:
    assert expected <= names(kb, text)


def test_ordinary_words_are_not_read_as_skills(kb: Knowledge) -> None:
    found = names(kb, "Make sure the unity of the team is kept, with a swift rollout.")
    assert not found & {"Make", "Unity", "Swift"}


def test_a_category_is_never_a_requirement(kb: Knowledge) -> None:
    found = understand_by_rules(
        Goal(kind=GoalKind.ROLE, text="E-commerce and backend development role with Shopify"),
        kb.graph,
        kb.catalog,
    )
    assert all(not kb.graph.get(s.skill_id).is_category for s in found.skills)


def test_an_alias_finds_the_skill_in_search(kb: Knowledge) -> None:
    assert skill(kb.graph, "Elasticsearch") in kb.graph.search("ELK")


@pytest.mark.parametrize(
    ("size", "hours"), [(SkillSize.SMALL, 24), (SkillSize.MEDIUM, 40), (SkillSize.LARGE, 60)]
)
def test_a_skills_size_scales_its_hours(size: SkillSize, hours: int) -> None:
    base = estimate_hours(0, 1, has_transfer=False, years_experience=0)
    assert estimate_hours(0, 1, has_transfer=False, years_experience=0, size=size) == round(
        base * hours / 40
    )


def test_every_skill_in_the_extension_resolves() -> None:
    graph = parse_skill_graph((REPO_ROOT / "skills.json").read_bytes(), EXTENSION.read_bytes())
    assert sum(s.kind is not None for s in graph) > 500


def test_an_extension_naming_an_unknown_skill_is_refused() -> None:
    extension = {
        "categories": [],
        "skills": [
            {
                "id": 9001,
                "name": "Imaginary",
                "parent": "Nowhere",
                "kind": SkillKind.TOOL,
                "size": "small",
                "history": "",
            }
        ],
    }
    with pytest.raises(InvalidSkillGraphError, match="Nowhere"):
        parse_skill_graph((REPO_ROOT / "skills.json").read_bytes(), json.dumps(extension))
