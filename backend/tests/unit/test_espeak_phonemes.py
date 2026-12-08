import stat
from pathlib import Path

import pytest

from app.adapters.stt import espeak_phonemes
from app.adapters.stt.espeak_phonemes import EspeakPhonemizer, PhonemizationError
from app.ports.speech import ModelNotFoundError


def fake_binary(tmp_path: Path, body: str) -> str:
    script = tmp_path / "fake-espeak"
    script.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


def test_missing_binary_is_reported_as_a_missing_model() -> None:
    with pytest.raises(ModelNotFoundError, match="espeak-ng"):
        EspeakPhonemizer(binary="definitely-not-installed-espeak")


def test_text_goes_in_on_stdin_and_language_switch_markers_are_removed(tmp_path: Path) -> None:
    binary = fake_binary(tmp_path, 'echo "$@" >&2; printf "a (en)b c(de)"; cat >/dev/null')
    assert EspeakPhonemizer(binary=binary).phonemize("-Hund") == "a b c"


def test_text_with_a_leading_dash_is_not_an_argument(tmp_path: Path) -> None:
    binary = fake_binary(tmp_path, 'for arg in "$@"; do [ "$arg" = "-Hund" ] && exit 3; done; cat')
    assert EspeakPhonemizer(binary=binary).phonemize("-Hund") == "-Hund"


def test_failing_binary_raises_phonemization_error(tmp_path: Path) -> None:
    binary = fake_binary(tmp_path, "exit 2")
    with pytest.raises(PhonemizationError, match="exited with 2"):
        EspeakPhonemizer(binary=binary).phonemize("Hund")


def test_slow_binary_times_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(espeak_phonemes, "PHONEMIZE_TIMEOUT_S", 0.2)
    binary = fake_binary(tmp_path, "sleep 5")
    with pytest.raises(PhonemizationError, match="timed out"):
        EspeakPhonemizer(binary=binary).phonemize("Hund")
