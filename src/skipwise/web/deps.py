"""Request dependencies: the database session, the reference data, the LLM and guards."""

from collections.abc import Iterator
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, Request
from pydantic import BaseModel, ConfigDict
from sqlmodel import Session

from skipwise.agent.llm import AnthropicLlm, FailureMode, JsonLlm, SimulatedLlm
from skipwise.services.connection import Verifier
from skipwise.services.knowledge import Knowledge

LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})


class NotLocalError(PermissionError):
    """A settings request that did not come from this machine, by this machine's name."""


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


def require_local(request: Request) -> None:
    """Settings may be read and changed only from this machine (D23).

    Both the client address and the Host header must be loopback. The Host check stops DNS
    rebinding: a page on another site whose name resolves to 127.0.0.1 sends its own name
    as Host, so the same-origin check alone would let it through.
    """
    client = request.client.host if request.client else None
    host = urlsplit(f"//{request.headers.get('host', '')}").hostname
    if client not in LOOPBACK or host not in LOOPBACK:
        raise NotLocalError


def get_verifier(request: Request) -> Verifier:
    verify: Verifier = request.app.state.verify_key
    return verify


SessionDep = Annotated[Session, Depends(get_session)]
KnowledgeDep = Annotated[Knowledge, Depends(get_knowledge)]
LlmDep = Annotated[JsonLlm, Depends(get_llm)]
VerifierDep = Annotated[Verifier, Depends(get_verifier)]
