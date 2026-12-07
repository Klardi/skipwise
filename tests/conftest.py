"""Shared fixtures: the real skill graph from the starter kit, loaded once per test session."""

from pathlib import Path

import pytest

from skipwise.domain.skills import SkillGraph, load_skill_graph

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def graph() -> SkillGraph:
    return load_skill_graph(REPO_ROOT / "skills.json")
