"""Shared fixtures: the real skill graph from the starter kit, loaded once per test session."""

from pathlib import Path

import pytest

from skipwise.domain.skills import SkillGraph, load_skill_graph

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def no_real_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never reach the real API, even when the developer's shell has a key."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


@pytest.fixture(scope="session")
def graph() -> SkillGraph:
    return load_skill_graph(REPO_ROOT / "skills.json")
