"""Real Google Cloud calls: skipped unless credentials are configured. Billed to the GCP project."""

import google.auth
import google.auth.exceptions
import pytest

from app.adapters.audio.resample import resample_linear
from app.adapters.stt.factory import create_stt
from app.adapters.tts.factory import create_tts
from app.domain.text_compare import normalize_words, word_error_rate
from app.ports.speech import STT_SAMPLE_RATE
from app.settings import Settings, get_settings

pytestmark = pytest.mark.integration

SENTENCE = "Ich habe einen Hund und wir gehen heute in den Park."
MAX_WER = 0.2


@pytest.fixture(scope="module")
def settings() -> Settings:
    settings = get_settings()
    if settings.google_credentials_file is None:
        try:
            google.auth.default()  # key file env var or `gcloud auth application-default login`
        except google.auth.exceptions.DefaultCredentialsError:
            pytest.skip("No Google credentials: run `gcloud auth application-default login`")
    return settings


@pytest.mark.parametrize("language", ["de", "en"])
def test_google_tts_speaks_in_both_languages(settings: Settings, language: str) -> None:
    google = settings.model_copy(update={"tts_backend_de": "google", "tts_backend_en": "google"})
    text = SENTENCE if language == "de" else "The dog is the object of this sentence."
    speech = create_tts(language, google).synthesize(text)  # type: ignore[arg-type]
    assert speech.audio.duration_s > 1.0
    assert speech.inference_s > 0


def test_google_stt_reads_back_google_tts_german(settings: Settings) -> None:
    google = settings.model_copy(update={"tts_backend_de": "google"})
    audio = create_tts("de", google).synthesize(SENTENCE).audio
    transcript = create_stt("google", settings).transcribe(resample_linear(audio, STT_SAMPLE_RATE))
    wer = word_error_rate(normalize_words(SENTENCE), normalize_words(transcript.text))
    assert wer <= MAX_WER, transcript.text
    assert transcript.backend == "google"
