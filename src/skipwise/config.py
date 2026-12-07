"""Settings read from environment variables (prefix SKIPWISE_) and an optional .env file.

Default paths are anchored to the project folder, not the current directory, so the app
starts the same way from any folder.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]  # src/skipwise/config.py -> project

type LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SKIPWISE_", env_file=PROJECT_ROOT / ".env", extra="ignore"
    )

    database_url: str = f"sqlite:///{PROJECT_ROOT / 'skipwise.db'}"
    skills_path: Path = PROJECT_ROOT / "skills.json"
    log_level: LogLevel = "INFO"


@lru_cache
def get_settings() -> Settings:
    """One Settings per process; tests build their own instead of calling this."""
    return Settings()
