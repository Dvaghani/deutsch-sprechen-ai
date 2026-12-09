"""Real-model tests on the learner's own corrected recordings (``eval/stt_errors/NN-correct.wav``):
the local speech-to-text must read one back, and the phoneme CTC scorer must prefer the
sentence that was said over the sentence with the deliberate mistake."""

import pytest

from app.adapters.audio.clips import Clip, discover
from app.adapters.audio.resample import resample_linear
from app.adapters.audio.wav import read_wav
from app.adapters.stt.ctc import CtcCandidateScorer
from app.adapters.stt.ctc_models import create_phoneme_scorer
from app.adapters.stt.factory import (
    LOCAL_STT_BACKENDS,
    LocalSttBackend,
    create_stt,
    model_dir_for,
)
from app.domain.candidate_eval import corrected_sentence
from app.domain.text_compare import normalize_words, word_error_rate
from app.ports.speech import STT_SAMPLE_RATE, AudioClip
from app.settings import REPO_ROOT, Settings, get_settings

pytestmark = pytest.mark.integration

CLIPS_DIR = REPO_ROOT / "eval" / "stt_errors"
MAX_WER = 0.35  # one speaker, real microphone; anything above this means a broken adapter


@pytest.fixture(scope="module")
def settings() -> Settings:
    return get_settings()


@pytest.fixture(scope="module")
def correct_clip() -> Clip:
    clips, _ = discover(CLIPS_DIR)
    recorded = [clip for clip in clips if clip.correct_wav is not None]
    if not recorded:
        pytest.skip("no NN-correct.wav clips recorded in eval/stt_errors")
    return recorded[0]


@pytest.fixture(scope="module")
def correct_audio_16k(correct_clip: Clip) -> AudioClip:
    assert correct_clip.correct_wav is not None
    return resample_linear(read_wav(correct_clip.correct_wav), STT_SAMPLE_RATE)


@pytest.mark.parametrize("backend", LOCAL_STT_BACKENDS)
def test_stt_backend_reads_back_the_corrected_clip(
    backend: LocalSttBackend, settings: Settings, correct_clip: Clip, correct_audio_16k: AudioClip
) -> None:
    model_dir = model_dir_for(backend, settings)
    if not model_dir.is_dir():
        pytest.skip(f"{backend} model missing at {model_dir}; run `make models`")
    transcript = create_stt(backend, settings).transcribe(correct_audio_16k)
    expected = corrected_sentence(correct_clip.spec)
    wer = word_error_rate(normalize_words(expected), normalize_words(transcript.text))
    assert wer <= MAX_WER, transcript.text
    assert transcript.backend == backend
    assert transcript.inference_s > 0
    assert transcript.words


@pytest.fixture(scope="module")
def ctc_scorer(settings: Settings) -> CtcCandidateScorer:
    if not settings.phoneme_dir.is_dir():
        pytest.skip(f"phoneme model missing at {settings.phoneme_dir}; run `make models`")
    return create_phoneme_scorer(settings)


def test_ctc_scorer_prefers_the_corrected_sentence_the_learner_said(
    ctc_scorer: CtcCandidateScorer, correct_clip: Clip, correct_audio_16k: AudioClip
) -> None:
    candidates = [correct_clip.spec.text, corrected_sentence(correct_clip.spec)]
    scores = ctc_scorer.score(correct_audio_16k, candidates)
    assert scores.best_index == 1, scores.log_likelihoods
    assert scores.margin > 0
    assert 0 < scores.encoder_s <= scores.inference_s
