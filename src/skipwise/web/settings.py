"""The Settings page: the Claude API key, the model and the AI switch (D22, D23).

Every route here is local-only. Changes are written to .env and the new LLM is swapped
into the running app, so the next AI call uses it without a restart.
"""

import threading
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from skipwise.config import Settings
from skipwise.services import connection
from skipwise.web.deps import VerifierDep, agent_status, require_local
from skipwise.web.forms import BehaviourForm, KeyForm
from skipwise.web.routes import is_htmx, templates

router = APIRouter(prefix="/settings", dependencies=[Depends(require_local)])

# One settings change at a time: a key check can take seconds, and two overlapping changes
# would each write back the settings they started from.
_CHANGE = threading.Lock()


def _context(request: Request) -> dict[str, object]:
    state = request.app.state
    return {"agent": agent_status(request), "conn": connection.view(state.settings, state.llm)}


def _change(request: Request, change: Callable[[Settings], Settings], message: str) -> Response:
    """Apply `change` to the live settings, swap in the new LLM, and answer."""
    with _CHANGE:
        settings = change(request.app.state.settings)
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
    return _change(
        request,
        lambda current: connection.save_key(current, form.api_key, verify),
        "Key verified and saved. The AI is using it now.",
    )


@router.post("/key/remove")
def remove_key(request: Request) -> Response:
    return _change(
        request, connection.remove_key, "Key removed. The rules answer until you add one."
    )


@router.post("/ai")
def set_behaviour(
    request: Request, form: Annotated[BehaviourForm, Form()], verify: VerifierDep
) -> Response:
    state = "on" if form.enabled else "off"
    return _change(
        request,
        lambda current: connection.set_behaviour(
            current, enabled=form.enabled, model=form.model, verify=verify
        ),
        f"Saved: AI {state}, {form.model}.",
    )
