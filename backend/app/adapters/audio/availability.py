"""Which audio backends can run right now, and why not when they cannot.

Checks only the filesystem and configuration: nothing is loaded and no cloud call is made.
"""

import json
import os
from pathlib import Path

from app.settings import Settings

ADC_RELATIVE_PATH = Path(".config") / "gcloud" / "application_default_credentials.json"
CREDENTIALS_ENV = "GOOGLE_APPLICATION_CREDENTIALS"


def _credentials_path(settings: Settings) -> Path | None:
    if settings.google_credentials_file is not None:
        return settings.google_credentials_file
    from_env = os.environ.get(CREDENTIALS_ENV)
    if from_env:
        return Path(from_env)
    return None


def _key_file_project(path: Path) -> str | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    project = data.get("project_id") if isinstance(data, dict) else None
    return project if isinstance(project, str) and project else None


def google_credentials_reason(settings: Settings) -> str | None:
    """Why Google cannot be used (no usable credentials), or ``None`` when it can."""
    path = _credentials_path(settings)
    if path is not None:
        if path.is_file():
            return None
        return "Google credentials file not found; check TUTOR_GOOGLE_CREDENTIALS_FILE"
    if settings.google_adc_available or (Path.home() / ADC_RELATIVE_PATH).is_file():
        return None
    return "Google is not configured: set GOOGLE_APPLICATION_CREDENTIALS to a service-account key"


def google_stt_reason(settings: Settings) -> str | None:
    """Like ``google_credentials_reason`` and speech-to-text also needs a project id."""
    reason = google_credentials_reason(settings)
    if reason is not None:
        return reason
    if settings.google_project_id:
        return None
    path = _credentials_path(settings)
    if path is not None and _key_file_project(path) is not None:
        return None
    return "Google project id is not set (TUTOR_GOOGLE_PROJECT_ID)"


def _dir_has_files(path: Path) -> bool:
    return path.is_dir() and any(path.iterdir())


def stt_reason(backend: str, settings: Settings) -> str | None:
    """Why this speech-to-text backend cannot be used, or ``None`` when it can."""
    if backend == "google":
        return google_stt_reason(settings)
    model_dir = {"whisper": settings.whisper_dir}.get(backend)
    if model_dir is None:
        return f"Unknown speech-to-text backend {backend!r}"
    if _dir_has_files(model_dir):
        return None
    return f"Model files are missing in {model_dir.name} (run make models)"


def tts_reason(backend: str, settings: Settings) -> str | None:
    """Why this text-to-speech backend cannot be used, or ``None`` when it can."""
    if backend == "google":
        return google_credentials_reason(settings)
    return f"Unknown text-to-speech backend {backend!r}"
