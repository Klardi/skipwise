"""Web: the pages and form posts for capabilities 1 to 4, with no API key."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from skipwise.config import Settings
from skipwise.web.app import create_app
from tests.conftest import REPO_ROOT

PHP, LARAVEL, PYTHON, DJANGO = 1, 4, 75, 57


@pytest.fixture
def client() -> Iterator[TestClient]:
    settings = Settings(database_url="sqlite://", skills_path=REPO_ROOT / "skills.json")
    with TestClient(create_app(settings)) as client:
        yield client


def create(client: TestClient, name: str = "JS/PHP developer", years: int = 8) -> str:
    response = client.post("/profiles", data={"display_name": name, "years_experience": years})
    assert response.status_code == 200
    return str(response.url.path)


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_home_lists_profiles(client: TestClient) -> None:
    assert "No profiles yet" in client.get("/").text
    create(client)
    assert "JS/PHP developer" in client.get("/").text


def test_full_flow_from_profile_to_progress(client: TestClient) -> None:
    page = create(client)
    client.post(f"{page}/skills", data={"skill_id": PHP, "level": 4})
    client.post(f"{page}/skills", data={"skill_id": LARAVEL, "level": 4})

    html = client.post(
        f"{page}/goal", data={"kind": "role", "text": "Python backend: FastAPI and Django."}
    ).text
    assert "read from your text" in html
    assert "Gap analysis" in html
    assert "bridge from Laravel" in html
    assert "Next: <strong>Python</strong>" in html

    html = client.post(f"{page}/steps/{PYTHON}", data={"done": "true"}).text
    assert "1 of 3 steps" in html
    assert "What changed" in html

    html = client.post(f"{page}/gaps/{DJANGO}/remove").text
    assert "Removed by you" in html
    assert "Removed: Django" in html


def test_goal_with_no_known_skills_uses_an_example(client: TestClient) -> None:
    page = create(client)
    html = client.post(f"{page}/goal", data={"kind": "stack", "text": "something new"}).text
    assert "example used" in html


def test_posts_redirect_with_303_so_the_app_works_without_javascript(client: TestClient) -> None:
    page = create(client)
    response = client.post(
        f"{page}/skills", data={"skill_id": PHP, "level": 4}, follow_redirects=False
    )
    assert response.status_code == 303
    assert response.headers["location"] == f"{page}#profile"


@pytest.mark.parametrize(
    ("path", "data"),
    [
        ("/profiles", {"display_name": "", "years_experience": 3}),
        ("/profiles", {"display_name": "X", "years_experience": 99}),
    ],
)
def test_invalid_forms_are_rejected(client: TestClient, path: str, data: dict[str, object]) -> None:
    assert client.post(path, data=data).status_code == 422


def test_json_bodies_are_not_forms(client: TestClient) -> None:
    assert client.post("/profiles", json={"display_name": "X"}).status_code == 422


def test_unknown_profile_is_a_404_page(client: TestClient) -> None:
    response = client.get("/profiles/999")
    assert response.status_code == 404
    assert "no profile with id 999" in response.text


def test_unknown_skill_is_a_400_page(client: TestClient) -> None:
    page = create(client)
    assert client.post(f"{page}/skills", data={"skill_id": 999999, "level": 3}).status_code == 400
