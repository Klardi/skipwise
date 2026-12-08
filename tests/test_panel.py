"""The analysis panel (D20): the rule-based analysts, the AI analysts, the reviewer, storage."""

import json
import threading
from collections.abc import Iterator
from typing import Any, override

import pytest
from sqlmodel import Session

from skipwise.agent.analysts import judge_transfer, plan_path, read_requirements
from skipwise.agent.findings import AgentSource, Priority, Seniority
from skipwise.agent.llm import FailureMode, JsonLlm, RawCompletion, SimulatedLlm
from skipwise.agent.panel import Verdict, reconcile
from skipwise.agent.rules import read_seniority, understand_by_rules
from skipwise.db.repository import create_tables, make_engine
from skipwise.db.tables import GoalAnalysisRow
from skipwise.domain.gaps import GapAdjustments, analyze_gaps
from skipwise.domain.goals import Goal, GoalKind, GoalSource
from skipwise.domain.path import build_path
from skipwise.domain.profile import KnownSkill, SkillProfile
from skipwise.services import planner
from skipwise.services.analysis import analyze
from skipwise.services.knowledge import Knowledge, load_knowledge
from tests.conftest import REPO_ROOT

PHP, LARAVEL, PYTHON, FASTAPI, AWS, KUBERNETES, REDIS, GOLANG = 1, 4, 75, 430, 17, 88, 19, 52
MODEL = "claude-test"

JOB_POST = """Senior Backend Engineer
We build payment APIs in Python and FastAPI on AWS. You will design mobile APIs. No PHP needed.

Nice to have:
- Kubernetes
- Redis"""

PHP_DEV = SkillProfile(
    display_name="Dev",
    years_experience=8,
    skills=(KnownSkill(skill_id=PHP, level=4), KnownSkill(skill_id=LARAVEL, level=4)),
)


@pytest.fixture(scope="module")
def kb() -> Knowledge:
    return load_knowledge(REPO_ROOT / "skills.json")


class PanelLlm(JsonLlm):
    """Answers each analyst by its system prompt, so the parallel round needs no order."""

    def __init__(self, **answers: dict[str, Any]) -> None:
        self.answers = answers
        self.calls: list[str] = []
        self.threads: set[str] = set()
        self._lock = threading.Lock()

    @property
    @override
    def model(self) -> str:
        return MODEL

    @override
    def complete_json(
        self, *, system: str, user: str, schema: dict[str, Any], max_tokens: int
    ) -> RawCompletion:
        role = next(r for r in ("requirements", "transfer", "strategist") if r in system)
        with self._lock:
            self.calls.append(role)
            self.threads.add(threading.current_thread().name)
        return RawCompletion(
            text=json.dumps(self.answers[role]), stop_reason="end_turn", model=MODEL
        )


UNDERSTANDING: dict[str, Any] = {
    "summary": "You want a senior backend role building payment APIs in Python.",
    "seniority": "senior",
    "domain": "fintech backend",
    "skills": [
        {
            "name": "python",
            "priority": "must",
            "level": 4,
            "evidence": "in Python",
            "reason": "Main language",
        },
        {
            "name": "FastAPI",
            "priority": "must",
            "level": 4,
            "evidence": "FastAPI",
            "reason": "The framework",
        },
        {
            "name": "Go",
            "priority": "nice",
            "level": 2,
            "evidence": "",
            "reason": "Common next to Python",
        },
        {
            "name": "Docker",
            "priority": "must",
            "level": 3,
            "evidence": "ships in containers",
            "reason": "Made up quote",
        },
        {
            "name": "Quantum Blockchain",
            "priority": "must",
            "level": 5,
            "evidence": "",
            "reason": "Made up",
        },
    ],
}
TRANSFER: dict[str, Any] = {
    "judgements": [
        {
            "known": "Laravel",
            "target": "FastAPI",
            "strength": "strong",
            "carries": "Laravel route -> FastAPI path operation",
            "does_not": "Async is new",
        },
        {"known": "PHP", "target": "AWS", "strength": "weak", "carries": "Deploys", "does_not": ""},
        {
            "known": "Rust",
            "target": "FastAPI",
            "strength": "strong",
            "carries": "x",
            "does_not": "",
        },
    ],
    "habits": ["Request-per-process thinking"],
}
STRATEGY: dict[str, Any] = {
    "start_with": "FastAPI",
    "start_reason": "The framework is the job.",
    "milestones": [
        {"title": "First API", "skills": ["FastAPI", "Teleportation"], "outcome": "A CRUD API"}
    ],
    "risks": ["Async takes time"],
}


def panel_llm() -> PanelLlm:
    return PanelLlm(requirements=UNDERSTANDING, transfer=TRANSFER, strategist=STRATEGY)


def job(text: str = JOB_POST, kind: GoalKind = GoalKind.ROLE) -> Goal:
    return Goal(kind=kind, text=text)


# ---------- the rule-based requirements analyst ----------


def test_rules_tell_must_haves_from_bonuses_and_ruled_out_skills(kb: Knowledge) -> None:
    found = understand_by_rules(job(), kb.graph, kb.catalog)
    priorities = {s.skill_id: s.priority for s in found.skills}
    assert priorities == {
        PYTHON: Priority.MUST,
        FASTAPI: Priority.MUST,
        AWS: Priority.MUST,
        PHP: Priority.LEAVING,
        KUBERNETES: Priority.NICE,
        REDIS: Priority.NICE,
    }
    assert all(s.quoted and s.evidence for s in found.skills)
    assert {r.skill_id for r in found.requirements} == {PYTHON, FASTAPI, AWS}


def test_everyday_words_are_not_read_as_skills(kb: Knowledge) -> None:
    found = understand_by_rules(job("You will design mobile apps in Python."), kb.graph, kb.catalog)
    assert [s.name for s in found.skills] == ["Python"]


def test_the_stack_being_left_is_not_required(kb: Knowledge) -> None:
    found = understand_by_rules(
        job("Move from Laravel to FastAPI", GoalKind.STACK), kb.graph, kb.catalog
    )
    assert {s.skill_id: s.priority for s in found.skills} == {
        LARAVEL: Priority.LEAVING,
        FASTAPI: Priority.MUST,
    }
    assert [r.skill_id for r in found.requirements] == [FASTAPI]


@pytest.mark.parametrize(
    ("text", "seniority"),
    [
        ("Senior Python developer", Seniority.SENIOR),
        ("Tech lead for a Go team", Seniority.LEAD),
        ("Junior frontend role", Seniority.JUNIOR),
        ("We want 7+ years of Java", Seniority.SENIOR),
        ("3 years of PHP", Seniority.MID),
        ("Build a habit tracker", Seniority.UNSTATED),
    ],
)
def test_seniority_is_read_from_titles_and_years(text: str, seniority: Seniority) -> None:
    assert read_seniority(text) is seniority


def test_a_senior_role_raises_the_targets(kb: Knowledge) -> None:
    junior = understand_by_rules(job("Junior Python developer"), kb.graph, kb.catalog)
    senior = understand_by_rules(job("Senior Python developer"), kb.graph, kb.catalog)
    assert (junior.skills[0].level, senior.skills[0].level) == (2, 4)


def test_a_goal_with_no_known_skill_uses_the_example_and_says_so(kb: Knowledge) -> None:
    found = understand_by_rules(job("A recipe app for my family"), kb.graph, kb.catalog)
    assert found.from_example is not None
    assert found.requirements
    assert found.reading(AgentSource.RULES, "x").source is GoalSource.PRESET


# ---------- the AI analysts ----------


def test_the_ai_reading_keeps_known_names_resolves_aliases_and_checks_quotes(
    kb: Knowledge,
) -> None:
    run = read_requirements(job(), kb.graph, kb.catalog, panel_llm())
    assert run.source is AgentSource.LLM
    by_id = {s.skill_id: s for s in run.finding.skills}
    assert set(by_id) == {PYTHON, FASTAPI, GOLANG, 13}
    assert by_id[PYTHON].quoted
    assert not by_id[13].quoted  # "ships in containers" is not in the goal
    assert run.finding.dropped == ("Quantum Blockchain",)


def test_reconcile_demotes_made_up_quotes_and_keeps_what_the_ai_missed(kb: Knowledge) -> None:
    goal = job()
    ai = read_requirements(goal, kb.graph, kb.catalog, panel_llm()).finding
    merged, checks = reconcile(ai, understand_by_rules(goal, kb.graph, kb.catalog))
    priorities = {s.skill_id: s.priority for s in merged.skills}
    assert priorities[13] is Priority.NICE  # Docker, made-up quote
    assert priorities[AWS] is Priority.MUST  # named in the goal, missed by the AI
    assert priorities[PHP] is Priority.LEAVING
    verdicts = {c.verdict for c in checks}
    assert {Verdict.WARN, Verdict.NOTE, Verdict.AGREE} <= verdicts


def test_reconcile_shows_a_disagreement_on_whether_a_skill_is_wanted(kb: Knowledge) -> None:
    goal = job("No PHP needed, Python only.")
    ai = understand_by_rules(goal, kb.graph, kb.catalog)
    wanted = ai.model_copy(
        update={
            "skills": tuple(s.model_copy(update={"priority": Priority.MUST}) for s in ai.skills)
        }
    )
    _, checks = reconcile(wanted, ai)
    assert any(c.verdict is Verdict.DISAGREE and "PHP" in c.text for c in checks)


def test_the_transfer_analyst_keeps_pairs_from_the_profile_to_the_path(kb: Knowledge) -> None:
    analysis = analyze_gaps(
        PHP_DEV.levels,
        understand_by_rules(job(), kb.graph, kb.catalog).requirements,
        GapAdjustments(),
        kb.graph,
        kb.pairs,
    )
    run = judge_transfer(
        goal=job(),
        profile=PHP_DEV,
        analysis=analysis,
        graph=kb.graph,
        pairs=kb.pairs,
        llm=panel_llm(),
    )
    pairs = {(c.known, c.target): c.curated for c in run.finding.carries}
    assert pairs == {("Laravel", "FastAPI"): True, ("PHP", "AWS"): False}
    assert run.finding.dropped == ("Rust → FastAPI",)


def test_the_strategist_never_loses_a_step(kb: Knowledge) -> None:
    analysis = analyze_gaps(
        PHP_DEV.levels,
        understand_by_rules(job(), kb.graph, kb.catalog).requirements,
        GapAdjustments(),
        kb.graph,
        kb.pairs,
    )
    path = build_path(analysis.gaps, kb.graph)
    run = plan_path(goal=job(), profile=PHP_DEV, path=path, llm=panel_llm())
    placed = [sid for m in run.finding.milestones for sid in m.skill_ids]
    assert sorted(placed) == sorted(s.skill_id for s in path)
    assert run.finding.dropped == ("Teleportation",)


# ---------- the whole panel ----------


def test_the_panel_runs_three_ai_analysts_and_the_last_two_in_parallel(kb: Knowledge) -> None:
    llm = panel_llm()
    report = analyze(job(), PHP_DEV, GapAdjustments(), kb, llm)
    assert sorted(llm.calls) == ["requirements", "strategist", "transfer"]
    assert any(t.startswith("analyst") for t in llm.threads)
    assert report.ai_count == 3
    assert report.reading().source is GoalSource.LLM
    # FastAPI builds on Python, which is also on the path: the reviewer catches it
    assert any(
        c.verdict is Verdict.DISAGREE and c.agent == "strategy" for c in report.review.checks
    )


@pytest.mark.parametrize("mode", [m for m in FailureMode if m is not FailureMode.OFF])
def test_every_failure_falls_back_for_every_analyst_with_its_reason(
    kb: Knowledge, mode: FailureMode
) -> None:
    report = analyze(job(), PHP_DEV, GapAdjustments(), kb, SimulatedLlm(mode, MODEL, 20))
    assert report.ai_count == 0
    for _, _, run in report.runs:
        assert run.source is AgentSource.RULES
        assert run.reason.startswith("AI unavailable")
    reading = report.reading()
    assert reading.requirements
    assert reading.fallback_reason is not None
    assert report.strategy.finding.milestones


def test_rules_only_analysis_has_lower_confidence_than_a_cross_checked_one(
    kb: Knowledge,
) -> None:
    alone = analyze(job("Python and FastAPI"), PHP_DEV, GapAdjustments(), kb, None)
    assert alone.review.confidence <= 70
    assert alone.reading().fallback_reason is None  # no AI was asked: nothing failed


# ---------- storage and the planner ----------


@pytest.fixture
def session() -> Iterator[Session]:
    engine = make_engine("sqlite://")
    create_tables(engine)
    with Session(engine) as s:
        yield s


def test_set_goal_stores_the_panel_and_a_gap_edit_marks_it_stale(
    session: Session, kb: Knowledge
) -> None:
    pid = planner.create_profile(session, PHP_DEV, kb)
    planner.set_goal(session, kb, pid, job(), panel_llm())
    view = planner.get_view(session, kb, pid)
    assert view.panel is not None
    assert (view.panel.ai_count, view.panel_stale) == (3, False)
    first = view.steps[0].step.skill_id
    planner.mark_step(session, kb, pid, first, done=True)  # progress is not a reason
    assert not planner.get_view(session, kb, pid).panel_stale
    planner.add_gap(session, kb, pid, REDIS, 3)
    assert planner.get_view(session, kb, pid).panel_stale
    planner.reanalyze(session, kb, pid, None)
    view = planner.get_view(session, kb, pid)
    assert view.panel is not None
    assert (view.panel.ai_count, view.panel_stale) == (0, False)
    assert REDIS in view.panel.scope


def test_reanalyze_without_a_goal_is_refused(session: Session, kb: Knowledge) -> None:
    pid = planner.create_profile(session, PHP_DEV, kb)
    with pytest.raises(planner.NoGoalError):
        planner.reanalyze(session, kb, pid, None)


def test_an_outdated_stored_report_is_ignored_not_fatal(session: Session, kb: Knowledge) -> None:
    pid = planner.create_profile(session, PHP_DEV, kb)
    planner.set_goal(session, kb, pid, job())
    row = session.get(GoalAnalysisRow, pid)
    assert row is not None
    row.report = {"from": "an older version"}
    session.add(row)
    session.commit()
    assert planner.get_view(session, kb, pid).panel is None
