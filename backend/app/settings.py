"""Typed application settings, read from the environment (prefix ``TUTOR_``) and ``.env``."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.domain.audio_settings import (
    DEFAULT_FEMALE_PERSONA,
    DEFAULT_MALE_PERSONA,
    FEMALE_DIALOGUE_PERSONAS,
    MALE_DIALOGUE_PERSONAS,
)

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
LlmBackend = Literal["claude_code", "agy", "gemini_vertex", "groq"]
GroqReasoningEffort = Literal["low", "medium", "high"]
SttBackend = Literal["whisper", "google"]
TtsBackend = Literal["google"]
DrillChecker = Literal["phoneme", "off"]

VITE_DEV_ORIGIN = "http://localhost:5173"

# backend/app/settings.py -> repository root, independent of the working directory.
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STT_THREADS = 4
DEFAULT_LLM_TIMEOUT_S = 90.0
DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
DEFAULT_GEMINI_LOCATION = "global"
DEFAULT_GEMINI_TIMEOUT_S = 30.0
DEFAULT_GEMINI_THINKING_BUDGET = 0
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
DEFAULT_GROQ_TIMEOUT_S = 20.0
DEFAULT_DRILL_UNSURE_MARGIN_NATS = 2.0
DEFAULT_DATABASE_URL = f"sqlite:///{REPO_ROOT / 'data' / 'tutor.db'}"

WHISPER_DIRNAME = "faster-whisper-small"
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


DEFAULT_DAILY_LIVE_TURNS_PER_LEARNER = 40
DEFAULT_DAILY_TUTOR_ASKS_PER_LEARNER = 20
DEFAULT_DAILY_STT_PER_LEARNER = 200
DEFAULT_DAILY_TTS_CHARS_GLOBAL = 100_000
DEFAULT_DAILY_LIVE_SESSIONS_PER_LEARNER = 10

DEFAULT_LEARNER_ID = "me"
LEARNER_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"


class Settings(BaseSettings):
    """All runtime configuration. Add a field only when code uses it."""

    model_config = SettingsConfigDict(
        env_prefix="TUTOR_", env_file=".env", extra="ignore", populate_by_name=True
    )

    log_level: LogLevel = "INFO"
    learner_id: str = Field(default=DEFAULT_LEARNER_ID, pattern=LEARNER_ID_PATTERN)
    # Public beta: anonymous visitors, one learner id per browser (header X-Learner-Id), server-side
    # voice settings locked, and the daily limits below enforced. Off for local use.
    public_mode: bool = False
    # Daily limits (UTC day, in memory, reset on restart); only enforced when public_mode is on.
    daily_live_turns_per_learner: int = Field(default=DEFAULT_DAILY_LIVE_TURNS_PER_LEARNER, ge=1)
    daily_tutor_asks_per_learner: int = Field(default=DEFAULT_DAILY_TUTOR_ASKS_PER_LEARNER, ge=1)
    daily_stt_per_learner: int = Field(default=DEFAULT_DAILY_STT_PER_LEARNER, ge=1)
    daily_tts_chars_global: int = Field(default=DEFAULT_DAILY_TTS_CHARS_GLOBAL, ge=1)
    daily_live_sessions_per_learner: int = Field(
        default=DEFAULT_DAILY_LIVE_SESSIONS_PER_LEARNER, ge=1
    )
    cors_origins: list[str] = Field(default_factory=lambda: [VITE_DEV_ORIGIN])
    models_dir: Path = REPO_ROOT / "models"
    stt_backend: SttBackend = "whisper"
    stt_threads: int = Field(default=DEFAULT_STT_THREADS, ge=1)
    llm_backend: LlmBackend = "claude_code"
    llm_command: str = Field(default="claude", min_length=1)
    llm_model: str = Field(default="sonnet", min_length=1)
    llm_timeout_s: float = Field(default=DEFAULT_LLM_TIMEOUT_S, gt=0)
    agy_command: str = Field(default="agy", min_length=1)
    agy_model: str = Field(default="gemini-4-neon-low", min_length=1)
    agy_timeout_s: float = Field(default=DEFAULT_LLM_TIMEOUT_S, gt=0)
    # Live conversational tutor LLM. The claude CLI (llm_model) for now: Gemini on Vertex needs a
    # paid billing account, which the GCP free trial is not. gemini_vertex streams when enabled.
    live_llm_backend: LlmBackend = "claude_code"
    # Models a learner may pick for the live tutor (JSON list in the env). Unset: a per-backend
    # default list. The backend's configured model is always offered and is the default.
    live_llm_models: list[str] | None = None
    gemini_model: str = Field(default=DEFAULT_GEMINI_MODEL, min_length=1)
    gemini_location: str = Field(default=DEFAULT_GEMINI_LOCATION, pattern=r"^[a-z0-9-]+$")
    gemini_timeout_s: float = Field(default=DEFAULT_GEMINI_TIMEOUT_S, gt=0)
    gemini_thinking_budget: int = Field(default=DEFAULT_GEMINI_THINKING_BUDGET, ge=0)
    # Groq (OpenAI-compatible API). The key is read from GROQ_API_KEY, the name Groq's own tools use
    # (TUTOR_GROQ_API_KEY also works); it is a SecretStr so it never shows in a repr or a log.
    groq_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("GROQ_API_KEY", "TUTOR_GROQ_API_KEY")
    )
    groq_model: str = Field(default=DEFAULT_GROQ_MODEL, min_length=1)
    groq_reasoning_effort: GroqReasoningEffort = "low"
    groq_timeout_s: float = Field(default=DEFAULT_GROQ_TIMEOUT_S, gt=0)
    # Spoken drill answers: the phoneme model scores the expected and known-wrong sentences against
    # the audio (see ADR 0006). "off" skips loading it (about 2 GB of RAM); drills then grade the
    # transcript. A margin below drill_unsure_margin_nats gives a soft "did you mean ...?".
    drill_checker: DrillChecker = "phoneme"
    drill_unsure_margin_nats: float = Field(default=DEFAULT_DRILL_UNSURE_MARGIN_NATS, gt=0)
    prompts_dir: Path = REPO_ROOT / "backend" / "prompts"
    content_dir: Path = REPO_ROOT / "content"
    tts_backend: TtsBackend = "google"
    # Google Cloud speech (text-to-speech, and optional speech-to-text). Credentials come from
    # GOOGLE_APPLICATION_CREDENTIALS or google_credentials_file; never put key contents in settings.
    google_credentials_file: Path | None = None
    # True where Application Default Credentials come from the environment (for example a GCE
    # VM's service account): there is no key file to find, so availability cannot check for one.
    google_adc_available: bool = False
    google_project_id: str | None = Field(default=None, min_length=1)
    google_timeout_s: float = Field(default=DEFAULT_GOOGLE_TIMEOUT_S, gt=0)
    google_tts_voice_de: str = Field(
        default=DEFAULT_GOOGLE_VOICE_DE, pattern=GOOGLE_VOICE_NAME_PATTERN
    )
    google_tts_voice_en: str = Field(
        default=DEFAULT_GOOGLE_VOICE_EN, pattern=GOOGLE_VOICE_NAME_PATTERN
    )
    # Dialogue speakers' Chirp 3 HD personas (a gender each; never the narrator's, see the
    # allow-lists in ``domain.audio_settings``).
    google_tts_persona_female: str = DEFAULT_FEMALE_PERSONA
    google_tts_persona_male: str = DEFAULT_MALE_PERSONA
    google_tts_speaking_rate: float = Field(
        default=1.0, ge=GOOGLE_TTS_MIN_RATE, le=GOOGLE_TTS_MAX_RATE
    )
    google_stt_model: str = Field(default=DEFAULT_GOOGLE_STT_MODEL, min_length=1)
    google_stt_location: str = Field(default=DEFAULT_GOOGLE_STT_LOCATION, pattern=r"^[a-z0-9-]+$")
    database_url: str = Field(default=DEFAULT_DATABASE_URL, min_length=1)
    audio_cache_dir: Path = REPO_ROOT / "data" / "audio-cache"
    tts_usage_log_path: Path = REPO_ROOT / "data" / "tts-usage.jsonl"
    # Choices made in the app's "Audio & voice settings"; they override the env defaults above.
    audio_settings_path: Path = REPO_ROOT / "data" / "audio-settings.json"
    # The built front end (``npm run build``); served at "/" when the folder exists.
    frontend_dist_dir: Path = REPO_ROOT / "frontend" / "dist"

    @field_validator("groq_api_key", mode="before")
    @classmethod
    def _blank_groq_key_is_unset(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("live_llm_models")
    @classmethod
    def _live_models_valid(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        if not value or any(not model.strip() for model in value):
            raise ValueError("must be a non-empty list of non-blank model ids")
        if len(set(value)) != len(value):
            raise ValueError("must not contain duplicates")
        return value

    @field_validator("google_tts_persona_female")
    @classmethod
    def _female_persona_allowed(cls, value: str) -> str:
        if value not in FEMALE_DIALOGUE_PERSONAS:
            raise ValueError(f"must be one of {', '.join(FEMALE_DIALOGUE_PERSONAS)}")
        return value

    @field_validator("google_tts_persona_male")
    @classmethod
    def _male_persona_allowed(cls, value: str) -> str:
        if value not in MALE_DIALOGUE_PERSONAS:
            raise ValueError(f"must be one of {', '.join(MALE_DIALOGUE_PERSONAS)}")
        return value

    @property
    def whisper_dir(self) -> Path:
        return self.models_dir / WHISPER_DIRNAME

    @property
    def phoneme_dir(self) -> Path:
        return self.models_dir / PHONEME_DIRNAME


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, loaded once."""
    return Settings()
