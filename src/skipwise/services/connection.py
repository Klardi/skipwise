"""The AI connection, as the Settings page reads and changes it (D22, D23).

The key lives in the gitignored .env, the same file Settings reads at startup, so a key set
here survives a restart. A new key is verified before it replaces the old one, and it never
leaves the server: views carry only its last four characters.
"""

import logging
import os
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, SecretStr

from skipwise.agent.keys import KeyCheck
from skipwise.agent.llm import AnthropicLlm, JsonLlm, connect
from skipwise.config import Settings

logger = logging.getLogger(__name__)

KEY_VAR = "ANTHROPIC_API_KEY"
ENABLED_VAR = "SKIPWISE_LLM_ENABLED"
MODEL_VAR = "SKIPWISE_LLM_MODEL"
MASK = "••••••••"
HINT_MIN_LENGTH = 16  # shorter keys show no characters at all

type ModelName = Literal["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]
MODELS: Mapping[ModelName, str] = {
    "claude-opus-5-5": "Most capable: the best readings and build kits.",
    "claude-sonnet-5-5": "Balanced: faster answers at a lower cost.",
    "claude-haiku-5-5": "Fastest and cheapest: good for trying things out.",
}

type Verifier = Callable[[SecretStr, str], KeyCheck]  # (key, model) -> does it work?


class KeyRejectedError(ValueError):
    """The API refused the key (or the model): nothing was saved."""


class ConnectionView(BaseModel):
    """What the Settings page shows. It holds a hint of the key, never the key."""

    model_config = ConfigDict(frozen=True)

    model: str
    enabled: bool
    live: bool
    key_hint: str | None
    shell_key: bool  # ANTHROPIC_API_KEY in the server's environment wins over .env on restart

    @property
    def models(self) -> Mapping[ModelName, str]:
        return MODELS


def key_hint(key: SecretStr | None) -> str | None:
    """The last four characters behind a fixed-width mask, so the length is not revealed."""
    if key is None or not (secret := key.get_secret_value().strip()):
        return None
    return f"{MASK}{secret[-4:]}" if len(secret) >= HINT_MIN_LENGTH else MASK


def view(settings: Settings, llm: JsonLlm) -> ConnectionView:
    return ConnectionView(
        model=settings.llm_model,
        enabled=settings.llm_enabled,
        live=isinstance(llm, AnthropicLlm),
        key_hint=key_hint(settings.anthropic_api_key),
        shell_key=KEY_VAR in os.environ,
    )


def llm_for(settings: Settings) -> JsonLlm:
    """The LLM these settings describe; the app swaps it in without a restart."""
    return connect(
        settings.anthropic_api_key,
        enabled=settings.llm_enabled,
        model=settings.llm_model,
        timeout=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
    )


def save_key(settings: Settings, key: SecretStr, verify: Verifier) -> Settings:
    """Verify `key` with the current model, then store it. Raises KeyRejectedError."""
    check = verify(key, settings.llm_model)
    if not check.ok:
        raise KeyRejectedError(check.reason)
    write_env(settings.env_path, {KEY_VAR: key.get_secret_value()})
    logger.info("API key replaced from the Settings page")
    return settings.model_copy(update={"anthropic_api_key": key})


def remove_key(settings: Settings) -> Settings:
    write_env(settings.env_path, {KEY_VAR: None})
    logger.info("API key removed from the Settings page")
    return settings.model_copy(update={"anthropic_api_key": None})


def set_behaviour(
    settings: Settings, *, enabled: bool, model: ModelName, verify: Verifier
) -> Settings:
    """Turn the AI on or off and pick the model. Whenever the result is a model the key has
    not been checked with (a new model, or the AI just turned on), it is checked first."""
    key = settings.anthropic_api_key
    newly_used = model != settings.llm_model or not settings.llm_enabled
    if enabled and key is not None and newly_used:
        check = verify(key, model)
        if not check.ok:
            raise KeyRejectedError(check.reason)
    write_env(settings.env_path, {ENABLED_VAR: str(enabled).lower(), MODEL_VAR: model})
    logger.info("AI settings changed: enabled=%s model=%s", enabled, model)
    return settings.model_copy(update={"llm_enabled": enabled, "llm_model": model})


def write_env(path: Path, updates: Mapping[str, str | None]) -> None:
    """Set (or, for None, delete) variables in a .env file, keeping every other line.

    The new content goes to a fresh temp file (created owner-only and exclusively, so no
    leftover file or symlink can receive the key), is flushed to disk, then atomically
    replaces the old file.
    """
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    written: set[str] = set()
    out: list[str] = []
    for line in lines:
        name = _var_name(line)
        if name is None or name not in updates:
            out.append(line)
        elif name not in written:  # a duplicate line for the same name is dropped
            written.add(name)
            if (value := updates[name]) is not None:
                out.append(f"{name}={value}")
    out += [f"{n}={v}" for n, v in updates.items() if n not in written and v is not None]
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")  # 0600, exclusive
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write("\n".join(out) + "\n" if out else "")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def _var_name(line: str) -> str | None:
    """`NAME` for `NAME=value` or `export NAME=value`; None for comments and blank lines."""
    text = line.strip()
    if not text or text.startswith("#") or "=" not in text:
        return None
    return text.split("=", 1)[0].removeprefix("export ").strip()
