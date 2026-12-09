"""Check an API key before it replaces a working one (D23).

The check looks up the chosen model, which costs nothing, proves the key is accepted, and
proves this key may use that model. The key itself never appears in a reason or a log.
"""

import logging

import anthropic
from pydantic import BaseModel, ConfigDict, SecretStr

logger = logging.getLogger(__name__)


class KeyCheck(BaseModel):
    """The answer to "does this key work with this model?", with a reason a person can act on."""

    model_config = ConfigDict(frozen=True)

    ok: bool
    reason: str


def verify_key(
    api_key: SecretStr,
    *,
    model: str,
    timeout: float,
    http_client: anthropic.DefaultHttpxClient | None = None,
) -> KeyCheck:
    """Ask the API whether `api_key` can use `model`. Never raises for an API failure."""
    client = anthropic.Anthropic(
        api_key=api_key.get_secret_value(), timeout=timeout, max_retries=0, http_client=http_client
    )
    try:
        client.models.retrieve(model)
    except anthropic.APIError as error:
        return KeyCheck(ok=False, reason=why_refused(error, model=model, timeout=timeout))
    finally:
        client.close()
    return KeyCheck(ok=True, reason=f"the key works with {model}")


def why_refused(error: anthropic.APIError, *, model: str, timeout: float) -> str:
    """A reason a person can act on. Timeout is matched before connection: it is a subclass."""
    match error:
        case anthropic.AuthenticationError():
            reason = "the API rejected this key"
        case anthropic.PermissionDeniedError():
            reason = f"this key has no access to {model}"
        case anthropic.NotFoundError():
            reason = f"{model} is not available to this key"
        case anthropic.APITimeoutError():
            reason = f"no answer within {timeout:g} s; try again"
        case anthropic.APIConnectionError():
            reason = "could not reach the API; check the connection"
        case anthropic.APIStatusError(status_code=status):
            logger.warning("key check failed with HTTP %s", status)
            reason = f"the API answered {status}; try again"
        case _:
            reason = "the API gave an unexpected answer; try again"
    return reason
