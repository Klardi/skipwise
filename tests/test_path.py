"""Learning path: ordering and hour estimates."""

import pytest

from skipwise.domain.gaps import GapAdjustments, analyze_gaps
from skipwise.domain.goals import SkillRequirement
from skipwise.domain.path import base_hours, build_path, estimate_hours, experience_factor
from skipwise.domain.skills import SkillGraph
from skipwise.domain.transfer import TransferPairs, load_transfer_pairs

PHP, LARAVEL, PYTHON, FASTAPI, DJANGO, DOCKER, LINUX = 1, 4, 75, 430, 57, 13, 204


@pytest.fixture(scope="module")
def pairs(graph: SkillGraph) -> TransferPairs:
    return load_transfer_pairs(graph)


def goal(*reqs: tuple[int, int]) -> list[SkillRequirement]:
    return [SkillRequirement(skill_id=s, target_level=lvl) for s, lvl in reqs]


@pytest.mark.parametrize(
    ("years", "factor"), [(0, 1.0), (4, 1.0), (5, 0.85), (9, 0.85), (10, 0.75), (30, 0.75)]
)
def test_experience_factor(years: int, factor: float) -> None:
    assert experience_factor(years) == factor


def test_base_hours_sum_the_levels_climbed() -> None:
    assert base_hours(0, 3) == 3 + 8 + 20
    assert base_hours(2, 4) == 20 + 40
    assert base_hours(3, 3) == 0


def test_transfer_and_experience_both_shorten_estimates() -> None:
    plain = estimate_hours(0, 3, has_transfer=False, years_experience=0)
    assert plain == 31
    assert estimate_hours(0, 3, has_transfer=True, years_experience=0) == 19  # 31 * 0.6
    assert estimate_hours(0, 3, has_transfer=True, years_experience=10) == 14  # * 0.75
    assert estimate_hours(0, 1, has_transfer=True, years_experience=10) == 1  # floor of 1


def test_parents_come_before_children(graph: SkillGraph, pairs: TransferPairs) -> None:
    gaps = analyze_gaps({}, goal((FASTAPI, 3), (DJANGO, 2)), GapAdjustments(), graph, pairs)
    path = build_path(gaps.gaps, graph)
    names = [s.name for s in path]
    assert names[0] == "Python"
    assert set(names[1:]) == {"FastAPI", "Django"}
    assert all(s.requires == (PYTHON,) for s in path[1:])


def test_shortest_unlocked_step_comes_first(graph: SkillGraph, pairs: TransferPairs) -> None:
    gaps = analyze_gaps({}, goal((DOCKER, 4), (LINUX, 1)), GapAdjustments(), graph, pairs)
    assert [s.name for s in build_path(gaps.gaps, graph)] == ["Linux", "Docker"]


def test_a_php_developer_gets_a_shorter_path(graph: SkillGraph, pairs: TransferPairs) -> None:
    """The pitch in one test: PHP and Laravel experience shorten the way to FastAPI."""
    target = goal((FASTAPI, 3))
    newcomer = build_path(analyze_gaps({}, target, GapAdjustments(), graph, pairs).gaps, graph)
    php_dev = build_path(
        analyze_gaps({PHP: 4, LARAVEL: 4}, target, GapAdjustments(), graph, pairs).gaps,
        graph,
        years_experience=8,
    )
    assert sum(s.est_hours for s in php_dev) < sum(s.est_hours for s in newcomer)
    assert all(s.hours_saved > 0 for s in php_dev)
    assert all(s.hours_saved == 0 for s in newcomer)


def test_each_step_says_why_it_is_in_the_path(graph: SkillGraph, pairs: TransferPairs) -> None:
    target = [
        SkillRequirement(skill_id=FASTAPI, target_level=3, reason="Your goal mentions FastAPI."),
        SkillRequirement(skill_id=DJANGO, target_level=2, reason="Your goal mentions Django."),
    ]
    path = build_path(analyze_gaps({}, target, GapAdjustments(), graph, pairs).gaps, graph)
    why = {s.name: s.why for s in path}
    assert why["Python"] == "Foundation for Django and FastAPI."
    assert why["FastAPI"] == "Your goal mentions FastAPI."


def test_a_goal_skill_that_is_also_a_foundation_says_both(
    graph: SkillGraph, pairs: TransferPairs
) -> None:
    target = [
        SkillRequirement(skill_id=PYTHON, target_level=4, reason="Your goal mentions Python."),
        SkillRequirement(skill_id=FASTAPI, target_level=3, reason="Your goal mentions FastAPI."),
    ]
    path = build_path(analyze_gaps({}, target, GapAdjustments(), graph, pairs).gaps, graph)
    assert path[0].why == "Your goal mentions Python. Also the foundation for FastAPI."
