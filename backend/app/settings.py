"""Typed application settings, read from the environment (prefix ``TUTOR_``) and ``.env``."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
LlmBackend = Literal["claude_code", "agy"]
TtsBackend = Literal["piper", "google"]
TtsBackendEn = Literal["piper", "piper_accented", "google"]

VITE_DEV_ORIGIN = "http://localhost:5173"

# backend/app/settings.py -> repository root, independent of the working directory.
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STT_THREADS = 4
DEFAULT_LLM_TIMEOUT_S = 90.0
DEFAULT_DATABASE_URL = f"sqlite:///{REPO_ROOT / 'data' / 'tutor.db'}"

PARAKEET_DIRNAME = "parakeet-tdt-0.6b-v3-onnx"
WHISPER_DIRNAME = "faster-whisper-small"
DEFAULT_VOICE_DE = "de_DE-thorsten-medium"
DEFAULT_VOICE_EN = "en_US-mike-medium"
PIPER_DIRNAME = "piper"
# A voice is a plain model name; no dots or slashes, so it cannot leave the piper folder.
VOICE_NAME_PATTERN = r"^[A-Za-z0-9_-]+$"
PHONEME_DIRNAME = "wav2vec2-espeak-ctc"
# Google Cloud: Chirp 3 HD voices share one persona across locales ("<locale>-Chirp3-HD-<Voice>").
DEFAULT_GOOGLE_VOICE_DE = "de-DE-Chirp3-HD-Charon"
DEFAULT_GOOGLE_VOICE_EN = "en-US-Chirp3-HD-Charon"
GOOGLE_VOICE_NAME_PATTERN = r"^[a-z]{2,3}-[A-Z]{2}-[A-Za-z0-9-]+$"
DEFAULT_GOOGLE_STT_MODEL = "chirp_3"
DEFAULT_GOOGLE_STT_LOCATION = "eu"  # chirp_3 serves de-DE from the "eu" multi-region only
DEFAULT_GOOGLE_TIMEOUT_S = 30.0
GOOGLE_TTS_MIN_RATE = 0.25
GOOGLE_TTS_MAX_RATE = 2.0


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
    agy_command: str = Field(default="agy", min_length=1)
    agy_model: str = Field(default="gemini-4-neon-low", min_length=1)
    agy_timeout_s: float = Field(default=DEFAULT_LLM_TIMEOUT_S, gt=0)
    prompts_dir: Path = REPO_ROOT / "backend" / "prompts"
    content_dir: Path = REPO_ROOT / "content"
    tts_backend_de: TtsBackend = "piper"
    tts_backend_en: TtsBackendEn = "piper"
    tts_voice_de: str = Field(default=DEFAULT_VOICE_DE, pattern=VOICE_NAME_PATTERN)
    tts_voice_en: str = Field(default=DEFAULT_VOICE_EN, pattern=VOICE_NAME_PATTERN)
    # Only used by the "piper_accented" English backend, for its English phonemization.
    tts_accent_phonemizer: str = Field(default=DEFAULT_VOICE_EN, pattern=VOICE_NAME_PATTERN)
    # Google Cloud speech (optional backends). Credentials come from GOOGLE_APPLICATION_CREDENTIALS
    # or google_credentials_file; never put key contents in settings.
    google_credentials_file: Path | None = None
    google_project_id: str | None = Field(default=None, min_length=1)
    google_timeout_s: float = Field(default=DEFAULT_GOOGLE_TIMEOUT_S, gt=0)
    google_tts_voice_de: str = Field(
        default=DEFAULT_GOOGLE_VOICE_DE, pattern=GOOGLE_VOICE_NAME_PATTERN
    )
    google_tts_voice_en: str = Field(
        default=DEFAULT_GOOGLE_VOICE_EN, pattern=GOOGLE_VOICE_NAME_PATTERN
    )
    google_tts_speaking_rate: float = Field(
        default=1.0, ge=GOOGLE_TTS_MIN_RATE, le=GOOGLE_TTS_MAX_RATE
    )
    google_stt_model: str = Field(default=DEFAULT_GOOGLE_STT_MODEL, min_length=1)
    google_stt_location: str = Field(default=DEFAULT_GOOGLE_STT_LOCATION, pattern=r"^[a-z0-9-]+$")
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
    def piper_dir(self) -> Path:
        return self.models_dir / PIPER_DIRNAME

    def piper_model_path(self, voice: str) -> Path:
        """Model file of the Piper voice with this name."""
        return self.piper_dir / f"{voice}.onnx"


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, loaded once."""
    return Settings()
