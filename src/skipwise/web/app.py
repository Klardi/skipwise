"""The FastAPI app factory: wires settings, storage, reference data and routes."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from skipwise.config import Settings, get_settings
from skipwise.db.repository import ProfileNotFoundError, create_tables, make_engine
from skipwise.domain.progress import StepNotFoundError
from skipwise.domain.skills import UnknownSkillError
from skipwise.services.knowledge import load_knowledge
from skipwise.web.routes import router, templates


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
        return templates.TemplateResponse(
            request, "error.html", {"message": str(exc)}, status_code=404
        )

    @app.exception_handler(UnknownSkillError)
    @app.exception_handler(StepNotFoundError)
    async def bad_skill(request: Request, exc: KeyError) -> HTMLResponse:
        return templates.TemplateResponse(
            request, "error.html", {"message": f"unknown skill or step: {exc}"}, status_code=400
        )

    return app
