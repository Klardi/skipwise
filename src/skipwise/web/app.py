"""The FastAPI app factory: wires settings, storage, reference data, routes and error pages."""

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from skipwise.agent.keys import verify_key
from skipwise.agent.llm import AnthropicLlm, FailureMode
from skipwise.config import Settings, get_settings
from skipwise.db.repository import ProfileNotFoundError, create_tables, make_engine
from skipwise.domain.progress import StepNotFoundError
from skipwise.domain.skills import UnknownSkillError
from skipwise.logs import configure_logging
from skipwise.services.connection import KeyRejectedError, llm_for
from skipwise.services.knowledge import load_knowledge
from skipwise.services.planner import NoGoalError
from skipwise.web.deps import NotLocalError
from skipwise.web.routes import is_htmx, router, templates
from skipwise.web.settings import router as settings_router

logger = logging.getLogger(__name__)


def _error(request: Request, message: str, status_code: int) -> HTMLResponse:
    """A toast for HTMX requests (swapped out of band), a full error page otherwise."""
    template = "partials/_toast.html" if is_htmx(request) else "error.html"
    return templates.TemplateResponse(
        request, template, {"message": message}, status_code=status_code
    )


def same_origin(request: Request) -> bool:
    """False when a browser says this request comes from another site.

    Browsers send Origin (and Sec-Fetch-Site) on form POSTs. Without the check, any page
    the user visits could submit a form to the app on 127.0.0.1 (CSRF). Clients that send
    neither header, like curl or tests, are allowed.
    """
    if request.headers.get("sec-fetch-site") == "cross-site":
        return False
    origin = request.headers.get("origin")
    return origin is None or urlsplit(origin).netloc == request.headers.get("host")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the app. Tests pass their own Settings (for example in-memory SQLite)."""
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.engine = make_engine(settings.database_url)
        create_tables(app.state.engine)
        app.state.knowledge = load_knowledge(settings.skills_path)
        app.state.settings = settings
        app.state.llm = llm_for(settings)
        app.state.verify_key = lambda key, model: verify_key(
            key, model=model, timeout=settings.llm_timeout_seconds
        )
        app.state.failure_mode = FailureMode.OFF
        logger.info(
            "llm: %s (%s)",
            app.state.llm.model,
            "live" if isinstance(app.state.llm, AnthropicLlm) else "fallbacks only",
        )
        logger.info("ready: %d skills loaded", len(app.state.knowledge.graph))
        yield
        app.state.engine.dispose()

    app = FastAPI(title="Skipwise", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
    app.include_router(router)
    app.include_router(settings_router)

    @app.middleware("http")
    async def refuse_cross_site_posts(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.method == "POST" and not same_origin(request):
            logger.warning("refused a cross-site POST to %s", request.url.path)
            return _error(request, "This form was sent from another site.", 403)
        return await call_next(request)

    @app.exception_handler(ProfileNotFoundError)
    async def profile_not_found(request: Request, exc: ProfileNotFoundError) -> HTMLResponse:
        return _error(request, str(exc), 404)

    @app.exception_handler(UnknownSkillError)
    @app.exception_handler(StepNotFoundError)
    async def bad_skill(request: Request, exc: KeyError) -> HTMLResponse:
        return _error(request, f"Unknown skill or step: {exc}", 400)

    @app.exception_handler(NoGoalError)
    async def no_goal(request: Request, _exc: NoGoalError) -> HTMLResponse:
        return _error(request, "Set a goal first: there is nothing to analyse yet.", 400)

    @app.exception_handler(NotLocalError)
    async def not_local(request: Request, _exc: NotLocalError) -> HTMLResponse:
        logger.warning("refused a settings request from outside this machine")
        return _error(request, "Settings can only be opened on the computer running Skipwise.", 403)

    @app.exception_handler(KeyRejectedError)
    async def key_rejected(request: Request, exc: KeyRejectedError) -> HTMLResponse:
        return _error(request, f"Not saved: {exc}. Nothing was changed.", 400)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, exc: RequestValidationError) -> HTMLResponse:
        fields = sorted({str(e["loc"][-1]) for e in exc.errors() if e.get("loc")})
        return _error(request, f"Please check: {', '.join(fields) or 'the form'}.", 422)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> HTMLResponse:
        logger.error("unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
        return _error(request, "Something went wrong on our side. It has been logged.", 500)

    return app
