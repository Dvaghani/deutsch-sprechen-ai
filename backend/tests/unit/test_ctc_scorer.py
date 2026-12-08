import json
import logging
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import numpy.typing as npt
import pytest

from app.adapters.stt.ctc import CtcCandidateScorer, CtcModelConfig
from app.adapters.stt.ctc_models import load_vocab
from app.domain.ctc_targets import CtcTargets
from app.ports.speech import (
    AudioClip,
    CandidateTokenizationError,
    ModelNotFoundError,
    UnsupportedAudioError,
)

VOCAB = {"<pad>": 0, "a": 1, "b": 2}
STRONG = 8.0


class FakeSession:
    """Emits one frame per entry of ``frames`` with that token strongly preferred."""

    def __init__(self, frames: Sequence[int]) -> None:
        self._frames = frames
        self.fed: list[npt.NDArray[np.float32]] = []

    def get_inputs(self) -> list[Any]:
        return [SimpleNamespace(name="input_values")]

    def run(self, output_names: None, input_feed: dict[str, Any]) -> list[Any]:
        self.fed.append(input_feed["input_values"])
        logits = np.zeros((1, len(self._frames), len(VOCAB)), dtype=np.float32)
        logits[0, np.arange(len(self._frames)), list(self._frames)] = STRONG
        return [logits]


def to_targets(text: str) -> CtcTargets:
    ids = tuple(VOCAB[char] for char in text if char in VOCAB)
    return CtcTargets(ids, tuple(char for char in text if char not in VOCAB and char != " "))


def scorer(
    frames: Sequence[int], normalize: bool = False
) -> tuple[CtcCandidateScorer, FakeSession]:
    session = FakeSession(frames)
    config = CtcModelConfig("toy", Path("unused"), VOCAB, 0, normalize, to_targets)
    return CtcCandidateScorer(config, session), session


def clip(samples: int = 160, rate: int = 16_000) -> AudioClip:
    return AudioClip(np.linspace(-0.5, 0.5, samples, dtype=np.float32), rate)


def test_candidate_matching_the_audio_scores_higher() -> None:
    toy, _ = scorer([1, 0, 2, 0])
    scores = toy.score(clip(), ["ab", "ba"])
    assert scores.best_index == 0
    assert scores.margin > 5
    assert scores.encoder_s <= scores.inference_s


def test_free_decode_returns_the_heard_pieces() -> None:
    toy, _ = scorer([1, 1, 0, 2, 2, 0, 1])
    assert toy.decode(clip()) == ["a", "b", "a"]


def test_waveform_is_normalised_only_when_configured() -> None:
    toy, session = scorer([1], normalize=True)
    toy.log_probs(clip())
    fed = session.fed[0]
    assert fed.shape == (1, 160)
    assert fed.mean() == pytest.approx(0.0, abs=1e-5)
    assert fed.std() == pytest.approx(1.0, abs=1e-3)
    raw, raw_session = scorer([1], normalize=False)
    raw.log_probs(clip())
    assert raw_session.fed[0].max() == pytest.approx(0.5)


def test_other_sample_rates_are_rejected() -> None:
    toy, _ = scorer([1])
    with pytest.raises(UnsupportedAudioError):
        toy.score(clip(rate=44_100), ["a"])


def test_candidate_with_no_tokens_is_an_error() -> None:
    toy, _ = scorer([1])
    with pytest.raises(CandidateTokenizationError, match="candidate 1"):
        toy.score(clip(), ["a", "xyz"])


def test_no_candidates_is_an_error() -> None:
    toy, _ = scorer([1])
    with pytest.raises(ValueError, match="at least one"):
        toy.score(clip(), [])


def test_dropped_symbols_are_logged_by_count_not_content(caplog: pytest.LogCaptureFixture) -> None:
    toy, _ = scorer([1, 0, 2])
    with caplog.at_level(logging.WARNING):
        toy.score(clip(), ["a?b"])
    assert "dropped 1 unrepresentable" in caplog.text
    assert "?" not in caplog.text


def test_missing_model_file_is_reported() -> None:
    config = CtcModelConfig("toy", Path("/nonexistent/model.onnx"), VOCAB, 0, False, to_targets)
    with pytest.raises(ModelNotFoundError):
        CtcCandidateScorer.load(config, threads=1)


def test_vocab_loader_validates_its_file(tmp_path: Path) -> None:
    vocab_path = tmp_path / "vocab.json"
    vocab_path.write_text(json.dumps({"a": 1, "<pad>": 0}), encoding="utf-8")
    assert load_vocab(vocab_path) == {"a": 1, "<pad>": 0}
    vocab_path.write_text(json.dumps({"a": "one"}), encoding="utf-8")
    with pytest.raises(ValueError, match="int"):
        load_vocab(vocab_path)
    with pytest.raises(ModelNotFoundError):
        load_vocab(tmp_path / "missing.json")
