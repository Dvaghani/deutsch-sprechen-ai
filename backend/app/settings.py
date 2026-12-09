"""Typed application settings, read from the environment (prefix ``TUTOR_``) and ``.env``."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
LlmBackend = Literal["claude_code"]

VITE_DEV_ORIGIN = "http://localhost:5173"

# backend/app/settings.py -> repository root, independent of the working directory.
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STT_THREADS = 4
DEFAULT_LLM_TIMEOUT_S = 90.0
DEFAULT_DATABASE_URL = f"sqlite:///{REPO_ROOT / 'data' / 'tutor.db'}"

PARAKEET_DIRNAME = "parakeet-tdt-0.6b-v3-onnx"
WHISPER_DIRNAME = "faster-whisper-small"
PIPER_VOICE_NAME = "de_DE-thorsten-medium"
PHONEME_DIRNAME = "wav2vec2-espeak-ctc"


class Settings(BaseSettings):
    """All runtime configuration. Add a field only when code uses it."""

    model_config = SettingsConfigDict(env_prefix="TUTOR_", env_file=".env", extra="ignore")

    log_level: LogLevel = "INFO"
    cors_origins: list[str] = Field(default_factory=lambda: [VITE_DEV_ORIGIN])
    models_dir: Path = REPO_ROOT / "models"
    stt_threads: int = Field(default=DEFAULT_STT_THREADS, ge=1)
    llm_backend: LlmBackend = "claude_code"
    llm_command: str = Field(default="claude", min_length=1)
    llm_model: str = Field(default="sonnet", min_length=1)
    llm_timeout_s: float = Field(default=DEFAULT_LLM_TIMEOUT_S, gt=0)
    prompts_dir: Path = REPO_ROOT / "backend" / "prompts"
    content_dir: Path = REPO_ROOT / "content"
    database_url: str = Field(default=DEFAULT_DATABASE_URL, min_length=1)

    @property
    def parakeet_dir(self) -> Path:
        return self.models_dir / PARAKEET_DIRNAME

    @property
    def whisper_dir(self) -> Path:
        return self.models_dir / WHISPER_DIRNAME

    @property
    def phoneme_dir(self) -> Path:
        return self.models_dir / PHONEME_DIRNAME

    @property
    def piper_model_path(self) -> Path:
        return self.models_dir / "piper" / f"{PIPER_VOICE_NAME}.onnx"


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, loaded once."""
    return Settings()
