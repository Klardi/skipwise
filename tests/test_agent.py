"""The agent feature: every LLM failure falls back, says why, and never breaks the app."""

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, override

import httpx2
import pytest
from anthropic import DefaultHttpxClient
from pydantic import BaseModel, SecretStr
from sqlmodel import Session

from skipwise.agent.fallback import PLACEHOLDERS, fallback_kit
from skipwise.agent.kits import brief_for, write_kit
from skipwise.agent.llm import (
    AnthropicLlm,
    FailureKind,
    FailureMode,
    JsonLlm,
    LlmError,
    RawCompletion,
    SimulatedLlm,
    ask,
    connect,
)
from skipwise.agent.schemas import BuildKit, KitSource
from skipwise.db.repository import create_tables, make_engine
from skipwise.domain.goals import Goal, GoalKind
from skipwise.domain.levels import SkillLevel
from skipwise.domain.path import PathStep
from skipwise.domain.profile import KnownSkill, SkillProfile
from skipwise.domain.transfer import TransferSource, TransferVia
from skipwise.services import coach, planner
from skipwise.services.knowledge import Knowledge, load_knowledge
from tests.conftest import REPO_ROOT

PHP, LARAVEL, PYTHON, FASTAPI = 1, 4, 75, 430
MODEL = "claude-test"


class FakeLlm(JsonLlm):
    """Answers with prepared completions, and counts the calls."""

    def __init__(self, *answers: RawCompletion) -> None:
        self.answers = list(answers)
        self.calls = 0

    @property
    @override
    def model(self) -> str:
        return MODEL

    @override
    def complete_json(
        self, *, system: str, user: str, schema: dict[str, Any], max_tokens: int
    ) -> RawCompletion:
        self.calls += 1
        return self.answers.pop(0)


def ok(payload: dict[str, Any]) -> RawCompletion:
    return RawCompletion(text=json.dumps(payload), stop_reason="end_turn", model=MODEL)


KIT: dict[str, Any] = {
    "title": "Room booking API",
    "project": "Build a small API for booking meeting rooms, with validation and tests.",
    "carries_over": ["Laravel routes -> FastAPI path operations"],
    "watch_out": ["Async is not PHP-FPM"],
    "prompt": "I'm a developer with 8 years of PHP and Laravel. I'm learning FastAPI. "
    "Propose a plan first, build in small steps, stop after each, compare every idiom with "
    "Laravel, write tests but leave the overlap check for me, add no libraries without asking.",
    "checklist": ["I can explain every file", "Tests pass", "No secrets in code"],
}


@pytest.fixture(scope="module")
def kb() -> Knowledge:
    return load_knowledge(REPO_ROOT / "skills.json")


# ---------- ask: validation and stop reasons ----------


class Tiny(BaseModel):
    name: str


def test_ask_returns_a_validated_answer() -> None:
    answer = ask(FakeLlm(ok({"name": "x"})), system="s", user="u", output=Tiny)
    assert answer.value == Tiny(name="x")
    assert answer.model == MODEL


@pytest.mark.parametrize(
    ("completion", "kind"),
    [
        (RawCompletion(text="", stop_reason="refusal", model=MODEL), FailureKind.REFUSED),
        (
            RawCompletion(text='{"na', stop_reason="max_tokens", model=MODEL),
            FailureKind.INVALID_OUTPUT,
        ),
        (
            RawCompletion(text="not json", stop_reason="end_turn", model=MODEL),
            FailureKind.INVALID_OUTPUT,
        ),
        (ok({"other": 1}), FailureKind.INVALID_OUTPUT),
    ],
)
def test_ask_turns_every_bad_answer_into_an_llm_error(
    completion: RawCompletion, kind: FailureKind
) -> None:
    with pytest.raises(LlmError) as caught:
        ask(FakeLlm(completion), system="s", user="u", output=Tiny)
    assert caught.value.kind is kind
    assert caught.value.explain().startswith("AI unavailable")


# ---------- the real SDK client, against a mock HTTP transport ----------


def anthropic_llm(handler: Callable[[httpx2.Request], httpx2.Response]) -> AnthropicLlm:
    return AnthropicLlm(
        api_key=SecretStr("sk-test-not-a-real-key"),
        model=MODEL,
        timeout=2,
        max_retries=0,
        http_client=DefaultHttpxClient(transport=httpx2.MockTransport(handler)),
    )


def message(text: str, stop_reason: str = "end_turn") -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": MODEL,
            "content": [{"type": "text", "text": text}],
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 10},
        },
    )


def test_the_real_client_sends_a_schema_and_parses_the_answer() -> None:
    seen: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(json.loads(request.content))
        return message('{"name": "ok"}')

    answer = ask(anthropic_llm(handler), system="s", user="u", output=Tiny)
    assert answer.value.name == "ok"
    body = seen[0]
    assert body["model"] == MODEL
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["output_config"]["effort"] == "low"


def _raise_timeout(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ReadTimeout("slow", request=request)


@pytest.mark.parametrize(
    ("handler", "kind", "detail"),
    [
        (lambda _: httpx2.Response(500, json={"type": "error"}), FailureKind.API_ERROR, "500"),
        (lambda _: httpx2.Response(401, json={"type": "error"}), FailureKind.API_ERROR, "key"),
        (lambda _: httpx2.Response(429, json={"type": "error"}), FailureKind.API_ERROR, "rate"),
        (_raise_timeout, FailureKind.TIMEOUT, "2 s"),
        (lambda _: message("", "refusal"), FailureKind.REFUSED, "declined"),
        (lambda _: message('{"nope": true}'), FailureKind.INVALID_OUTPUT, "schema"),
    ],
)
def test_the_real_client_maps_each_failure_to_a_reason(
    handler: Callable[[httpx2.Request], httpx2.Response],
    kind: FailureKind,
    detail: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with pytest.raises(LlmError) as caught:
        ask(anthropic_llm(handler), system="s", user="u", output=Tiny)
    assert caught.value.kind is kind
    assert detail in caught.value.detail
    assert "sk-test-not-a-real-key" not in caplog.text


def test_connect_without_a_key_or_when_disabled_says_why() -> None:
    no_key = connect(None, enabled=True, model=MODEL, timeout=1, max_retries=0)
    off = connect(SecretStr("k"), enabled=False, model=MODEL, timeout=1, max_retries=0)
    for llm, kind in ((no_key, FailureKind.NO_KEY), (off, FailureKind.DISABLED)):
        with pytest.raises(LlmError) as caught:
            ask(llm, system="s", user="u", output=Tiny)
        assert caught.value.kind is kind


GOAL = Goal(kind=GoalKind.ROLE, text="Backend role: Python and FastAPI services.")


# ---------- build kits ----------


def fastapi_step() -> PathStep:
    return PathStep(
        skill_id=FASTAPI,
        name="FastAPI",
        from_level=SkillLevel.NONE,
        target_level=3,
        est_hours=12,
        base_hours=28,
        requires=(PYTHON,),
        transfer=(
            TransferSource(
                skill_id=LARAVEL, name="Laravel", level=SkillLevel(4), via=TransferVia.CROSS_STACK
            ),
        ),
        reason="Your goal mentions FastAPI.",
    )


PHP_DEV = SkillProfile(
    display_name="Dev",
    years_experience=8,
    skills=(KnownSkill(skill_id=PHP, level=4), KnownSkill(skill_id=LARAVEL, level=4)),
    goal=GOAL,
)


def test_a_valid_kit_from_the_llm_is_used_and_labelled(kb: Knowledge) -> None:
    brief = brief_for(fastapi_step(), PHP_DEV, kb.graph)
    result = write_kit(brief, FakeLlm(ok(KIT)), kb.templates)
    assert result.source is KitSource.LLM
    assert result.model == MODEL
    assert result.kit.title == "Room booking API"


def test_a_kit_whose_prompt_ignores_the_skill_falls_back(kb: Knowledge) -> None:
    brief = brief_for(fastapi_step(), PHP_DEV, kb.graph)
    off_topic = KIT | {"prompt": "Write some code for me. " * 12}
    result = write_kit(brief, FakeLlm(ok(off_topic)), kb.templates)
    assert result.source is KitSource.FALLBACK
    assert "never names FastAPI" in result.reason


@pytest.mark.parametrize("mode", [m for m in FailureMode if m is not FailureMode.OFF])
def test_every_simulated_failure_still_gives_a_personal_kit(
    kb: Knowledge, mode: FailureMode
) -> None:
    brief = brief_for(fastapi_step(), PHP_DEV, kb.graph)
    result = write_kit(brief, SimulatedLlm(mode, MODEL, 20), kb.templates)
    assert result.source is KitSource.FALLBACK
    assert result.reason.startswith("AI unavailable")
    assert "hand-written FastAPI template" in result.reason
    assert "Laravel" in result.kit.prompt  # explained through what the developer knows
    assert any("Laravel" in line for line in result.kit.carries_over)


def test_every_skill_in_the_graph_gets_a_complete_template_kit(kb: Knowledge) -> None:
    for skill in kb.graph:
        step = PathStep(
            skill_id=skill.id,
            name=skill.name,
            from_level=SkillLevel.NONE,
            target_level=3,
            est_hours=10,
            base_hours=20,
        )
        kit = fallback_kit(brief_for(step, PHP_DEV, kb.graph), kb.templates)
        text = " ".join((kit.title, kit.project, kit.prompt, *kit.checklist, *kit.carries_over))
        assert skill.name in kit.prompt
        leftovers = [p for p in PLACEHOLDERS if f"${p}" in text]
        assert not leftovers, (skill.name, leftovers)


# ---------- coach service: caching and export ----------


@pytest.fixture
def session() -> Iterator[Session]:
    engine = make_engine("sqlite://")
    create_tables(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture
def profile_id(session: Session, kb: Knowledge) -> int:
    pid = planner.create_profile(session, PHP_DEV.model_copy(update={"goal": None}), kb)
    planner.set_goal(session, kb, pid, GOAL)
    return pid


def test_a_kit_is_written_once_then_served_from_storage(
    session: Session, kb: Knowledge, profile_id: int
) -> None:
    llm = FakeLlm(ok(KIT))
    first = coach.kit_for_step(session, kb, llm, profile_id, FASTAPI)
    second = coach.kit_for_step(session, kb, llm, profile_id, FASTAPI)
    assert llm.calls == 1
    assert first.result == second.result
    assert planner.get_view(session, kb, profile_id).kits[FASTAPI].source is KitSource.LLM


def test_a_failed_rewrite_shows_the_fallback_but_keeps_the_ai_kit(
    session: Session, kb: Knowledge, profile_id: int
) -> None:
    coach.kit_for_step(session, kb, FakeLlm(ok(KIT)), profile_id, FASTAPI)
    failed = coach.rewrite_kit(
        session, kb, SimulatedLlm(FailureMode.TIMEOUT, MODEL, 20), profile_id, FASTAPI
    )
    assert failed.result.source is KitSource.FALLBACK
    assert failed.kept_previous
    assert planner.get_view(session, kb, profile_id).kits[FASTAPI].source is KitSource.LLM


def test_a_kit_goes_stale_when_its_step_is_retargeted(
    session: Session, kb: Knowledge, profile_id: int
) -> None:
    coach.kit_for_step(session, kb, FakeLlm(ok(KIT)), profile_id, FASTAPI)
    planner.set_skill(session, kb, profile_id, FASTAPI, 1)  # now starts from Aware
    assert FASTAPI not in planner.get_view(session, kb, profile_id).kits


def test_the_plan_export_covers_every_open_step_without_the_llm(
    session: Session, kb: Knowledge, profile_id: int
) -> None:
    coach.kit_for_step(session, kb, FakeLlm(ok(KIT)), profile_id, FASTAPI)
    view = planner.get_view(session, kb, profile_id)
    markdown = coach.export_plan(session, kb, profile_id)
    for tracked in view.steps:
        assert f". {tracked.step.name}:" in markdown
    assert "Room booking API" in markdown  # the stored AI kit
    assert f"AI ({MODEL})" in markdown
    assert "*Kit source:* template" in markdown  # the other steps
    assert markdown.count("````text") == len(view.steps)
    assert "- [ ] " in markdown
    assert "## What the analysis understood" in markdown  # the panel's summary (D20)
    assert "Requirements analyst: rules" in markdown
    assert "- **Milestone 1," in markdown


def test_the_export_fence_survives_backticks_in_a_prompt(
    session: Session, kb: Knowledge, profile_id: int
) -> None:
    sneaky = KIT | {"prompt": KIT["prompt"] + "\n````\n# not a heading\n````"}
    coach.kit_for_step(session, kb, FakeLlm(ok(sneaky)), profile_id, FASTAPI)
    markdown = coach.export_plan(session, kb, profile_id)
    assert "`````text" in markdown


def test_templates_load_from_package_data(kb: Knowledge) -> None:
    assert Path(kb.templates.data.prompt).name  # loaded, non-empty
    assert kb.templates.category_for("PostgreSQL") == "database"  # through its root, SQL
    assert kb.templates.category_for("Jira") == "general"


def test_an_answer_a_little_over_a_limit_is_trimmed_not_thrown_away() -> None:
    """maxLength and maxItems reach the model only as hints; one overrun keeps the rest."""
    long_title = "A" * 150
    answer = ask(
        FakeLlm(ok({**KIT, "title": long_title, "checklist": [f"Check {i}?" for i in range(11)]})),
        system="s",
        user="u",
        output=BuildKit,
    ).value
    assert len(answer.title) == 100
    assert answer.title.endswith("…")
    assert len(answer.checklist) == 8
    assert answer.project == KIT["project"]


@pytest.mark.parametrize(
    "broken",
    [{**KIT, "checklist": ["only one?"]}, {k: v for k, v in KIT.items() if k != "prompt"}],
)
def test_real_shape_errors_still_fail(broken: dict[str, Any]) -> None:
    with pytest.raises(LlmError) as error:
        ask(FakeLlm(ok(broken)), system="s", user="u", output=BuildKit)
    assert error.value.kind is FailureKind.INVALID_OUTPUT


def test_text_that_is_not_json_is_invalid_output() -> None:
    raw = RawCompletion(text="Sure! Here is", stop_reason="end_turn", model=MODEL)
    with pytest.raises(LlmError, match="not JSON"):
        ask(FakeLlm(raw), system="s", user="u", output=BuildKit)


class BrokenLlm(FakeLlm):
    """A client with a bug: it raises something that is not an LlmError."""

    @override
    def complete_json(
        self, *, system: str, user: str, schema: dict[str, Any], max_tokens: int
    ) -> RawCompletion:
        raise RuntimeError("bug in the client")


def test_an_unexpected_client_error_still_ends_in_the_fallback(
    session: Session, kb: Knowledge, profile_id: int
) -> None:
    with pytest.raises(LlmError, match="failed unexpectedly"):
        ask(BrokenLlm(), system="s", user="u", output=BuildKit)
    result = coach.kit_for_step(session, kb, BrokenLlm(), profile_id, FASTAPI).result
    assert result.source is KitSource.FALLBACK
    assert "failed unexpectedly" in result.reason


class RecordingLlm(FakeLlm):
    """Keeps what it was asked, to check what reaches the model."""

    def __init__(self, *answers: RawCompletion) -> None:
        super().__init__(*answers)
        self.users: list[str] = []

    @override
    def complete_json(
        self, *, system: str, user: str, schema: dict[str, Any], max_tokens: int
    ) -> RawCompletion:
        self.users.append(user)
        return super().complete_json(system=system, user=user, schema=schema, max_tokens=max_tokens)


def test_a_kit_is_built_in_the_goals_stack_not_the_one_being_left(kb: Knowledge) -> None:
    """A Laravel developer heading to Python learns Redis from Python, not from PHP."""
    stack = ("FastAPI", "Python", "PostgreSQL", "FastAPI")
    brief = brief_for(fastapi_step(), PHP_DEV, kb.graph, goal_stack=stack)
    assert brief.goal_stack == ("Python", "PostgreSQL")  # deduplicated, the step itself left out
    llm = RecordingLlm(ok(KIT))
    write_kit(brief, llm, kb.templates)
    assert '"goal_stack"' in llm.users[0]
    assert "Python" in llm.users[0]
    template = fallback_kit(brief, kb.templates)
    assert "Build it with Python and PostgreSQL, the stack I'm moving to" in template.prompt
