"""Skill graph: loading, validation and lookups."""

import pytest
from pydantic import ValidationError

from skipwise.domain.levels import SkillLevel
from skipwise.domain.skills import (
    InvalidSkillGraphError,
    SkillGraph,
    UnknownSkillError,
    parse_skill_graph,
)

FASTAPI, PYTHON, LARAVEL, PHP = 430, 75, 4, 1


def test_real_graph_loads_all_skills(graph: SkillGraph) -> None:
    assert len(graph) == 100
    assert PYTHON in graph


def test_parent_children_and_ancestors(graph: SkillGraph) -> None:
    assert graph.parent(FASTAPI) == graph.get(PYTHON)
    assert graph.parent(PYTHON) is None
    assert graph.get(FASTAPI) in graph.children(PYTHON)
    assert [s.id for s in graph.ancestors(LARAVEL)] == [PHP]
    assert graph.depth(LARAVEL) == 1


def test_ancestors_run_parent_first_root_last(graph: SkillGraph) -> None:
    express = graph.find_by_name("Express.js")
    assert express is not None
    assert [s.name for s in graph.ancestors(express.id)] == ["Node.js", "JavaScript"]


@pytest.mark.parametrize("name", ["fastapi", "  FastAPI ", "FASTAPI"])
def test_find_by_name_ignores_case_and_whitespace(graph: SkillGraph, name: str) -> None:
    found = graph.find_by_name(name)
    assert found is not None
    assert found.id == FASTAPI


def test_find_by_name_returns_none_for_unknown(graph: SkillGraph) -> None:
    assert graph.find_by_name("COBOL") is None


def test_unknown_id_raises_specific_error(graph: SkillGraph) -> None:
    with pytest.raises(UnknownSkillError, match="unknown skill id: 999999"):
        graph.get(999999)


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (
            '[{"id": 1, "name": "A", "parent_id": null},'
            ' {"id": 1, "name": "B", "parent_id": null}]',
            "duplicate skill id",
        ),
        ('[{"id": 1, "name": "A", "parent_id": 7}]', "unknown parent"),
        (
            '[{"id": 1, "name": "A", "parent_id": 2}, {"id": 2, "name": "B", "parent_id": 1}]',
            "cycle",
        ),
    ],
)
def test_invalid_graphs_are_rejected(raw: str, message: str) -> None:
    with pytest.raises(InvalidSkillGraphError, match=message):
        parse_skill_graph(raw)


def test_malformed_json_fails_validation() -> None:
    with pytest.raises(ValidationError):
        parse_skill_graph('[{"id": "not-a-number", "name": "A"}]')


def test_level_labels() -> None:
    assert SkillLevel.WORKING.label == "Working"
    assert SkillLevel(0) is SkillLevel.NONE


def test_search_ranks_prefix_matches_first(graph: SkillGraph) -> None:
    assert [s.name for s in graph.search("java")] == ["Java", "JavaScript"]
    assert [s.name for s in graph.search("SQL")][:2] == ["SQL", "SQLite"]
    assert "PostgreSQL" in [s.name for s in graph.search("sql")]


@pytest.mark.parametrize("query", ["", "   ", "zzzz"])
def test_search_with_nothing_to_find(graph: SkillGraph, query: str) -> None:
    assert graph.search(query) == []


def test_search_respects_the_limit(graph: SkillGraph) -> None:
    assert len(graph.search("a", limit=5)) == 5
