import pytest
from pydantic import ValidationError

from app.settings import Settings, get_settings


def test_defaults_use_vite_dev_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TUTOR_CORS_ORIGINS", raising=False)
    monkeypatch.delenv("TUTOR_LOG_LEVEL", raising=False)
    settings = Settings(_env_file=None)
    assert settings.cors_origins == ["http://localhost:5173"]
    assert settings.log_level == "INFO"


def test_invalid_log_level_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUTOR_LOG_LEVEL", "LOUD")
    with pytest.raises(ValidationError):
        Settings()


def test_cors_origins_parsed_from_json_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUTOR_CORS_ORIGINS", '["http://a.example","http://b.example"]')
    assert Settings().cors_origins == ["http://a.example", "http://b.example"]


def test_get_settings_is_cached() -> None:
    assert get_settings() is get_settings()
