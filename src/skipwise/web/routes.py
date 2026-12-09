"""Page routes. Each handler parses input, calls one use case, and answers with `_respond`.

`_respond` gives HTMX requests the sections that may have changed, swapped out of band
(D12), and gives plain form posts a 303 redirect, so every page also works without
JavaScript.
"""

import logging
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlmodel import Session

from skipwise.agent.findings import Priority
from skipwise.agent.panel import Verdict
from skipwise.db import repository as repo
from skipwise.domain.goals import Goal, GoalKind
from skipwise.domain.levels import SkillLevel
from skipwise.domain.profile import SkillProfile
from skipwise.services import bridge, coach, demo, planner
from skipwise.services.journeys import JOURNEYS
from skipwise.services.knowledge import Knowledge
from skipwise.web.deps import KnowledgeDep, LlmDep, SessionDep, agent_status
from skipwise.web.forms import (
    BridgeForm,
    DetailsForm,
    GoalForm,
    KitForm,
    PaceForm,
    SimulateForm,
    SkillLevelForm,
    StepForm,
)

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
templates.env.globals["SkillLevel"] = SkillLevel
templates.env.globals["GoalKind"] = GoalKind
templates.env.globals["Priority"] = Priority
templates.env.globals["Verdict"] = Verdict
templates.env.filters["day"] = lambda d: f"{d.day} {d:%b %Y}" if isinstance(d, date) else d

logger = logging.getLogger(__name__)
router = APIRouter()

SearchTarget = Literal["skills", "gaps"]


def is_htmx(request: Request) -> bool:
    return request.headers.get("HX-Request") == "true"


def _dashboard_context(
    request: Request, session: Session, kb: Knowledge, profile_id: int, **extra: Any
) -> dict[str, Any]:
    return {
        "view": planner.get_view(session, kb, profile_id),
        "agent": agent_status(request),
        "graph": kb.graph,
        "presets": kb.catalog.presets,
        **extra,
    }


def _respond(
    request: Request,
    session: Session,
    kb: Knowledge,
    profile_id: int,
    anchor: str,
    *,
    goal_changed: bool = False,
) -> Response:
    if is_htmx(request):
        return templates.TemplateResponse(
            request,
            "partials/_update.html",
            _dashboard_context(request, session, kb, profile_id, goal_changed=goal_changed),
        )
    return RedirectResponse(f"/profiles/{profile_id}#{anchor}", status_code=303)


def _search(
    kb: Knowledge, view: planner.ProfileView, target: SearchTarget, query: str
) -> dict[str, Any]:
    known = (
        {k.skill_id for k in view.profile.skills}
        if target == "skills"
        else {g.skill_id for g in (view.analysis.gaps if view.analysis else ())}
    )
    return {"results": kb.graph.search(query), "known": known, "query": query, "target": target}


@router.get("/health")
def health(request: Request) -> dict[str, str]:
    """Liveness and readiness in one: fails with a 500 when the database can't answer."""
    repo.ping(request.app.state.engine)
    return {"status": "ok"}


@router.get("/", response_class=HTMLResponse)
def home(
    request: Request, session: SessionDep, kb: KnowledgeDep, form: Annotated[BridgeForm, Query()]
) -> HTMLResponse:
    """The landing page (D27). A journey link fills the composer and its preview."""
    return templates.TemplateResponse(
        request,
        "home.html",
        {
            "profiles": repo.list_profiles(session),
            "agent": agent_status(request),
            "form": form,
            "preview": bridge.preview(form, kb) if form.goal else None,
            "journeys": JOURNEYS,
            "skill_count": len(kb.graph),
            "role_count": len(kb.catalog.presets),
        },
    )


@router.get("/bridge/preview", response_class=HTMLResponse)
def bridge_preview(
    request: Request,
    kb: KnowledgeDep,
    form: Annotated[BridgeForm, Query()],
    add: Annotated[str, Query(max_length=80)] = "",
    drop: Annotated[str, Query(max_length=80)] = "",
) -> HTMLResponse:
    """The bridge map as you type: the rules only, no AI, nothing saved.

    `add` and `drop` come from clicking a skill on the map ("I know this", "I don't");
    the answer then also replaces the skills box, out of band.
    """
    skills = form.skills
    if add:
        skills = bridge.add_skill(skills, add)
    if drop:
        skills = bridge.drop_skill(skills, drop, kb)
    given = form.model_copy(update={"skills": skills})
    return templates.TemplateResponse(
        request,
        "partials/_bridge.html",
        {
            "preview": bridge.preview(given, kb),
            "form": given,
            "skills_changed": skills != form.skills,
        },
    )


@router.post("/start")
def start(
    session: SessionDep, kb: KnowledgeDep, llm: LlmDep, form: Annotated[BridgeForm, Form()]
) -> RedirectResponse:
    """One step from the landing page to a saved, analysed plan."""
    profile_id = bridge.start(session, kb, form, llm)
    return RedirectResponse(f"/profiles/{profile_id}", status_code=303)


@router.post("/demo")
def load_demo(session: SessionDep, kb: KnowledgeDep) -> RedirectResponse:
    first = demo.seed_demo_profiles(session, kb)
    return RedirectResponse(f"/profiles/{first}", status_code=303)


@router.post("/profiles")
def create_profile(
    session: SessionDep, kb: KnowledgeDep, form: Annotated[DetailsForm, Form()]
) -> RedirectResponse:
    profile = SkillProfile(display_name=form.display_name, years_experience=form.years_experience)
    return RedirectResponse(
        f"/profiles/{planner.create_profile(session, profile, kb)}", status_code=303
    )


@router.get("/profiles/{profile_id}", response_class=HTMLResponse)
def dashboard(
    request: Request,
    profile_id: int,
    session: SessionDep,
    kb: KnowledgeDep,
    q: Annotated[str, Query(max_length=80)] = "",
    gq: Annotated[str, Query(max_length=80)] = "",
) -> HTMLResponse:
    """The whole dashboard. `q` and `gq` render search results without JavaScript."""
    context = _dashboard_context(request, session, kb, profile_id)
    view = context["view"]
    if q:
        found = _search(kb, view, "skills", q)
        context |= {"skill_results": found["results"], "results": found["results"]}
        context |= {"known": found["known"], "query": q, "target": "skills", "view_id": profile_id}
    if gq:
        found = _search(kb, view, "gaps", gq)
        context |= {"gap_results": found["results"], "gap_known": found["known"]}
        context |= {"gap_query": gq, "view_id": profile_id}
    return templates.TemplateResponse(request, "dashboard.html", context)


@router.get("/profiles/{profile_id}/search", response_class=HTMLResponse)
def search(
    request: Request,
    profile_id: int,
    session: SessionDep,
    kb: KnowledgeDep,
    target: Annotated[SearchTarget, Query(alias="for")] = "skills",
    q: Annotated[str, Query(max_length=80)] = "",
    gq: Annotated[str, Query(max_length=80)] = "",
) -> HTMLResponse:
    """Live search results for the skill picker or the gap adder (an HTML fragment)."""
    view = planner.get_view(session, kb, profile_id)
    context = _search(kb, view, target, gq if target == "gaps" else q)
    context |= {"view_id": profile_id, "graph": kb.graph}
    return templates.TemplateResponse(request, "partials/_search_results.html", context)


@router.post("/profiles/{profile_id}/details")
def update_details(
    request: Request,
    profile_id: int,
    session: SessionDep,
    kb: KnowledgeDep,
    form: Annotated[DetailsForm, Form()],
) -> Response:
    planner.update_details(
        session, kb, profile_id, display_name=form.display_name, years=form.years_experience
    )
    return _respond(request, session, kb, profile_id, "skills")


@router.post("/profiles/{profile_id}/pace")
def set_pace(
    request: Request,
    profile_id: int,
    session: SessionDep,
    kb: KnowledgeDep,
    form: Annotated[PaceForm, Form()],
) -> Response:
    planner.set_pace(session, profile_id, form.hours_per_week)
    return _respond(request, session, kb, profile_id, "headline")


@router.post("/profiles/{profile_id}/skills")
def set_skill(
    request: Request,
    profile_id: int,
    session: SessionDep,
    kb: KnowledgeDep,
    form: Annotated[SkillLevelForm, Form()],
) -> Response:
    planner.set_skill(session, kb, profile_id, form.skill_id, form.level)
    return _respond(request, session, kb, profile_id, "skills")


@router.post("/profiles/{profile_id}/skills/{skill_id}/delete")
def remove_skill(
    request: Request, profile_id: int, skill_id: int, session: SessionDep, kb: KnowledgeDep
) -> Response:
    planner.remove_skill(session, kb, profile_id, skill_id)
    return _respond(request, session, kb, profile_id, "skills")


@router.post("/profiles/{profile_id}/goal")
def set_goal(
    request: Request,
    profile_id: int,
    session: SessionDep,
    kb: KnowledgeDep,
    llm: LlmDep,
    form: Annotated[GoalForm, Form()],
) -> Response:
    planner.set_goal(session, kb, profile_id, Goal(kind=form.kind, text=form.text), llm)
    return _respond(request, session, kb, profile_id, "goal", goal_changed=True)


@router.post("/profiles/{profile_id}/analysis")
def reanalyze(
    request: Request, profile_id: int, session: SessionDep, kb: KnowledgeDep, llm: LlmDep
) -> Response:
    """Run the analysis panel again for the current goal (D20)."""
    planner.reanalyze(session, kb, profile_id, llm)
    return _respond(request, session, kb, profile_id, "analysis")


@router.post("/profiles/{profile_id}/gaps")
def add_gap(
    request: Request,
    profile_id: int,
    session: SessionDep,
    kb: KnowledgeDep,
    form: Annotated[SkillLevelForm, Form()],
) -> Response:
    planner.add_gap(session, kb, profile_id, form.skill_id, form.level)
    return _respond(request, session, kb, profile_id, "gaps")


@router.post("/profiles/{profile_id}/gaps/{skill_id}/remove")
def remove_gap(
    request: Request, profile_id: int, skill_id: int, session: SessionDep, kb: KnowledgeDep
) -> Response:
    planner.remove_gap(session, kb, profile_id, skill_id)
    return _respond(request, session, kb, profile_id, "gaps")


@router.post("/profiles/{profile_id}/steps/{skill_id}")
def mark_step(
    request: Request,
    profile_id: int,
    skill_id: int,
    session: SessionDep,
    kb: KnowledgeDep,
    form: Annotated[StepForm, Form()],
) -> Response:
    planner.mark_step(session, kb, profile_id, skill_id, done=form.done)
    return _respond(request, session, kb, profile_id, "path")


@router.post("/profiles/{profile_id}/kits/{skill_id}")
def build_kit(
    request: Request,
    profile_id: int,
    skill_id: int,
    session: SessionDep,
    kb: KnowledgeDep,
    llm: LlmDep,
    form: Annotated[KitForm, Form()],
) -> Response:
    """Write (or show the stored) build kit for one step; HTMX swaps it into the step."""
    write = coach.rewrite_kit if form.again else coach.kit_for_step
    step_kit = write(session, kb, llm, profile_id, skill_id)
    if is_htmx(request):
        return templates.TemplateResponse(request, "partials/_kit_response.html", {"sk": step_kit})
    return RedirectResponse(f"/profiles/{profile_id}/kits/{skill_id}", status_code=303)


@router.get("/profiles/{profile_id}/kits/{skill_id}", response_class=HTMLResponse)
def show_kit(
    request: Request, profile_id: int, skill_id: int, session: SessionDep, kb: KnowledgeDep
) -> HTMLResponse:
    """The kit on its own page (no JavaScript needed), never calling the LLM."""
    step_kit = coach.stored_or_template_kit(session, kb, profile_id, skill_id)
    return templates.TemplateResponse(
        request, "kit.html", {"sk": step_kit, "agent": agent_status(request)}
    )


@router.get("/profiles/{profile_id}/plan.md")
def export_plan(profile_id: int, session: SessionDep, kb: KnowledgeDep) -> Response:
    """The whole plan as Markdown, ready to keep in a repo and start in a coding agent."""
    return Response(
        coach.export_plan(session, kb, profile_id),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="skipwise-plan.md"'},
    )


@router.post("/agent/simulate")
def simulate_failure(request: Request, form: Annotated[SimulateForm, Form()]) -> Response:
    """Make the next LLM calls fail on purpose (or go live again), to show the fallbacks."""
    request.app.state.failure_mode = form.mode
    logger.info("failure simulator: %s", form.mode.value)
    if is_htmx(request):
        return templates.TemplateResponse(
            request, "partials/_agent_update.html", {"agent": agent_status(request)}
        )
    return RedirectResponse(form.back, status_code=303)
