"""Real-model tests: Piper speaks a German sentence, each STT backend must read it back."""

import pytest

from app.adapters.audio.resample import resample_linear
from app.adapters.stt.ctc import CtcCandidateScorer
from app.adapters.stt.ctc_models import create_phoneme_scorer
from app.adapters.stt.factory import (
    LOCAL_STT_BACKENDS,
    LocalSttBackend,
    create_stt,
    model_dir_for,
)
from app.adapters.tts.factory import create_speaker, create_tts
from app.domain.speech_markup import parse_speech_markup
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
    if not settings.piper_model_path(settings.tts_voice_de).is_file():
        pytest.skip("Piper voice missing; run `make models`")
    speech = create_tts("de", settings).synthesize(SENTENCE)
    assert speech.audio.sample_rate > 0
    assert speech.audio.duration_s > 1.0
    return resample_linear(speech.audio, STT_SAMPLE_RATE)


@pytest.mark.parametrize("backend", LOCAL_STT_BACKENDS)
def test_stt_backend_reads_back_synthesised_german(
    backend: LocalSttBackend, settings: Settings, synthesized_16k: AudioClip
) -> None:
    model_dir = model_dir_for(backend, settings)
    if not model_dir.is_dir():
        pytest.skip(f"{backend} model missing at {model_dir}; run `make models`")
    transcript = create_stt(backend, settings).transcribe(synthesized_16k)
    wer = word_error_rate(normalize_words(SENTENCE), normalize_words(transcript.text))
    assert wer <= MAX_WER, transcript.text
    assert transcript.backend == backend
    assert transcript.inference_s > 0
    assert transcript.words


DEN_DEM_PAIR = "Ich habe einen Hund und wir gehen heute in dem Park."
MINIMAL_PAIRS = [
    "Ich habe einen Hut und wir gehen heute in den Park.",
    "Ich habe einem Hund und wir gehen heute in den Park.",
    DEN_DEM_PAIR,
]


@pytest.fixture(scope="module")
def ctc_scorer(settings: Settings) -> CtcCandidateScorer:
    if not settings.phoneme_dir.is_dir():
        pytest.skip(f"phoneme model missing at {settings.phoneme_dir}; run `make models`")
    return create_phoneme_scorer(settings)


@pytest.mark.parametrize("minimal_pair", MINIMAL_PAIRS)
def test_ctc_scorer_prefers_the_sentence_piper_said_over_a_minimal_pair(
    request: pytest.FixtureRequest,
    ctc_scorer: CtcCandidateScorer,
    synthesized_16k: AudioClip,
    minimal_pair: str,
) -> None:
    if minimal_pair == DEN_DEM_PAIR:
        # Known limit: final m versus n is a weak acoustic cue for the phoneme model (it picks
        # "dem" over "den" on some Piper renderings); xfail keeps the pair measured, not hidden.
        request.applymarker(pytest.mark.xfail(strict=False, reason="den/dem: m vs n is weak"))
    scores = ctc_scorer.score(synthesized_16k, [minimal_pair, SENTENCE])
    assert scores.best_index == 1, scores.log_likelihoods
    assert scores.margin > 1.0
    assert 0 < scores.encoder_s <= scores.inference_s


def test_mixed_english_and_german_sentence_is_spoken_in_one_clip(settings: Settings) -> None:
    for voice in (settings.tts_voice_de, settings.tts_voice_en):
        if not settings.piper_model_path(voice).is_file():
            pytest.skip(f"Piper voice {voice} missing; run `make models`")
    markup = "Hund is masculine, so {de:der} becomes {de:den}. Listen: {de:Ich sehe den Hund.}"
    speech = create_speaker(settings).speak(parse_speech_markup(markup))
    assert speech.audio.duration_s > 4.0
    assert speech.inference_s > 0
    assert float(abs(speech.audio.samples).max()) > 0.05


def test_accented_english_is_spoken_by_the_german_voice(settings: Settings) -> None:
    for voice in (settings.tts_voice_de, settings.tts_accent_phonemizer):
        if not settings.piper_model_path(voice).is_file():
            pytest.skip(f"Piper voice {voice} missing; run `make models`")
    accented = settings.model_copy(
        update={"tts_backend_en": "piper_accented", "tts_voice_en": settings.tts_voice_de}
    )
    speech = create_tts("en", accented).synthesize("The weather is nice today.")
    assert speech.audio.duration_s > 1.0
    assert float(abs(speech.audio.samples).max()) > 0.05
