"""Build a speech-to-text adapter by backend name."""

from pathlib import Path
from typing import Literal, get_args

from app.adapters.stt.faster_whisper import FasterWhisperSpeechToText
from app.adapters.stt.google_cloud import GoogleCloudSpeechToText
from app.ports.speech import SpeechToText
from app.settings import Settings

LocalSttBackend = Literal["whisper"]
SttBackend = Literal["whisper", "google"]
LOCAL_STT_BACKENDS: tuple[LocalSttBackend, ...] = get_args(LocalSttBackend)
STT_BACKENDS: tuple[SttBackend, ...] = get_args(SttBackend)


def model_dir_for(backend: LocalSttBackend, settings: Settings) -> Path:
    """Folder that holds the backend's model files."""
    return {"whisper": settings.whisper_dir}[backend]


def create_stt(backend: SttBackend, settings: Settings) -> SpeechToText:
    if backend == "google":
        return GoogleCloudSpeechToText(
            settings.google_stt_model,
            settings.google_stt_location,
            settings.google_project_id,
            settings.google_credentials_file,
            settings.google_timeout_s,
        )
    threads = settings.stt_threads
    model_dir = model_dir_for(backend, settings)
    return FasterWhisperSpeechToText(backend, model_dir, threads)
