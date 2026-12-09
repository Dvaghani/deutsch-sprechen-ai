"""Build text-to-speech voices and the multilingual speaker from settings.

To add another engine: add its name to ``TtsBackend`` in settings and a branch in
``create_tts``.
"""

import json

from app.adapters.tts.audio_cache import voice_configuration
from app.adapters.tts.google_cloud import GoogleCloudTextToSpeech
from app.adapters.tts.multivoice import RoutedSpeaker
from app.domain.speech_markup import SPEECH_LANGUAGES, SpeechLanguage
from app.ports.speech import MultilingualSpeaker, TextToSpeech, UnknownBackendError
from app.settings import Settings


def create_tts(language: SpeechLanguage, settings: Settings) -> TextToSpeech:
    """Build the voice for ``language`` (once; keep the result)."""
    if settings.tts_backend == "google":
        voice = settings.google_tts_voice_de if language == "de" else settings.google_tts_voice_en
        return GoogleCloudTextToSpeech(
            voice,
            settings.google_tts_speaking_rate,
            settings.google_credentials_file,
            settings.google_timeout_s,
        )
    raise UnknownBackendError(f"Unknown TTS backend {settings.tts_backend!r}")


def create_speaker(settings: Settings) -> MultilingualSpeaker:
    """Load every language's voice once and route segments between them."""
    return RoutedSpeaker(
        {language: create_tts(language, settings) for language in SPEECH_LANGUAGES}
    )


class CachingSpeakerFactory:
    """``create_speaker`` that keeps every voice it has loaded, so switching back to a voice
    never builds its client again. A Google voice is only a client, so this is cheap."""

    def __init__(self) -> None:
        self._voices: dict[str, TextToSpeech] = {}

    def __call__(self, settings: Settings) -> MultilingualSpeaker:
        configuration = voice_configuration(settings)
        voices: dict[SpeechLanguage, TextToSpeech] = {}
        for language in SPEECH_LANGUAGES:
            key = json.dumps({"lang": language, **configuration[language]}, sort_keys=True)
            if key not in self._voices:
                self._voices[key] = create_tts(language, settings)
            voices[language] = self._voices[key]
        return RoutedSpeaker(voices)
