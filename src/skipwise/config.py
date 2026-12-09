"""Settings read from environment variables (prefix SKIPWISE_) and an optional .env file.

Default paths are anchored to the project folder, not the current directory, so the app
starts the same way from any folder.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]  # src/skipwise/config.py -> project

type LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SKIPWISE_", env_file=PROJECT_ROOT / ".env", extra="ignore"
    )

    env_path: Path = PROJECT_ROOT / ".env"  # where the Settings page writes (D22)
    database_url: str = f"sqlite:///{PROJECT_ROOT / 'skipwise.db'}"
    skills_path: Path = PROJECT_ROOT / "skills.json"
    log_level: LogLevel = "INFO"
    # Host names the app answers to. Loopback only, so a page on another site that
    # resolves its name to 127.0.0.1 (DNS rebinding) is refused. Add a name to serve on a LAN.
    allowed_hosts: list[str] = ["127.0.0.1", "localhost", "[::1]"]

    # The agent feature (D17). With no key the app runs fully on its deterministic fallbacks.
    anthropic_api_key: SecretStr | None = Field(None, validation_alias="ANTHROPIC_API_KEY")
    llm_enabled: bool = True
    llm_model: str = "claude-opus-5-5"
    llm_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    llm_max_retries: int = Field(default=1, ge=0, le=3)


@lru_cache
def get_settings() -> Settings:
    """One Settings per process; tests build their own instead of calling this."""
    return Settings()
