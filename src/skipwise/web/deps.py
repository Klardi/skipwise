"""Request dependencies: database session, reference data, and typed form bodies."""

from collections.abc import Awaitable, Callable, Iterator
from typing import Annotated
from urllib.parse import parse_qsl

from fastapi import Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError
from sqlmodel import Session

from skipwise.services.knowledge import Knowledge

FORM_CONTENT_TYPE = "application/x-www-form-urlencoded"


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session:
        yield session


def get_knowledge(request: Request) -> Knowledge:
    knowledge: Knowledge = request.app.state.knowledge
    return knowledge


SessionDep = Annotated[Session, Depends(get_session)]
KnowledgeDep = Annotated[Knowledge, Depends(get_knowledge)]


def form_body[M: BaseModel](model: type[M]) -> Callable[[Request], Awaitable[M]]:
    """A dependency that validates a URL-encoded form body into `model`.

    HTML forms and HTMX send `application/x-www-form-urlencoded` by default, which the
    standard library parses; FastAPI's `Form()` would need the python-multipart package.
    """

    async def parse(request: Request) -> M:
        content_type = request.headers.get("content-type", "").split(";")[0].strip()
        if content_type != FORM_CONTENT_TYPE:
            raise HTTPException(status_code=415, detail=f"expected {FORM_CONTENT_TYPE}")
        data = dict(parse_qsl((await request.body()).decode(), keep_blank_values=True))
        try:
            return model.model_validate(data)
        except ValidationError as err:
            raise RequestValidationError(err.errors()) from err

    return parse
