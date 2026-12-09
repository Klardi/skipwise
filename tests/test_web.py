"""Web: the dashboard, with and without HTMX, for capabilities 1 to 4 and no API key."""

import re
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from skipwise.config import Settings
from skipwise.web.app import create_app
from tests.conftest import REPO_ROOT

PHP, LARAVEL, PYTHON, DJANGO, DOCKER = 1, 4, 75, 57, 13
HX = {"HX-Request": "true"}
GOAL = {"kind": "role", "text": "Python backend: FastAPI and Django."}


@pytest.fixture
def client() -> Iterator[TestClient]:
    settings = Settings(database_url="sqlite://", skills_path=REPO_ROOT / "skills.json")
    with TestClient(create_app(settings)) as client:
        yield client


def create(client: TestClient, name: str = "JS/PHP developer", years: int = 8) -> str:
    response = client.post("/profiles", data={"display_name": name, "years_experience": years})
    assert response.status_code == 200
    return str(response.url.path)


@pytest.fixture
def page(client: TestClient) -> str:
    page = create(client)
    client.post(f"{page}/skills", data={"skill_id": PHP, "level": 4})
    client.post(f"{page}/skills", data={"skill_id": LARAVEL, "level": 4})
    client.post(f"{page}/goal", data=GOAL)
    return page


def oob_ids(html: str) -> set[str]:
    return set(re.findall(r'id="([\w-]+)"[^>]*hx-swap-oob="true"', html))


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_home_lists_profiles_and_offers_demo(client: TestClient) -> None:
    assert "Open the demo profiles" in client.get("/").text
    create(client)
    assert "JS/PHP developer" in client.get("/").text


def test_demo_profiles_land_on_a_full_dashboard(client: TestClient) -> None:
    html = client.post("/demo").text
    assert "Demo: JS/PHP developer" in html
    assert "% ready" in html
    assert "Head start" in html
    assert "Demo: newcomer" in client.get("/").text


def test_dashboard_shows_every_capability(client: TestClient, page: str) -> None:
    html = client.get(page).text
    for section in ("Your profile", "Your goal", "The analysis", "Your gaps", "Your path"):
        assert section in html
    assert "Compare goals" in html
    assert "Read by the rules" in html
    assert "transfer + experience" in html
    assert "Ready by" in html
    assert "What we understood" in html  # the analysis panel (D20)
    assert "Requirements analyst" in html
    assert 'class="chip chip-bridge"' in html  # what you already know that helps


def test_htmx_post_returns_only_out_of_band_sections(client: TestClient, page: str) -> None:
    html = client.post(f"{page}/steps/{PYTHON}", data={"done": "true"}, headers=HX).text
    assert "<html" not in html
    assert {
        "headline",
        "skills",
        "compare",
        "gaps",
        "path",
        "changes",
        "goal-reading",
        "analysis",
        "nav",
    } <= oob_ids(html)
    assert "goal" not in oob_ids(html)  # typing in the goal box is never overwritten
    assert "1/3 steps" in html


def test_changing_the_goal_resends_the_goal_form(client: TestClient, page: str) -> None:
    html = client.post(f"{page}/goal", data={"kind": "stack", "text": "move to Go"}, headers=HX)
    assert "goal" in oob_ids(html.text)


def test_live_search_marks_known_skills(client: TestClient, page: str) -> None:
    html = client.get(f"{page}/search", params={"for": "skills", "q": "lar"}).text
    assert "Laravel" in html
    assert "in your profile" in html
    html = client.get(f"{page}/search", params={"for": "gaps", "gq": "dock"}).text
    assert "Docker" in html
    assert f'action="{page}/gaps"' in html


def test_search_works_without_javascript(client: TestClient, page: str) -> None:
    html = client.get(page, params={"q": "docker"}).text
    assert 'class="result-list"' in html
    assert "Docker" in html


def test_gap_edits_and_what_changed(client: TestClient, page: str) -> None:
    html = client.post(f"{page}/gaps/{DJANGO}/remove", headers=HX).text
    assert "Removed by you" in html
    assert "ch-bad" in html
    html = client.post(f"{page}/gaps", data={"skill_id": DOCKER, "level": 2}, headers=HX).text
    assert "ch-neutral" in html


def test_pace_moves_the_ready_by_date(client: TestClient, page: str) -> None:
    def ready_by(html: str) -> str:
        match = re.search(r"<dt>Ready by</dt>\s*<dd>([^<]+)</dd>", html)
        assert match is not None
        return match.group(1)

    slow = ready_by(client.post(f"{page}/pace", data={"hours_per_week": 2}, headers=HX).text)
    fast = ready_by(client.post(f"{page}/pace", data={"hours_per_week": 40}, headers=HX).text)
    assert slow != fast


def test_plain_posts_redirect_with_303(client: TestClient, page: str) -> None:
    response = client.post(
        f"{page}/skills", data={"skill_id": DOCKER, "level": 2}, follow_redirects=False
    )
    assert response.status_code == 303
    assert response.headers["location"] == f"{page}#skills"


@pytest.mark.parametrize(
    "data",
    [
        {"display_name": "", "years_experience": 3},
        {"display_name": "X", "years_experience": 99},
    ],
)
def test_invalid_forms_get_a_422_page(client: TestClient, data: dict[str, object]) -> None:
    response = client.post("/profiles", data=data)
    assert response.status_code == 422
    assert "Please check" in response.text


def test_htmx_errors_come_back_as_a_toast(client: TestClient, page: str) -> None:
    response = client.post(f"{page}/pace", data={"hours_per_week": 0}, headers=HX)
    assert response.status_code == 422
    assert 'id="toast"' in response.text
    assert "hours_per_week" in response.text
    response = client.post(f"{page}/steps/999999", data={"done": "true"}, headers=HX)
    assert response.status_code == 400
    assert "toast-error" in response.text


def test_unknown_profile_is_a_404_page(client: TestClient) -> None:
    response = client.get("/profiles/999")
    assert response.status_code == 404
    assert "no profile with id 999" in response.text


# ---------- agent feature through the web (no API key in tests) ----------


def test_without_a_key_the_goal_reading_says_why_it_fell_back(
    client: TestClient, page: str
) -> None:
    html = client.get(page).text
    assert "AI off · rules only" in html
    assert "AI unavailable (no API key)" in html
    assert "Read by the rules" in html


def test_a_build_kit_falls_back_and_is_shown_in_place(client: TestClient, page: str) -> None:
    response = client.post(f"{page}/kits/{PYTHON}", headers=HX)
    assert response.status_code == 200
    assert "Template" in response.text
    assert "Prompt for your coding agent" in response.text
    assert "Python" in response.text
    assert "Try the AI again" in response.text
    assert f'id="kit-{PYTHON}"' not in response.text  # a fragment for the slot, not a page
    assert "Build kit" in client.get(page).text  # stored: the step now shows it


def test_a_build_kit_works_without_javascript(client: TestClient, page: str) -> None:
    response = client.post(f"{page}/kits/{PYTHON}")
    assert response.url.path == f"{page}/kits/{PYTHON}"
    assert "Build kit: Python" in response.text


def test_the_simulator_switches_modes_and_reports_them(client: TestClient, page: str) -> None:
    response = client.post("/agent/simulate", data={"mode": "timeout"}, headers=HX)
    assert "Simulate timeout is on" in response.text
    assert 'id="agent"' in response.text
    kit = client.post(f"{page}/kits/{PYTHON}", data={"again": "true"}, headers=HX).text
    assert "timed out" in kit
    assert "simulated" in kit
    client.post("/agent/simulate", data={"mode": "off"}, headers=HX)
    assert "AI off · rules only" in client.get(page).text


@pytest.mark.parametrize("back", ["//evil.example", "https://evil.example", "evil"])
def test_the_simulator_never_redirects_off_site(client: TestClient, back: str) -> None:
    response = client.post("/agent/simulate", data={"mode": "off", "back": back})
    assert response.status_code == 422


def test_the_plan_downloads_as_markdown(client: TestClient, page: str) -> None:
    response = client.get(f"{page}/plan.md")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert "attachment" in response.headers["content-disposition"]
    assert response.text.startswith("# Skipwise plan: JS/PHP developer")
    assert "### Prompt for your coding agent" in response.text


def test_the_analysis_can_be_run_again_and_shows_who_answered(
    client: TestClient, page: str
) -> None:
    html = client.post(f"{page}/analysis", headers=HX).text
    assert "analysis" in oob_ids(html)
    assert html.count('class="badge badge-rules"') >= 3  # no key: the rules answered all three
    assert "AI unavailable (no API key)" in html


def test_a_bonus_skill_can_be_added_to_the_path_from_the_analysis(client: TestClient) -> None:
    created = client.post("/profiles", data={"display_name": "Dev", "years_experience": "3"})
    page = created.url.path
    goal = "Python developer.\n\nNice to have:\n- Docker"
    html = client.post(f"{page}/goal", data={"kind": "role", "text": goal}).text
    assert "Bonuses" in html
    assert "+ Add to my path" in html
    html = client.post(f"{page}/gaps", data={"skill_id": "13", "level": "2"}).text
    assert "in your path" in html


def test_running_the_analysis_without_a_goal_says_so(client: TestClient) -> None:
    page = client.post("/profiles", data={"display_name": "Dev", "years_experience": "3"}).url.path
    response = client.post(f"{page}/analysis")
    assert response.status_code == 400
    assert "Set a goal first" in response.text


def test_loading_the_demo_twice_creates_no_duplicates(client: TestClient) -> None:
    first = client.post("/demo").url.path
    again = client.post("/demo").url.path
    assert first == again
    assert client.get("/").text.count("Demo: JS/PHP developer") == 1
    assert "What we understood" in client.get(first).text  # the demo goal is analysed
