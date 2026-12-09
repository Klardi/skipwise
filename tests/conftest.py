"""Shared fixtures: the real skill graph from the starter kit, loaded once per test session."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from skipwise.config import Settings
from skipwise.domain.skills import SkillGraph, load_skill_graph

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True, scope="session")
def no_real_api_key() -> Iterator[None]:
    """Tests never reach the real API, even when the developer's shell or .env has a key.

    Session-scoped, so it is in place before module-scoped fixtures build their apps.
    """
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("ANTHROPIC_API_KEY", raising=False)
        for name in [n for n in os.environ if n.startswith("SKIPWISE_")]:
            patch.delenv(name)
        patch.setitem(Settings.model_config, "env_file", None)
        patch.setenv("SKIPWISE_ALLOWED_HOSTS", '["127.0.0.1", "localhost", "testserver"]')
        yield


@pytest.fixture(scope="session")
def graph() -> SkillGraph:
    return load_skill_graph(REPO_ROOT / "skills.json")
