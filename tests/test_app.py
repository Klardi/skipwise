"""App-level behaviour: health, cross-site POST refusal, unexpected errors, settings paths."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from skipwise.config import PROJECT_ROOT, Settings
from skipwise.db.repository import make_engine
from skipwise.web.app import create_app
from tests.conftest import REPO_ROOT


@pytest.fixture
def client() -> Iterator[TestClient]:
    settings = Settings(database_url="sqlite://", skills_path=REPO_ROOT / "skills.json")
    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        yield client


def test_health_checks_the_database(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


@pytest.mark.parametrize(
    "headers",
    [{"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"}],
)
def test_cross_site_posts_are_refused(client: TestClient, headers: dict[str, str]) -> None:
    response = client.post("/demo", headers=headers)
    assert response.status_code == 403
    assert client.get("/").text.count("Demo:") == 0


@pytest.mark.parametrize(
    "headers",
    [{}, {"Origin": "http://testserver"}, {"Sec-Fetch-Site": "same-origin"}],
)
def test_same_site_posts_pass(client: TestClient, headers: dict[str, str]) -> None:
    assert client.post("/demo", headers=headers).status_code == 200


def test_an_unexpected_error_is_logged_and_shown_as_a_toast(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def explode(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("skipwise.services.demo.seed_demo_profiles", explode)
    response = client.post("/demo", headers={"HX-Request": "true"})
    assert response.status_code == 500
    assert "It has been logged" in response.text
    assert "boom" not in response.text  # internals never reach the page
    assert any("unhandled error" in r.message for r in caplog.records)


def test_default_paths_do_not_depend_on_the_working_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings()
    assert settings.skills_path == PROJECT_ROOT / "skills.json"
    assert settings.skills_path.is_file()


def test_file_databases_use_wal(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite:///{tmp_path / 'x.db'}")
    with engine.connect() as connection:
        mode = connection.exec_driver_sql("PRAGMA journal_mode").scalar()
    assert mode == "wal"


def test_tests_never_read_the_developers_env_file() -> None:
    assert Settings().anthropic_api_key is None
