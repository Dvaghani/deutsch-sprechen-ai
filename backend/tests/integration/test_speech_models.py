"""Real-model tests: Piper speaks a German sentence, each STT backend must read it back."""

import pytest

from app.adapters.audio.resample import resample_linear
from app.adapters.stt.factory import STT_BACKENDS, SttBackend, create_stt
from app.adapters.tts.piper import PiperTextToSpeech
from app.domain.text_compare import normalize_words, word_error_rate
from app.ports.speech import STT_SAMPLE_RATE, AudioClip
from app.settings import Settings, get_settings

pytestmark = pytest.mark.integration

SENTENCE = "Ich habe einen Hund und wir gehen heute in den Park."
MAX_WER = 0.2  # synthetic speech is clean; anything above this means a broken adapter


@pytest.fixture(scope="module")
def settings() -> Settings:
    return get_settings()


@pytest.fixture(scope="module")
def synthesized_16k(settings: Settings) -> AudioClip:
    if not settings.piper_model_path.is_file():
        pytest.skip("Piper voice missing; run `make models`")
    speech = PiperTextToSpeech(settings.piper_model_path).synthesize(SENTENCE)
    assert speech.audio.sample_rate > 0
    assert speech.audio.duration_s > 1.0
    return resample_linear(speech.audio, STT_SAMPLE_RATE)


@pytest.mark.parametrize("backend", STT_BACKENDS)
def test_stt_backend_reads_back_synthesised_german(
    backend: SttBackend, settings: Settings, synthesized_16k: AudioClip
) -> None:
    model_dir = settings.parakeet_dir if backend == "parakeet" else settings.whisper_dir
    if not model_dir.is_dir():
        pytest.skip(f"{backend} model missing at {model_dir}; run `make models`")
    transcript = create_stt(backend, settings).transcribe(synthesized_16k)
    wer = word_error_rate(normalize_words(SENTENCE), normalize_words(transcript.text))
    assert wer <= MAX_WER, transcript.text
    assert transcript.backend == backend
    assert transcript.inference_s > 0
    assert transcript.words
