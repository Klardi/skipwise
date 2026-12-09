"""The one door to the LLM: a raw JSON completion, then validation into a Pydantic model."""

import json
import logging
import time
from enum import StrEnum
from typing import Any, Protocol, override

import anthropic
from anthropic import transform_schema
from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError

logger = logging.getLogger(__name__)


class FailureKind(StrEnum):
    NO_KEY = "no API key"
    DISABLED = "disabled in settings"
    TIMEOUT = "timed out"
    API_ERROR = "API error"
    REFUSED = "declined to answer"
    INVALID_OUTPUT = "invalid output"


class LlmError(Exception):
    """Any reason the LLM gave no usable answer. Callers fall back and show `explain()`."""

    def __init__(self, kind: FailureKind, detail: str) -> None:
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail

    def explain(self) -> str:
        return f"AI unavailable ({self.kind}): {self.detail}."


class RawCompletion(BaseModel):
    """What came back, before any parsing: the text, why generation stopped, and who wrote it."""

    model_config = ConfigDict(frozen=True)

    text: str
    stop_reason: str | None
    model: str


class JsonLlm(Protocol):
    """Anything that can answer a prompt with JSON for a schema (the real API, or a fake)."""

    @property
    def model(self) -> str: ...

    def complete_json(
        self, *, system: str, user: str, schema: dict[str, Any], max_tokens: int
    ) -> RawCompletion: ...


class Answer[M: BaseModel](BaseModel):
    """A validated answer, with the model that wrote it and how long it took."""

    model_config = ConfigDict(frozen=True)

    value: M
    model: str
    seconds: float


def fit_to_schema(data: Any, output: type[BaseModel]) -> Any:
    """Trim text and lists the model made longer than the schema allows.

    Structured outputs pass `maxLength` and `maxItems` to the model only as hints, so a
    good answer can overrun one limit by a few words. Trimming keeps the rest of it;
    missing fields, wrong types and too few items still fail validation.
    """
    schema = output.model_json_schema()
    return _fit(data, schema, schema.get("$defs", {}))


def _fit(data: Any, schema: dict[str, Any], defs: dict[str, Any]) -> Any:
    if ref := schema.get("$ref"):
        return _fit(data, defs[ref.rsplit("/", 1)[-1]], defs)
    for option in schema.get("anyOf", ()):
        if option.get("type") != "null" and data is not None:
            return _fit(data, option, defs)
    match data:
        case str() if (limit := schema.get("maxLength")) and len(data) > limit:
            return data[: limit - 1].rstrip() + "…"
        case list():
            limit = schema.get("maxItems", len(data))
            items = schema.get("items") or {}
            return [_fit(item, items, defs) for item in data[:limit]]
        case dict():
            props = schema.get("properties", {})
            return {key: _fit(value, props.get(key, {}), defs) for key, value in data.items()}
        case _:
            return data


def ask[M: BaseModel](
    llm: JsonLlm, *, system: str, user: str, output: type[M], max_tokens: int = 8000
) -> Answer[M]:
    """Ask for JSON matching `output`, and validate it. Raises LlmError on any problem."""
    started = time.perf_counter()
    try:
        raw = llm.complete_json(
            system=system, user=user, schema=transform_schema(output), max_tokens=max_tokens
        )
    except LlmError:
        raise
    except Exception as error:  # a bug in a client must still end in a fallback, not a 500
        logger.exception("unexpected error from the LLM client")
        raise LlmError(FailureKind.API_ERROR, "the AI client failed unexpectedly") from error
    if raw.stop_reason == "refusal":
        raise LlmError(FailureKind.REFUSED, "the model declined this request")
    if raw.stop_reason == "max_tokens":
        raise LlmError(FailureKind.INVALID_OUTPUT, "the answer was cut off before it ended")
    try:
        value = output.model_validate(fit_to_schema(json.loads(raw.text), output))
    except json.JSONDecodeError as error:
        raise LlmError(FailureKind.INVALID_OUTPUT, "the answer was not JSON") from error
    except ValidationError as error:
        fields = sorted({".".join(str(p) for p in e["loc"]) or "answer" for e in error.errors()})
        raise LlmError(
            FailureKind.INVALID_OUTPUT, f"the answer did not match the schema ({', '.join(fields)})"
        ) from error
    seconds = time.perf_counter() - started
    logger.info("llm answer: model=%s output=%s %.1fs", raw.model, output.__name__, seconds)
    return Answer(value=value, model=raw.model, seconds=seconds)


class AnthropicLlm(JsonLlm):
    """The real thing: Claude through the official SDK, with a timeout and bounded retries."""

    def __init__(
        self,
        *,
        api_key: SecretStr,
        model: str,
        timeout: float,
        max_retries: int,
        http_client: anthropic.DefaultHttpxClient | None = None,
    ) -> None:
        self._model = model
        self._timeout = timeout
        self._client = anthropic.Anthropic(
            api_key=api_key.get_secret_value(),
            timeout=timeout,
            max_retries=max_retries,
            http_client=http_client,
        )

    @property
    @override
    def model(self) -> str:
        return self._model

    @override
    def complete_json(
        self, *, system: str, user: str, schema: dict[str, Any], max_tokens: int
    ) -> RawCompletion:
        try:
            message = self._client.messages.create(
                model=self._model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={
                    "effort": "low",
                    "format": {"type": "json_schema", "schema": schema},
                },
            )
        except anthropic.APITimeoutError as error:  # before APIConnectionError: a subclass
            raise LlmError(FailureKind.TIMEOUT, f"no answer within {self._timeout:g} s") from error
        except anthropic.AuthenticationError as error:
            raise LlmError(FailureKind.API_ERROR, "the API key was rejected") from error
        except anthropic.RateLimitError as error:
            raise LlmError(FailureKind.API_ERROR, "rate limited, try again soon") from error
        except anthropic.APIStatusError as error:
            raise LlmError(
                FailureKind.API_ERROR, f"the API answered {error.status_code}"
            ) from error
        except anthropic.APIConnectionError as error:
            raise LlmError(FailureKind.API_ERROR, "could not reach the API") from error
        except anthropic.APIError as error:  # any other SDK error, e.g. a malformed response
            raise LlmError(FailureKind.API_ERROR, "the API gave an unexpected answer") from error
        text = "".join(block.text for block in message.content if block.type == "text")
        return RawCompletion(text=text, stop_reason=message.stop_reason, model=message.model)


class UnavailableLlm(JsonLlm):
    """Stands in when there is no key or the LLM is disabled: every call fails the same way."""

    def __init__(self, kind: FailureKind, detail: str, model: str) -> None:
        self._failure = (kind, detail)
        self._model = model

    @property
    @override
    def model(self) -> str:
        return self._model

    @override
    def complete_json(
        self, *, system: str, user: str, schema: dict[str, Any], max_tokens: int
    ) -> RawCompletion:
        raise LlmError(*self._failure)


class FailureMode(StrEnum):
    """What the failure simulator does to the next LLM calls (a demo and testing tool)."""

    OFF = "off"
    TIMEOUT = "timeout"
    API_ERROR = "api_error"
    BAD_OUTPUT = "bad_output"
    REFUSAL = "refusal"
    NO_KEY = "no_key"

    @property
    def label(self) -> str:
        return {
            FailureMode.OFF: "Live",
            FailureMode.TIMEOUT: "Simulate timeout",
            FailureMode.API_ERROR: "Simulate API error",
            FailureMode.BAD_OUTPUT: "Simulate bad output",
            FailureMode.REFUSAL: "Simulate refusal",
            FailureMode.NO_KEY: "Simulate no key",
        }[self]

    @property
    def description(self) -> str:
        """What the user sees happen, for the simulator's menu."""
        return {
            FailureMode.OFF: "Calls go to the model when an API key is set.",
            FailureMode.TIMEOUT: "The model takes too long and the call is cut off.",
            FailureMode.API_ERROR: "The API answers with an error, like an overload.",
            FailureMode.BAD_OUTPUT: "The model answers, but not in the required shape.",
            FailureMode.REFUSAL: "The model declines to answer.",
            FailureMode.NO_KEY: "No API key is configured.",
        }[self]


class SimulatedLlm(JsonLlm):
    """Fails on purpose, in the same shapes the real client produces.

    Timeouts and API errors arrive as the LlmError the real client raises; bad output and
    refusals arrive as raw completions, so they go through the real validation in `ask`.
    """

    def __init__(self, mode: FailureMode, model: str, timeout: float) -> None:
        self._mode = mode
        self._model = model
        self._timeout = timeout

    @property
    @override
    def model(self) -> str:
        return self._model

    @override
    def complete_json(
        self, *, system: str, user: str, schema: dict[str, Any], max_tokens: int
    ) -> RawCompletion:
        match self._mode:
            case FailureMode.TIMEOUT:
                raise LlmError(
                    FailureKind.TIMEOUT, f"no answer within {self._timeout:g} s (simulated)"
                )
            case FailureMode.API_ERROR:
                raise LlmError(FailureKind.API_ERROR, "the API answered 529 (simulated)")
            case FailureMode.NO_KEY:
                raise LlmError(FailureKind.NO_KEY, "no key is set (simulated)")
            case FailureMode.REFUSAL:
                return RawCompletion(text="", stop_reason="refusal", model=self._model)
            case _:  # BAD_OUTPUT (OFF never reaches a SimulatedLlm)
                return RawCompletion(
                    text='{"title": "TODO", "skills": "none"}',
                    stop_reason="end_turn",
                    model=self._model,
                )


def connect(
    api_key: SecretStr | None, *, enabled: bool, model: str, timeout: float, max_retries: int
) -> JsonLlm:
    """The LLM the app should use: Claude when configured, else a stand-in that says why."""
    if not enabled:
        return UnavailableLlm(FailureKind.DISABLED, "turned off with SKIPWISE_LLM_ENABLED", model)
    if api_key is None or not api_key.get_secret_value().strip():
        return UnavailableLlm(FailureKind.NO_KEY, "set ANTHROPIC_API_KEY to turn the AI on", model)
    return AnthropicLlm(api_key=api_key, model=model, timeout=timeout, max_retries=max_retries)
