"""Build text-to-speech voices and the multilingual speaker from settings.

To add another engine: add its name to ``TtsBackend`` (or ``TtsBackendEn``) in settings and a
branch in ``create_tts``.
"""

import re

from app.adapters.tts.google_cloud import GoogleCloudTextToSpeech
from app.adapters.tts.multivoice import RoutedSpeaker
from app.adapters.tts.piper import PiperTextToSpeech
from app.adapters.tts.piper_accented import AccentedPiperTextToSpeech
from app.domain.speech_markup import SPEECH_LANGUAGES, SpeechLanguage
from app.ports.speech import (
    InvalidVoiceNameError,
    MultilingualSpeaker,
    TextToSpeech,
    UnknownBackendError,
)
from app.settings import VOICE_NAME_PATTERN, Settings


def _voice_config(language: SpeechLanguage, settings: Settings) -> tuple[str, str]:
    if language == "de":
        return settings.tts_backend_de, settings.tts_voice_de
    return settings.tts_backend_en, settings.tts_voice_en


def _check_voice_name(voice: str, language: SpeechLanguage) -> None:
    if not re.fullmatch(VOICE_NAME_PATTERN, voice):
        raise InvalidVoiceNameError(f"Invalid voice name {voice!r} for language {language!r}")


def create_tts(
    language: SpeechLanguage, settings: Settings, *, deterministic: bool = False
) -> TextToSpeech:
    """Load the voice configured for ``language`` (once; keep the result)."""
    backend, voice = _voice_config(language, settings)
    if backend == "google":
        google_voice = (
            settings.google_tts_voice_de if language == "de" else settings.google_tts_voice_en
        )
        return GoogleCloudTextToSpeech(
            google_voice,
            settings.google_tts_speaking_rate,
            settings.google_credentials_file,
            settings.google_timeout_s,
        )
    if backend in ("piper", "piper_accented"):
        _check_voice_name(voice, language)
    if backend == "piper":
        return PiperTextToSpeech(settings.piper_model_path(voice), deterministic=deterministic)
    if backend == "piper_accented":
        phonemizer = settings.tts_accent_phonemizer
        _check_voice_name(phonemizer, language)
        return AccentedPiperTextToSpeech(
            settings.piper_model_path(voice),
            settings.piper_model_path(phonemizer),
            deterministic=deterministic,
        )
    raise UnknownBackendError(f"Unknown TTS backend {backend!r} for language {language!r}")


def create_speaker(settings: Settings) -> MultilingualSpeaker:
    """Load every language's voice once and route segments between them."""
    return RoutedSpeaker(
        {language: create_tts(language, settings) for language in SPEECH_LANGUAGES}
    )
