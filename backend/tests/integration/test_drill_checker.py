"""Real-model test of the drill checker on the learner's own recordings (``eval/stt_errors``):
the phoneme scores, decided by ``decide_drill_answer``, must never call a mistake clip correct
or a corrected clip incorrect. Needs ``make models`` and ``espeak-ng``; skipped without clips."""

import pytest

from app.adapters.audio.clips import Clip, discover
from app.adapters.audio.resample import resample_linear
from app.adapters.audio.wav import read_wav
from app.adapters.stt.ctc import CtcCandidateScorer
from app.adapters.stt.ctc_models import create_phoneme_scorer
from app.domain.candidate_eval import corrected_sentence
from app.domain.drill_check import DrillCandidates, DrillVerdict, decide_drill_answer
from app.ports.speech import STT_SAMPLE_RATE, AudioClip
from app.settings import REPO_ROOT, Settings, get_settings

pytestmark = pytest.mark.integration

CLIPS_DIR = REPO_ROOT / "eval" / "stt_errors"
CLIPS_TO_TRY = 2


@pytest.fixture(scope="module")
def settings() -> Settings:
    return get_settings()


@pytest.fixture(scope="module")
def scorer(settings: Settings) -> CtcCandidateScorer:
    if not settings.phoneme_dir.is_dir():
        pytest.skip(f"phoneme model missing at {settings.phoneme_dir}; run `make models`")
    return create_phoneme_scorer(settings)


@pytest.fixture(scope="module")
def recorded_clips() -> list[Clip]:
    clips, _ = discover(CLIPS_DIR)
    recorded = [clip for clip in clips if clip.correct_wav is not None]
    if not recorded:
        pytest.skip("no NN-correct.wav clips recorded in eval/stt_errors")
    return recorded[:CLIPS_TO_TRY]


def _verdict(scorer: CtcCandidateScorer, clip: Clip, *, said_correct: bool) -> DrillVerdict | None:
    path = clip.correct_wav if said_correct and clip.correct_wav is not None else clip.wav
    audio: AudioClip = resample_linear(read_wav(path), STT_SAMPLE_RATE)
    candidates = DrillCandidates(expected=(corrected_sentence(clip.spec),), wrong=(clip.spec.text,))
    scores = scorer.score(audio, candidates.all)
    return decide_drill_answer(candidates, scores.log_likelihoods, 2.0)


def test_a_corrected_clip_is_never_called_incorrect(
    scorer: CtcCandidateScorer, recorded_clips: list[Clip]
) -> None:
    for clip in recorded_clips:
        verdict = _verdict(scorer, clip, said_correct=True)
        assert verdict is not None
        assert verdict.kind != "incorrect", (clip.name, verdict)


def test_a_mistake_clip_is_never_called_correct(
    scorer: CtcCandidateScorer, recorded_clips: list[Clip]
) -> None:
    for clip in recorded_clips:
        verdict = _verdict(scorer, clip, said_correct=False)
        assert verdict is not None
        assert verdict.kind != "correct", (clip.name, verdict)
