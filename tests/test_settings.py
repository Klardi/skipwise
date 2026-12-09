"""The Settings page (D22, D23): the key is masked, verified, local-only and kept in .env."""

import logging
import stat
from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest
from anthropic import DefaultHttpxClient
from fastapi.testclient import TestClient
from pydantic import SecretStr

from skipwise.agent.keys import KeyCheck, verify_key
from skipwise.agent.llm import AnthropicLlm, UnavailableLlm
from skipwise.config import Settings
from skipwise.services import connection
from skipwise.services.connection import KEY_VAR, key_hint, write_env
from skipwise.web.app import create_app
from tests.conftest import REPO_ROOT

OLD_KEY = "fake-test-key-old-000000000000AAAA"
NEW_KEY = "fake-test-key-new-111111111111BBBB"
BAD_KEY = "fake-test-key-bad-222222222222CCCC"
HX = {"HX-Request": "true"}
LOCAL = ("127.0.0.1", 50000)
BASE = "http://127.0.0.1:8000"


def fake_verify(key: SecretStr, model: str) -> KeyCheck:
    """Accepts any key except BAD_KEY, and any model except Haiku."""
    if key.get_secret_value() == BAD_KEY:
        return KeyCheck(ok=False, reason="the API rejected this key")
    return KeyCheck(ok=model != "claude-haiku-5-5", reason=f"checked {model}")


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / ".env"
    path.write_text(f"# local settings\nSKIPWISE_LOG_LEVEL=INFO\n{KEY_VAR}={OLD_KEY}\n")
    return path


def make_client(env_file: Path, *, client: tuple[str, int] = LOCAL, base: str = BASE) -> TestClient:
    settings = Settings(
        database_url="sqlite://",
        skills_path=REPO_ROOT / "skills.json",
        env_path=env_file,
        ANTHROPIC_API_KEY=SecretStr(OLD_KEY),
    )
    return TestClient(create_app(settings), client=client, base_url=base)


@pytest.fixture
def web(env_file: Path) -> Iterator[TestClient]:
    with make_client(env_file) as client:
        client.app.state.verify_key = fake_verify  # type: ignore[attr-defined]
        yield client


# ---------- the .env writer ----------


def test_write_env_replaces_adds_and_removes_keeping_other_lines(env_file: Path) -> None:
    write_env(env_file, {KEY_VAR: NEW_KEY, "SKIPWISE_LLM_MODEL": "claude-sonnet-5-5"})
    assert env_file.read_text().splitlines() == [
        "# local settings",
        "SKIPWISE_LOG_LEVEL=INFO",
        f"{KEY_VAR}={NEW_KEY}",
        "SKIPWISE_LLM_MODEL=claude-sonnet-5-5",
    ]
    write_env(env_file, {KEY_VAR: None})
    assert KEY_VAR not in env_file.read_text()
    assert "SKIPWISE_LOG_LEVEL=INFO" in env_file.read_text()


def test_write_env_is_owner_only_and_drops_duplicates(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text(f"export {KEY_VAR}=a\n{KEY_VAR}=b\n")
    path.chmod(0o644)
    write_env(path, {KEY_VAR: NEW_KEY})
    assert path.read_text() == f"{KEY_VAR}={NEW_KEY}\n"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert not (tmp_path / ".env.tmp").exists()


@pytest.mark.parametrize(
    ("key", "hint"),
    [
        (None, None),
        (SecretStr(""), None),
        (SecretStr("short"), "••••••••"),
        (SecretStr(OLD_KEY), "••••••••AAAA"),
    ],
)
def test_key_hint_shows_at_most_four_characters(key: SecretStr | None, hint: str | None) -> None:
    assert key_hint(key) == hint


def test_a_rejected_key_writes_nothing(env_file: Path) -> None:
    settings = Settings(env_path=env_file, ANTHROPIC_API_KEY=SecretStr(OLD_KEY))
    before = env_file.read_text()
    with pytest.raises(connection.KeyRejectedError, match="rejected"):
        connection.save_key(settings, SecretStr(BAD_KEY), fake_verify)
    assert env_file.read_text() == before


# ---------- the page ----------


def test_the_page_shows_only_a_masked_hint(web: TestClient) -> None:
    html = web.get("/settings").text
    assert "••••••••AAAA" in html
    assert OLD_KEY not in html
    assert 'type="password"' in html
    assert "Replace key" in html  # the key field sits behind a disclosure once a key is set


def test_every_page_links_to_settings_without_showing_the_key(web: TestClient) -> None:
    html = web.get("/").text
    assert 'href="/settings"' in html
    assert OLD_KEY not in html
    assert "AAAA" not in html


def test_saving_a_good_key_stores_it_and_swaps_the_ai_live(
    web: TestClient, env_file: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    response = web.post("/settings/key", data={"api_key": NEW_KEY}, headers=HX)
    assert response.status_code == 200
    assert "Key verified and saved" in response.text
    assert "••••••••BBBB" in response.text
    assert NEW_KEY not in response.text
    assert f"{KEY_VAR}={NEW_KEY}" in env_file.read_text()
    state = web.app.state  # type: ignore[attr-defined]
    assert isinstance(state.llm, AnthropicLlm)
    assert state.settings.anthropic_api_key.get_secret_value() == NEW_KEY
    assert NEW_KEY not in caplog.text
    assert OLD_KEY not in caplog.text


def test_a_rejected_key_keeps_the_old_one_working(web: TestClient, env_file: Path) -> None:
    response = web.post("/settings/key", data={"api_key": BAD_KEY}, headers=HX)
    assert response.status_code == 400
    assert "Not saved: the API rejected this key" in response.text
    assert BAD_KEY not in response.text
    assert f"{KEY_VAR}={OLD_KEY}" in env_file.read_text()
    assert web.app.state.settings.anthropic_api_key.get_secret_value() == OLD_KEY  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "value", ["short", "sk-ant with spaces 000000000000", "sk-ant-x\nEVIL=1-00000000000"]
)
def test_malformed_keys_are_refused_and_never_echoed(
    web: TestClient, env_file: Path, value: str
) -> None:
    before = env_file.read_text()
    response = web.post("/settings/key", data={"api_key": value}, headers=HX)
    assert response.status_code == 422
    assert value not in response.text
    assert env_file.read_text() == before


def test_removing_the_key_turns_the_ai_off(web: TestClient, env_file: Path) -> None:
    response = web.post("/settings/key/remove", headers=HX)
    assert "Key removed" in response.text
    assert "Not set" in response.text
    assert KEY_VAR not in env_file.read_text()
    assert isinstance(web.app.state.llm, UnavailableLlm)  # type: ignore[attr-defined]


def test_the_switch_and_model_are_saved_and_a_new_model_is_checked(
    web: TestClient, env_file: Path
) -> None:
    web.post("/settings/ai", data={"model": "claude-sonnet-5-5"}, headers=HX)  # unticked: off
    assert "SKIPWISE_LLM_ENABLED=false" in env_file.read_text()
    assert isinstance(web.app.state.llm, UnavailableLlm)  # type: ignore[attr-defined]
    web.post("/settings/ai", data={"enabled": "true", "model": "claude-sonnet-5-5"}, headers=HX)
    assert web.app.state.llm.model == "claude-sonnet-5-5"  # type: ignore[attr-defined]
    refused = web.post(
        "/settings/ai", data={"enabled": "true", "model": "claude-haiku-5-5"}, headers=HX
    )
    assert refused.status_code == 400  # the fake key check refuses this model
    assert "SKIPWISE_LLM_MODEL=claude-sonnet-5-5" in env_file.read_text()


def test_plain_form_posts_redirect_back_to_settings(web: TestClient) -> None:
    response = web.post("/settings/key", data={"api_key": NEW_KEY}, follow_redirects=False)
    assert (response.status_code, response.headers["location"]) == (303, "/settings")


# ---------- protection ----------


@pytest.mark.parametrize(
    ("client", "base"),
    [
        (("192.168.1.20", 50000), BASE),  # another machine on the network
        (LOCAL, "http://attacker.example:8000"),  # DNS rebinding: a foreign Host header
    ],
)
def test_settings_answer_only_on_this_machine(
    env_file: Path, client: tuple[str, int], base: str
) -> None:
    with make_client(env_file, client=client, base=base) as web:
        assert web.get("/settings").status_code == 403
        assert web.post("/settings/key/remove").status_code == 403
    assert KEY_VAR in env_file.read_text()


def test_another_site_cannot_post_to_settings(web: TestClient, env_file: Path) -> None:
    response = web.post(
        "/settings/key/remove",
        headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"},
    )
    assert response.status_code == 403
    assert KEY_VAR in env_file.read_text()


# ---------- the real check, against a mocked HTTP transport ----------


@pytest.mark.parametrize(
    ("status", "ok", "reason"),
    [
        (200, True, "works with"),
        (401, False, "rejected this key"),
        (403, False, "no access to"),
        (404, False, "not available to this key"),
        (500, False, "answered 500"),
    ],
)
def test_verify_key_turns_every_api_answer_into_a_reason(
    status: int, ok: bool, reason: str
) -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        body = {
            "type": "model",
            "id": "claude-opus-5-5",
            "display_name": "x",
            "created_at": "2026-01-01T00:00:00Z",
        }
        error = {"type": "error", "error": {"type": "x", "message": "no"}}
        return httpx2.Response(status, json=body if status == 200 else error)

    check = verify_key(
        SecretStr(NEW_KEY),
        model="claude-opus-5-5",
        timeout=5,
        http_client=DefaultHttpxClient(transport=httpx2.MockTransport(handler)),
    )
    assert (check.ok, reason in check.reason) == (ok, True)
    assert NEW_KEY not in check.reason
    assert seen[0].url.path == "/v1/models/claude-opus-5-5"  # a free lookup, not a message


def test_verify_key_reports_an_unreachable_api() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("down", request=request)

    check = verify_key(
        SecretStr(NEW_KEY),
        model="claude-opus-5-5",
        timeout=5,
        http_client=DefaultHttpxClient(transport=httpx2.MockTransport(handler)),
    )
    assert (check.ok, check.reason) == (False, "could not reach the API; check the connection")
