"""The landing page's bridge (D27): a live, rules-only preview and a one-step start."""

from collections.abc import Iterator
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from skipwise.config import Settings
from skipwise.domain.goals import GoalKind
from skipwise.services import bridge
from skipwise.services.bridge import BridgeInput
from skipwise.services.journeys import JOURNEYS, Example
from skipwise.services.knowledge import Knowledge, load_knowledge
from skipwise.web.app import create_app
from tests.conftest import REPO_ROOT

SHOPIFY = BridgeInput(
    goal="Shopify developer: Online Store 2.0 themes in Liquid and the Shopify CLI.",
    skills="WordPress, PHP, HTML, CSS, JavaScript",
    years=5,
)


@pytest.fixture(scope="module")
def kb() -> Knowledge:
    return load_knowledge(REPO_ROOT / "skills.json")


@pytest.fixture
def client() -> Iterator[TestClient]:
    settings = Settings(database_url="sqlite://", skills_path=REPO_ROOT / "skills.json")
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("Shopify developer: build themes in Liquid", GoalKind.ROLE),
        ("We are looking for someone with SwiftUI", GoalKind.ROLE),
        ("Build a multiplayer game prototype in Unity", GoalKind.PROJECT),
        ("Move from PHP to Go", GoalKind.STACK),
        ("Kubernetes and Terraform", GoalKind.ROLE),
    ],
)
def test_the_goal_kind_is_guessed_from_the_wording(text: str, kind: GoalKind) -> None:
    assert bridge.guess_kind(text) is kind


def test_the_preview_reads_both_sides(kb: Knowledge) -> None:
    preview = bridge.preview(SHOPIFY, kb)
    assert {"Shopify", "Liquid"} <= {s.name for s in preview.wanted}
    assert {"WordPress", "PHP"} <= {s.name for s in preview.known}
    assert preview.path
    assert preview.hours == sum(step.est_hours for step in preview.path)


def test_a_head_start_never_costs_hours(kb: Knowledge) -> None:
    preview = bridge.preview(
        BridgeInput(goal="Senior Symfony developer", skills="PHP, Laravel", years=6), kb
    )
    assert preview.links
    assert all(link.hours_saved > 0 for link in preview.links)
    assert preview.hours < preview.hours_from_scratch
    assert preview.hours_saved == preview.hours_from_scratch - preview.hours


def test_an_unrecognised_goal_gives_an_empty_preview(kb: Knowledge) -> None:
    preview = bridge.preview(BridgeInput(goal="something nice", skills="", years=2), kb)
    assert preview.is_empty
    assert preview.hours == 0


@pytest.mark.parametrize(
    "example", [e for j in JOURNEYS for e in j.examples], ids=lambda e: e.title
)
def test_every_journey_example_gives_a_path(kb: Knowledge, example: Example) -> None:
    preview = bridge.preview(
        BridgeInput(goal=example.goal, skills=example.skills, years=example.years), kb
    )
    assert len(preview.known) >= 2
    assert preview.path


def test_the_preview_route_saves_nothing(client: TestClient) -> None:
    html = client.get(f"/bridge/preview?{urlencode(SHOPIFY.model_dump())}").text
    assert "Liquid" in html
    assert "Saved by what you know" in html
    assert "No profiles yet" in client.get("/").text


def test_a_journey_link_opens_the_page_with_its_preview(client: TestClient) -> None:
    example = JOURNEYS[0].examples[0]
    html = client.get(example.href.removesuffix("#bridge")).text
    assert "Golang" in html
    assert "The road" in html


def test_start_saves_an_analysed_profile_in_one_step(client: TestClient) -> None:
    response = client.post("/start", data=SHOPIFY.model_dump(), follow_redirects=False)
    assert response.status_code == 303
    page = client.get(response.headers["location"]).text
    assert "Toward" in page
    assert "Liquid" in page
    assert "No profiles yet" not in client.get("/").text


def test_clicking_a_goal_skill_adds_it_to_your_skills(client: TestClient) -> None:
    query = urlencode({**SHOPIFY.model_dump(), "add": "Liquid"})
    html = client.get(f"/bridge/preview?{query}").text
    assert 'id="skills-input"' in html
    assert "JavaScript, Liquid" in html
    assert "✓ Liquid" in html


def test_clicking_a_known_skill_removes_it_even_by_alias(kb: Knowledge) -> None:
    assert bridge.drop_skill("PHP, React, CSS", "React.js", kb) == "PHP, CSS"
    assert bridge.drop_skill("PHP", "Unknown thing", kb) == "PHP"


def test_adding_a_skill_twice_keeps_one() -> None:
    assert bridge.add_skill("PHP, liquid", "Liquid") == "PHP, liquid"


def test_a_known_skill_the_goal_wants_higher_says_level_up(client: TestClient) -> None:
    query = urlencode({"goal": "Senior iOS engineer: Swift and SwiftUI", "skills": "Swift"})
    assert "level up" in client.get(f"/bridge/preview?{query}").text


@pytest.mark.parametrize(
    ("skills", "expected"),
    [("Swift", {"Swift"}), ("Unity, C#", {"Unity", "C#"}), ("PHP, Make", {"PHP", "Make"})],
)
def test_english_word_skills_count_in_a_skills_list(
    kb: Knowledge, skills: str, expected: set[str]
) -> None:
    known = bridge.preview(BridgeInput(goal="Rust", skills=skills), kb).known
    assert {s.name for s in known} == expected


def test_an_overlong_goal_is_refused(client: TestClient) -> None:
    response = client.get("/bridge/preview", params={"goal": "x" * 20_001})
    assert response.status_code == 422


def test_the_landing_page_offers_an_empty_profile(client: TestClient) -> None:
    html = client.get("/").text
    assert 'action="/profiles"' in html
    assert "Create a profile" in html
    created = client.post("/profiles", data={"display_name": "Dev", "years_experience": "3"})
    assert created.url.path.startswith("/profiles/")
