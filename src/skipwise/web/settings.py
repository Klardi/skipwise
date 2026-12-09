"""The Settings page: the Claude API key, the model and the AI switch (D22, D23).

Every route here is local-only. Changes are written to .env and the new LLM is swapped
into the running app, so the next AI call uses it without a restart.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from skipwise.config import Settings
from skipwise.services import connection
from skipwise.web.deps import VerifierDep, agent_status, require_local
from skipwise.web.forms import BehaviourForm, KeyForm
from skipwise.web.routes import is_htmx, templates

router = APIRouter(prefix="/settings", dependencies=[Depends(require_local)])


def _context(request: Request) -> dict[str, object]:
    state = request.app.state
    return {"agent": agent_status(request), "conn": connection.view(state.settings, state.llm)}


def _apply(request: Request, settings: Settings, message: str) -> Response:
    """Swap in the new settings and LLM, then answer with the changed sections."""
    request.app.state.settings = settings
    request.app.state.llm = connection.llm_for(settings)
    if not is_htmx(request):
        return RedirectResponse("/settings", status_code=303)
    return templates.TemplateResponse(
        request, "partials/_settings_update.html", {**_context(request), "message": message}
    )


@router.get("", response_class=HTMLResponse)
def show(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "settings.html", _context(request))


@router.post("/key")
def save_key(request: Request, form: Annotated[KeyForm, Form()], verify: VerifierDep) -> Response:
    settings = connection.save_key(request.app.state.settings, form.api_key, verify)
    return _apply(request, settings, "Key verified and saved. The AI is using it now.")


@router.post("/key/remove")
def remove_key(request: Request) -> Response:
    settings = connection.remove_key(request.app.state.settings)
    return _apply(request, settings, "Key removed. The rules answer until you add one.")


@router.post("/ai")
def set_behaviour(
    request: Request, form: Annotated[BehaviourForm, Form()], verify: VerifierDep
) -> Response:
    settings = connection.set_behaviour(
        request.app.state.settings, enabled=form.enabled, model=form.model, verify=verify
    )
    state = "on" if form.enabled else "off"
    return _apply(request, settings, f"Saved: AI {state}, {form.model}.")
