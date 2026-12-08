"""Gap analysis: prerequisites, user edits, met requirements and transfer."""

import pytest

from skipwise.domain.gaps import (
    GapAdjustments,
    GapGroup,
    GapOrigin,
    GapStatus,
    analyze_gaps,
    join_names,
    prerequisite_level,
)
from skipwise.domain.goals import SkillRequirement
from skipwise.domain.skills import SkillGraph
from skipwise.domain.transfer import TransferPairs, TransferVia, load_transfer_pairs

PHP, LARAVEL, PYTHON, FASTAPI, DJANGO, DOCKER = 1, 4, 75, 430, 57, 13
JS_PHP_DEV = {PHP: 4, LARAVEL: 4}
NO_EDITS = GapAdjustments()


@pytest.fixture(scope="module")
def pairs(graph: SkillGraph) -> TransferPairs:
    return load_transfer_pairs(graph)


def req(skill_id: int, level: int) -> SkillRequirement:
    return SkillRequirement(skill_id=skill_id, target_level=level, reason="test")


def test_graph_parent_becomes_a_prerequisite_gap(graph: SkillGraph, pairs: TransferPairs) -> None:
    analysis = analyze_gaps({}, [req(FASTAPI, 3)], NO_EDITS, graph, pairs)
    python, fastapi = analysis.gaps  # foundations first
    assert (python.name, python.origin, python.target_level) == (
        "Python",
        GapOrigin.PREREQUISITE,
        2,
    )
    assert python.reason == "Foundation for FastAPI."
    assert (fastapi.name, fastapi.origin, fastapi.status) == (
        "FastAPI",
        GapOrigin.GOAL,
        GapStatus.MISSING,
    )


def test_goal_level_beats_prerequisite_level(graph: SkillGraph, pairs: TransferPairs) -> None:
    analysis = analyze_gaps({}, [req(FASTAPI, 3), req(PYTHON, 4)], NO_EDITS, graph, pairs)
    python = next(g for g in analysis.gaps if g.skill_id == PYTHON)
    assert (python.target_level, python.origin) == (4, GapOrigin.GOAL)


def test_direct_ask_keeps_its_origin_and_reason_on_a_tie(
    graph: SkillGraph, pairs: TransferPairs
) -> None:
    """FastAPI at 3 needs Python at 2; the goal also asks for Python at 2, listed later."""
    goal = [req(FASTAPI, 3), SkillRequirement(skill_id=PYTHON, target_level=2, reason="Asked.")]
    analysis = analyze_gaps({}, goal, NO_EDITS, graph, pairs)
    python = next(g for g in analysis.gaps if g.skill_id == PYTHON)
    assert (python.origin, python.reason) == (GapOrigin.GOAL, "Asked.")


def test_direct_ask_keeps_its_reason_when_a_higher_prerequisite_wins(
    graph: SkillGraph, pairs: TransferPairs
) -> None:
    """FastAPI at 5 needs Python at 4; the goal asks for Python at only 2."""
    goal = [req(FASTAPI, 5), SkillRequirement(skill_id=PYTHON, target_level=2, reason="Asked.")]
    analysis = analyze_gaps({}, goal, NO_EDITS, graph, pairs)
    python = next(g for g in analysis.gaps if g.skill_id == PYTHON)
    assert (python.target_level, python.origin, python.reason) == (4, GapOrigin.GOAL, "Asked.")


def test_skills_at_target_are_met_not_gaps(graph: SkillGraph, pairs: TransferPairs) -> None:
    analysis = analyze_gaps({PYTHON: 4, FASTAPI: 1}, [req(FASTAPI, 3)], NO_EDITS, graph, pairs)
    assert [m.name for m in analysis.met] == ["Python"]
    (fastapi,) = analysis.gaps
    assert fastapi.status is GapStatus.PARTIAL


def test_transfer_is_attached_to_gaps(graph: SkillGraph, pairs: TransferPairs) -> None:
    analysis = analyze_gaps(JS_PHP_DEV, [req(FASTAPI, 3)], NO_EDITS, graph, pairs)
    by_name = {g.name: g for g in analysis.gaps}
    assert [(t.name, t.via) for t in by_name["Python"].transfer] == [
        ("PHP", TransferVia.CROSS_STACK)
    ]
    assert [t.name for t in by_name["FastAPI"].transfer] == ["Laravel"]


def test_removed_skill_and_its_branch_drop_out(graph: SkillGraph, pairs: TransferPairs) -> None:
    edits = NO_EDITS.remove(PYTHON)
    analysis = analyze_gaps({}, [req(FASTAPI, 3), req(PYTHON, 4)], edits, graph, pairs)
    assert [g.name for g in analysis.gaps] == ["FastAPI"]


def test_added_skill_shows_up_with_its_origin(graph: SkillGraph, pairs: TransferPairs) -> None:
    edits = NO_EDITS.add(req(DOCKER, 2))
    analysis = analyze_gaps({}, [req(PYTHON, 3)], edits, graph, pairs)
    docker = next(g for g in analysis.gaps if g.skill_id == DOCKER)
    assert docker.origin is GapOrigin.ADDED


def test_adding_undoes_a_removal_and_back() -> None:
    edits = NO_EDITS.remove(DOCKER).add(req(DOCKER, 2))
    assert DOCKER not in edits.removed
    assert [r.skill_id for r in edits.added] == [DOCKER]
    edits = edits.remove(DOCKER)
    assert (edits.added, edits.removed) == ((), frozenset({DOCKER}))


@pytest.mark.parametrize(("child", "parent"), [(1, 2), (2, 2), (3, 2), (4, 3), (5, 4)])
def test_prerequisite_level(child: int, parent: int) -> None:
    assert prerequisite_level(child) == parent


def test_prerequisite_names_every_skill_that_needs_it(
    graph: SkillGraph, pairs: TransferPairs
) -> None:
    analysis = analyze_gaps({}, [req(FASTAPI, 3), req(DJANGO, 3)], NO_EDITS, graph, pairs)
    python = next(g for g in analysis.gaps if g.skill_id == PYTHON)
    assert python.needed_for == ("Django", "FastAPI")
    assert python.reason == "Foundation for Django and FastAPI."


def test_direct_ask_also_records_what_depends_on_it(
    graph: SkillGraph, pairs: TransferPairs
) -> None:
    analysis = analyze_gaps({}, [req(PYTHON, 4), req(FASTAPI, 3)], NO_EDITS, graph, pairs)
    python = next(g for g in analysis.gaps if g.skill_id == PYTHON)
    assert (python.origin, python.reason, python.needed_for) == (
        GapOrigin.GOAL,
        "test",
        ("FastAPI",),
    )


def test_gaps_are_grouped_by_head_start_then_level(graph: SkillGraph, pairs: TransferPairs) -> None:
    known = {LARAVEL: 4, DOCKER: 1}
    goal = [req(FASTAPI, 3), req(DOCKER, 3), req(PYTHON, 3)]
    groups = analyze_gaps(known, goal, NO_EDITS, graph, pairs).grouped()
    assert [g.name for g in groups[GapGroup.HEAD_START]] == ["FastAPI"]
    assert [g.name for g in groups[GapGroup.PARTIAL]] == ["Docker"]
    assert [g.name for g in groups[GapGroup.MISSING]] == ["Python"]
    assert list(groups) == [GapGroup.MISSING, GapGroup.PARTIAL, GapGroup.HEAD_START]


@pytest.mark.parametrize(
    ("names", "joined"),
    [([], ""), (["A"], "A"), (["A", "B"], "A and B"), (["A", "B", "C"], "A, B and C")],
)
def test_join_names(names: list[str], joined: str) -> None:
    assert join_names(names) == joined
