"""Request dependencies: the database session, the reference data and the LLM."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from pydantic import BaseModel, ConfigDict
from sqlmodel import Session

from skipwise.agent.llm import AnthropicLlm, FailureMode, JsonLlm, SimulatedLlm
from skipwise.services.knowledge import Knowledge


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session:
        yield session


def get_knowledge(request: Request) -> Knowledge:
    knowledge: Knowledge = request.app.state.knowledge
    return knowledge


def get_llm(request: Request) -> JsonLlm:
    """The configured LLM, or the failure simulator when the user turned it on."""
    llm: JsonLlm = request.app.state.llm
    mode: FailureMode = request.app.state.failure_mode
    if mode is FailureMode.OFF:
        return llm
    return SimulatedLlm(mode, llm.model, request.app.state.settings.llm_timeout_seconds)


class AgentStatus(BaseModel):
    """What the top bar says about the AI: live or not, and what is being simulated."""

    model_config = ConfigDict(frozen=True)

    model: str
    live: bool
    mode: FailureMode

    @property
    def modes(self) -> tuple[FailureMode, ...]:
        return tuple(FailureMode)


def agent_status(request: Request) -> AgentStatus:
    llm: JsonLlm = request.app.state.llm
    return AgentStatus(
        model=llm.model,
        live=isinstance(llm, AnthropicLlm),
        mode=request.app.state.failure_mode,
    )


SessionDep = Annotated[Session, Depends(get_session)]
KnowledgeDep = Annotated[Knowledge, Depends(get_knowledge)]
LlmDep = Annotated[JsonLlm, Depends(get_llm)]
