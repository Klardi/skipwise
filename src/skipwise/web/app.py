"""The FastAPI app factory: wires settings, storage, reference data, routes and error pages."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from skipwise.config import Settings, get_settings
from skipwise.db.repository import ProfileNotFoundError, create_tables, make_engine
from skipwise.domain.progress import StepNotFoundError
from skipwise.domain.skills import UnknownSkillError
from skipwise.services.knowledge import load_knowledge
from skipwise.web.routes import is_htmx, router, templates


def _error(request: Request, message: str, status_code: int) -> HTMLResponse:
    """A toast for HTMX requests (swapped out of band), a full error page otherwise."""
    template = "partials/_toast.html" if is_htmx(request) else "error.html"
    return templates.TemplateResponse(
        request, template, {"message": message}, status_code=status_code
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the app. Tests pass their own Settings (for example in-memory SQLite)."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.engine = make_engine(settings.database_url)
        create_tables(app.state.engine)
        app.state.knowledge = load_knowledge(settings.skills_path)
        yield
        app.state.engine.dispose()

    app = FastAPI(title="Skipwise", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
    app.include_router(router)

    @app.exception_handler(ProfileNotFoundError)
    async def profile_not_found(request: Request, exc: ProfileNotFoundError) -> HTMLResponse:
        return _error(request, str(exc), 404)

    @app.exception_handler(UnknownSkillError)
    @app.exception_handler(StepNotFoundError)
    async def bad_skill(request: Request, exc: KeyError) -> HTMLResponse:
        return _error(request, f"Unknown skill or step: {exc}", 400)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, exc: RequestValidationError) -> HTMLResponse:
        fields = sorted({str(e["loc"][-1]) for e in exc.errors() if e.get("loc")})
        return _error(request, f"Please check: {', '.join(fields) or 'the form'}.", 422)

    return app
