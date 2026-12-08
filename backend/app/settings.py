"""Typed application settings, read from the environment (prefix ``TUTOR_``) and ``.env``."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

VITE_DEV_ORIGIN = "http://localhost:5173"


class Settings(BaseSettings):
    """All runtime configuration. Add a field only when code uses it."""

    model_config = SettingsConfigDict(env_prefix="TUTOR_", env_file=".env", extra="ignore")

    log_level: LogLevel = "INFO"
    cors_origins: list[str] = Field(default_factory=lambda: [VITE_DEV_ORIGIN])


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, loaded once."""
    return Settings()
