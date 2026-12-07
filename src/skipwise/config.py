"""Settings read from environment variables (prefix SKIPWISE_) and an optional .env file."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SKIPWISE_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///skipwise.db"
    skills_path: Path = Path("skills.json")


@lru_cache
def get_settings() -> Settings:
    """One Settings per process; tests build their own instead of calling this."""
    return Settings()
