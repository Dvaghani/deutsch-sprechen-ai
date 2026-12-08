"""Build a speech-to-text adapter by backend name."""

from typing import Literal, get_args

from app.adapters.stt.faster_whisper import FasterWhisperSpeechToText
from app.adapters.stt.parakeet import ParakeetSpeechToText
from app.ports.speech import SpeechToText
from app.settings import Settings

SttBackend = Literal["parakeet", "whisper"]
STT_BACKENDS: tuple[SttBackend, ...] = get_args(SttBackend)


def create_stt(backend: SttBackend, settings: Settings) -> SpeechToText:
    if backend == "parakeet":
        return ParakeetSpeechToText(settings.parakeet_dir, settings.stt_threads)
    return FasterWhisperSpeechToText(settings.whisper_dir, settings.stt_threads)
