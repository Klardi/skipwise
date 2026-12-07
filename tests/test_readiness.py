"""Readiness: percent, savings split and the ready-by date."""

from datetime import date

import pytest

from skipwise.domain.gaps import GapAdjustments, GapAnalysis, analyze_gaps
from skipwise.domain.goals import SkillRequirement
from skipwise.domain.path import build_path
from skipwise.domain.progress import TrackedStep, mark, track
from skipwise.domain.readiness import assess, hours_from_zero
from skipwise.domain.skills import SkillGraph
from skipwise.domain.transfer import TransferPairs, load_transfer_pairs

PHP, LARAVEL, PYTHON, FASTAPI = 1, 4, 75, 430
TODAY = date(2026, 12, 7)
GOAL = [SkillRequirement(skill_id=FASTAPI, target_level=3)]


@pytest.fixture(scope="module")
def pairs(graph: SkillGraph) -> TransferPairs:
    return load_transfer_pairs(graph)


def scenario(
    known: dict[int, int], years: int, graph: SkillGraph, pairs: TransferPairs
) -> tuple[GapAnalysis, tuple[TrackedStep, ...]]:
    analysis = analyze_gaps(known, GOAL, GapAdjustments(), graph, pairs)
    return analysis, track(build_path(analysis.gaps, graph, years_experience=years))


def test_newcomer_starts_at_zero(graph: SkillGraph, pairs: TransferPairs) -> None:
    analysis, steps = scenario({}, 0, graph, pairs)
    r = assess(analysis, steps, years_experience=0, hours_per_week=10, today=TODAY)
    assert hours_from_zero(analysis) == 31 + 11  # FastAPI to Working, Python to Beginner
    assert (r.percent, r.hours_left, r.hours_saved) == (0, 42, 0)
    assert (r.weeks_left, r.ready_by) == (5, date(2027, 1, 6))  # 42 h at 10 h/week = 29.4 days


def test_transfer_and_experience_raise_readiness(graph: SkillGraph, pairs: TransferPairs) -> None:
    analysis, steps = scenario({PHP: 4, LARAVEL: 4}, 8, graph, pairs)
    r = assess(analysis, steps, years_experience=8, hours_per_week=10, today=TODAY)
    assert r.percent > 0
    assert r.saved_by_transfer > 0
    assert r.saved_by_experience > 0
    assert r.hours_left == r.hours_from_zero - r.hours_saved


def test_finished_steps_count(graph: SkillGraph, pairs: TransferPairs) -> None:
    analysis, steps = scenario({}, 0, graph, pairs)
    done = mark(steps, PYTHON, done=True)
    r = assess(analysis, done, years_experience=0, hours_per_week=6, today=TODAY)
    assert (r.hours_left, r.percent) == (31, 26)


def test_nothing_left_means_ready_today(graph: SkillGraph, pairs: TransferPairs) -> None:
    analysis, steps = scenario({PYTHON: 4, FASTAPI: 4}, 0, graph, pairs)
    r = assess(analysis, steps, years_experience=0, hours_per_week=6, today=TODAY)
    assert (r.percent, r.weeks_left, r.ready_by) == (100, 0, TODAY)
