"""Page routes. Each handler parses input, calls one use case, and redirects or renders.

Every POST answers with a 303 redirect to the page, so the app works without JavaScript;
HTMX follows the redirect and swaps only the workspace.
"""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from skipwise.db import repository as repo
from skipwise.domain.goals import Goal, GoalKind
from skipwise.domain.levels import SkillLevel
from skipwise.domain.profile import SkillProfile
from skipwise.services import planner
from skipwise.web.deps import KnowledgeDep, SessionDep, form_body
from skipwise.web.forms import DetailsForm, GoalForm, SkillLevelForm, StepForm

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
templates.env.globals["SkillLevel"] = SkillLevel
templates.env.globals["GoalKind"] = GoalKind

router = APIRouter()


def _to_profile(profile_id: int, anchor: str = "") -> RedirectResponse:
    url = f"/profiles/{profile_id}" + (f"#{anchor}" if anchor else "")
    return RedirectResponse(url, status_code=303)


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/", response_class=HTMLResponse)
def home(request: Request, session: SessionDep) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "home.html", {"profiles": repo.list_profiles(session)}
    )


@router.post("/profiles")
def create_profile(
    session: SessionDep,
    kb: KnowledgeDep,
    form: Annotated[DetailsForm, Depends(form_body(DetailsForm))],
) -> RedirectResponse:
    profile = SkillProfile(display_name=form.display_name, years_experience=form.years_experience)
    return _to_profile(planner.create_profile(session, profile, kb))


@router.get("/profiles/{profile_id}", response_class=HTMLResponse)
def profile_page(
    request: Request, profile_id: int, session: SessionDep, kb: KnowledgeDep
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "profile.html",
        {
            "view": planner.get_view(session, kb, profile_id),
            "graph": kb.graph,
            "all_skills": kb.graph.sorted_by_name(),
            "presets": kb.catalog.presets,
        },
    )


@router.post("/profiles/{profile_id}/details")
def update_details(
    profile_id: int,
    session: SessionDep,
    kb: KnowledgeDep,
    form: Annotated[DetailsForm, Depends(form_body(DetailsForm))],
) -> RedirectResponse:
    planner.update_details(
        session, kb, profile_id, display_name=form.display_name, years=form.years_experience
    )
    return _to_profile(profile_id, "profile")


@router.post("/profiles/{profile_id}/skills")
def set_skill(
    profile_id: int,
    session: SessionDep,
    kb: KnowledgeDep,
    form: Annotated[SkillLevelForm, Depends(form_body(SkillLevelForm))],
) -> RedirectResponse:
    planner.set_skill(session, kb, profile_id, form.skill_id, form.level)
    return _to_profile(profile_id, "profile")


@router.post("/profiles/{profile_id}/skills/{skill_id}/delete")
def remove_skill(
    profile_id: int, skill_id: int, session: SessionDep, kb: KnowledgeDep
) -> RedirectResponse:
    planner.remove_skill(session, kb, profile_id, skill_id)
    return _to_profile(profile_id, "profile")


@router.post("/profiles/{profile_id}/goal")
def set_goal(
    profile_id: int,
    session: SessionDep,
    kb: KnowledgeDep,
    form: Annotated[GoalForm, Depends(form_body(GoalForm))],
) -> RedirectResponse:
    planner.set_goal(session, kb, profile_id, Goal(kind=form.kind, text=form.text))
    return _to_profile(profile_id, "goal")


@router.post("/profiles/{profile_id}/gaps")
def add_gap(
    profile_id: int,
    session: SessionDep,
    kb: KnowledgeDep,
    form: Annotated[SkillLevelForm, Depends(form_body(SkillLevelForm))],
) -> RedirectResponse:
    planner.add_gap(session, kb, profile_id, form.skill_id, form.level)
    return _to_profile(profile_id, "gaps")


@router.post("/profiles/{profile_id}/gaps/{skill_id}/remove")
def remove_gap(
    profile_id: int, skill_id: int, session: SessionDep, kb: KnowledgeDep
) -> RedirectResponse:
    planner.remove_gap(session, kb, profile_id, skill_id)
    return _to_profile(profile_id, "gaps")


@router.post("/profiles/{profile_id}/steps/{skill_id}")
def mark_step(
    profile_id: int,
    skill_id: int,
    session: SessionDep,
    kb: KnowledgeDep,
    form: Annotated[StepForm, Depends(form_body(StepForm))],
) -> RedirectResponse:
    planner.mark_step(session, kb, profile_id, skill_id, done=form.done)
    return _to_profile(profile_id, "path")
