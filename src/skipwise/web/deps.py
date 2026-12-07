"""Request dependencies: the database session and the reference data."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlmodel import Session

from skipwise.services.knowledge import Knowledge


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session:
        yield session


def get_knowledge(request: Request) -> Knowledge:
    knowledge: Knowledge = request.app.state.knowledge
    return knowledge


SessionDep = Annotated[Session, Depends(get_session)]
KnowledgeDep = Annotated[Knowledge, Depends(get_knowledge)]
