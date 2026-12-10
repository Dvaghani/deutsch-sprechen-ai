"""Google availability when credentials come from the environment (a GCE VM's service account)."""

from pathlib import Path

import pytest

from app.adapters.audio.availability import google_credentials_reason, tts_reason
from app.settings import Settings


@pytest.fixture(autouse=True)
def _no_ambient_credentials(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))


def test_google_adc_available_defaults_to_false() -> None:
    assert Settings(_env_file=None).google_adc_available is False


def test_without_any_credentials_google_is_not_configured() -> None:
    reason = google_credentials_reason(Settings(_env_file=None))
    assert reason is not None and "not configured" in reason


def test_environment_adc_flag_counts_as_credentials() -> None:
    settings = Settings(_env_file=None, google_adc_available=True)
    assert google_credentials_reason(settings) is None
    assert tts_reason("google", settings) is None


def test_adc_flag_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUTOR_GOOGLE_ADC_AVAILABLE", "true")
    assert google_credentials_reason(Settings(_env_file=None)) is None


def test_a_missing_key_file_is_still_reported_even_with_the_flag(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None, google_adc_available=True, google_credentials_file=tmp_path / "nope.json"
    )
    reason = google_credentials_reason(settings)
    assert reason is not None and "not found" in reason
