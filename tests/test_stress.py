"""Stress tests: seeded random scenarios that check invariants which must always hold.

Seeds are fixed, so a failure is reproducible: the seed is in the test id. See
docs/stress-test.md for the full sheet, including the manual UI checks.
"""

import random
import time
from collections.abc import Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from skipwise.config import Settings
from skipwise.db.repository import create_tables, make_engine
from skipwise.domain.gaps import GapAdjustments, analyze_gaps
from skipwise.domain.goals import Goal, GoalKind, SkillRequirement, match_skills_in_text
from skipwise.domain.path import PathStep, build_path
from skipwise.domain.profile import KnownSkill, SkillProfile
from skipwise.domain.progress import TrackedStep, mark, replan, summarize, track
from skipwise.domain.readiness import assess
from skipwise.services import planner
from skipwise.services.knowledge import Knowledge, load_knowledge
from skipwise.web.app import create_app
from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.stress
SEEDS = range(40)
TODAY = date(2026, 12, 7)


@pytest.fixture(scope="module")
def kb() -> Knowledge:
    return load_knowledge(REPO_ROOT / "skills.json")


def random_scenario(
    rng: random.Random, kb: Knowledge
) -> tuple[dict[int, int], list[SkillRequirement], GapAdjustments, int]:
    ids = [s.id for s in kb.graph]
    known = {sid: rng.randint(1, 5) for sid in rng.sample(ids, rng.randint(0, 12))}
    goal = [
        SkillRequirement(skill_id=sid, target_level=rng.randint(1, 5))
        for sid in rng.sample(ids, rng.randint(1, 10))
    ]
    edits = GapAdjustments()
    for sid in rng.sample(ids, rng.randint(0, 3)):
        edits = edits.add(SkillRequirement(skill_id=sid, target_level=rng.randint(1, 5)))
    for sid in rng.sample(ids, rng.randint(0, 3)):
        edits = edits.remove(sid)
    return known, goal, edits, rng.randint(0, 25)


def assert_path_invariants(steps: tuple[TrackedStep, ...] | tuple[PathStep, ...]) -> None:
    path = [s.step if isinstance(s, TrackedStep) else s for s in steps]
    ids = [s.skill_id for s in path]
    assert len(ids) == len(set(ids)), "a skill appears twice in the path"
    for step in path:
        assert step.est_hours >= 1
        assert step.target_level > step.from_level


@pytest.mark.parametrize("seed", SEEDS)
def test_domain_invariants_on_random_profiles(seed: int, kb: Knowledge) -> None:
    rng = random.Random(seed)
    for _ in range(10):
        known, goal, edits, years = random_scenario(rng, kb)
        analysis = analyze_gaps(known, goal, edits, kb.graph, kb.pairs)
        gap_ids = {g.skill_id for g in analysis.gaps}
        met_ids = {m.skill_id for m in analysis.met}
        assert not gap_ids & met_ids, "a skill is both a gap and met"
        assert not (gap_ids | met_ids) & edits.removed - {r.skill_id for r in edits.added}
        assert all(m.current_level >= m.target_level for m in analysis.met)
        assert all(g.current_level < g.target_level for g in analysis.gaps)

        path = build_path(analysis.gaps, kb.graph, years_experience=years)
        assert {s.skill_id for s in path} == gap_ids
        assert_path_invariants(path)
        position = {s.skill_id: i for i, s in enumerate(path)}
        for step in path:
            assert step.est_hours <= max(1, step.base_hours)
            assert all(position[r] < position[step.skill_id] for r in step.requires)

        steps = track(path)
        r = assess(analysis, steps, years_experience=years, hours_per_week=6, today=TODAY)
        assert 0 <= r.percent <= 100
        assert r.hours_left == sum(s.est_hours for s in path)
        assert r.ready_by >= TODAY


@pytest.mark.parametrize("seed", SEEDS)
def test_replan_never_loses_work_or_duplicates(seed: int, kb: Knowledge) -> None:
    rng = random.Random(seed)
    known, goal, edits, years = random_scenario(rng, kb)
    steps = track(build_path(analyze_gaps(known, goal, edits, kb.graph, kb.pairs).gaps, kb.graph))
    for _ in range(15):
        if steps and rng.random() < 0.6:
            pick = rng.choice(steps)
            steps = mark(steps, pick.step.skill_id, done=not pick.done)
        known, goal, edits, years = random_scenario(rng, kb)
        new_path = build_path(
            analyze_gaps(known, goal, edits, kb.graph, kb.pairs).gaps,
            kb.graph,
            years_experience=years,
        )
        done_before = {t.step.skill_id: t.step.target_level for t in steps if t.done}
        steps, change = replan(steps, new_path)
        assert_path_invariants(steps)
        for skill_id, level in done_before.items():
            kept = [t for t in steps if t.step.skill_id == skill_id]
            assert kept, "finished work disappeared"
            assert kept[0].done or kept[0].step.from_level >= level
        assert change.kept_done == sum(t.done for t in steps)
        summary = summarize(steps)
        assert summary.hours_left == sum(t.step.est_hours for t in steps if not t.done)


@pytest.fixture
def session() -> Iterator[Session]:
    engine = make_engine("sqlite://")
    create_tables(engine)
    with Session(engine) as session:
        yield session


@pytest.mark.parametrize("seed", range(8))
def test_planner_survives_random_user_sessions(seed: int, kb: Knowledge, session: Session) -> None:
    """200 random clicks per seed; after each one the stored state must be consistent."""
    rng = random.Random(seed)
    ids = [s.id for s in kb.graph]
    profile_id = planner.create_profile(session, SkillProfile(display_name=f"Stress {seed}"), kb)
    for _ in range(200):
        view = planner.get_view(session, kb, profile_id, today=TODAY)
        action = rng.choice(["skill", "unskill", "goal", "add", "remove", "tick", "years", "pace"])
        if action == "skill":
            planner.set_skill(session, kb, profile_id, rng.choice(ids), rng.randint(1, 5))
        elif action == "unskill" and view.profile.skills:
            planner.remove_skill(session, kb, profile_id, rng.choice(view.profile.skills).skill_id)
        elif action == "goal":
            preset = rng.choice(kb.catalog.presets)
            text = preset.text if rng.random() < 0.7 else "something nobody can parse"
            planner.set_goal(
                session, kb, profile_id, Goal(kind=rng.choice(list(GoalKind)), text=text)
            )
        elif action == "add":
            planner.add_gap(session, kb, profile_id, rng.choice(ids), rng.randint(1, 5))
        elif action == "remove" and view.analysis and view.analysis.gaps:
            planner.remove_gap(session, kb, profile_id, rng.choice(view.analysis.gaps).skill_id)
        elif action == "tick" and view.steps:
            pick = rng.choice(view.steps)
            planner.mark_step(session, kb, profile_id, pick.step.skill_id, done=not pick.done)
        elif action == "years":
            planner.update_details(
                session, kb, profile_id, display_name=f"Stress {seed}", years=rng.randint(0, 30)
            )
        elif action == "pace":
            planner.set_pace(session, profile_id, rng.randint(1, 80))

        after = planner.get_view(session, kb, profile_id, today=TODAY)
        assert_path_invariants(after.steps)
        levels = after.profile.levels
        for tracked in after.steps:
            if tracked.done:  # D11: a finished step means the profile has that level
                assert levels.get(tracked.step.skill_id, 0) >= tracked.step.target_level
        if after.readiness:
            assert 0 <= after.readiness.percent <= 100
        assert len(after.comparison) <= 4


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    settings = Settings(database_url="sqlite://", skills_path=REPO_ROOT / "skills.json")
    with TestClient(create_app(settings)) as client:
        yield client


def test_http_barrage_never_returns_a_server_error(client: TestClient) -> None:
    """300 random requests, valid and invalid, with and without HTMX: never a 5xx."""
    rng = random.Random(7)
    page = str(client.post("/demo").url.path)
    hx = {"HX-Request": "true"}
    for _ in range(300):
        skill = rng.choice([1, 4, 13, 57, 75, 430, 999999, -1])
        headers = hx if rng.random() < 0.7 else {}
        request = rng.choice(
            [
                ("post", f"{page}/skills", {"skill_id": skill, "level": rng.randint(-1, 7)}),
                ("post", f"{page}/skills/{skill}/delete", {}),
                ("post", f"{page}/gaps", {"skill_id": skill, "level": rng.randint(0, 6)}),
                ("post", f"{page}/gaps/{skill}/remove", {}),
                ("post", f"{page}/steps/{skill}", {"done": rng.choice(["true", "false", "x"])}),
                ("post", f"{page}/pace", {"hours_per_week": rng.randint(-5, 100)}),
                (
                    "post",
                    f"{page}/goal",
                    {"kind": rng.choice(["role", "stack", "nope"]), "text": "Go"},
                ),
                ("get", f"{page}/search", {"for": rng.choice(["skills", "gaps", "x"]), "q": "py"}),
                ("get", page, {}),
            ]
        )
        method, url, data = request
        if method == "get":
            response = client.get(url, params=data, headers=headers)
        else:
            response = client.post(url, data=data, headers=headers)
        assert response.status_code < 500, (url, data, response.status_code)


@pytest.mark.parametrize(
    "hostile",
    [
        "<script>alert(1)</script>",
        '"><img src=x onerror=alert(1)>',
        "{{ 7*7 }}{% raw %}",
        "Ünïcödé 中文 🚀 " * 50,
    ],
)
def test_hostile_text_is_escaped_everywhere(client: TestClient, hostile: str) -> None:
    created = client.post("/profiles", data={"display_name": hostile[:80], "years_experience": 3})
    page = str(created.url.path)
    html = client.post(f"{page}/goal", data={"kind": "project", "text": hostile}).text
    assert "<script>alert(1)</script>" not in html
    assert "<img src=x" not in html
    if "{{ 7*7 }}" in hostile:  # user text is data, never evaluated as a template
        assert "{{ 7*7 }}" in html


def test_matcher_and_dashboard_stay_fast_on_big_inputs(client: TestClient, kb: Knowledge) -> None:
    big = " ".join(s.name for s in kb.graph) * 15  # about 20k characters
    started = time.perf_counter()
    found = match_skills_in_text(big[:20_000], GoalKind.ROLE, kb.graph, kb.catalog.aliases)
    assert time.perf_counter() - started < 1.0
    assert len(found) > 50

    profile = SkillProfile(
        display_name="Big",
        skills=tuple(KnownSkill(skill_id=s.id, level=2) for s in list(kb.graph)[:40]),
    )
    created = client.post("/profiles", data={"display_name": "Big", "years_experience": 5})
    page = str(created.url.path)
    for known in profile.skills:
        client.post(f"{page}/skills", data={"skill_id": known.skill_id, "level": known.level})
    client.post(f"{page}/goal", data={"kind": "role", "text": big[:20_000]})
    started = time.perf_counter()
    assert client.get(page).status_code == 200
    assert time.perf_counter() - started < 1.5
