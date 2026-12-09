# ruff: noqa: RUF001  (IPA letters look like Latin ones by design)
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from app.adapters.tts import piper_accented
from app.adapters.tts.piper_accented import AccentedPiperTextToSpeech
from app.ports.speech import ModelNotFoundError


class FakeEnglish:
    def phonemize(self, text: str) -> list[list[str]]:
        return [list(sentence) for sentence in text.split("|") if sentence]


class FakeGerman:
    def __init__(self) -> None:
        self.config = SimpleNamespace(phoneme_id_map={"a": [1], "s": [2]}, sample_rate=8000)
        self.seen_ids: list[list[int]] = []

    def phonemes_to_ids(self, phonemes: list[str]) -> list[int]:
        return [self.config.phoneme_id_map[p][0] for p in phonemes]

    def phoneme_ids_to_audio(self, ids: list[int], config: object = None) -> np.ndarray:
        self.seen_ids.append(ids)
        return np.full(len(ids) * 10, 0.25, dtype=np.float64)


@pytest.fixture
def german(monkeypatch: pytest.MonkeyPatch) -> FakeGerman:
    voice = FakeGerman()
    monkeypatch.setattr(
        piper_accented, "_load", lambda path: voice if "german" in path.name else FakeEnglish()
    )
    return voice


def make() -> AccentedPiperTextToSpeech:
    return AccentedPiperTextToSpeech(Path("german.onnx"), Path("english.onnx"))


def test_english_phonemes_are_mapped_and_spoken_at_the_german_rate(german: FakeGerman) -> None:
    speech = make().synthesize("aθ|a")
    assert german.seen_ids == [[1, 2], [1]]  # θ becomes s
    assert speech.audio.sample_rate == 8000
    assert len(speech.audio.samples) == 30
    assert speech.audio.samples.dtype == np.float32


def test_text_with_nothing_sayable_gives_empty_audio(german: FakeGerman) -> None:
    speech = make().synthesize("ʔ|ŋ")
    assert len(speech.audio.samples) == 0
    assert german.seen_ids == []


def test_missing_model_raises_model_not_found(tmp_path: Path) -> None:
    with pytest.raises(ModelNotFoundError, match="make models"):
        AccentedPiperTextToSpeech(tmp_path / "g.onnx", tmp_path / "e.onnx")
