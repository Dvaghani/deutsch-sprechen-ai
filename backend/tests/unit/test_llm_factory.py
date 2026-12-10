from pathlib import Path

import pytest
from pydantic import ValidationError

from app.adapters.llm.agy_cli import AgyCliLLMClient
from app.adapters.llm.claude_cli import ClaudeCliLLMClient
from app.adapters.llm.factory import create_live_llm, create_llm
from app.settings import Settings


def test_default_settings_build_the_claude_code_backend() -> None:
    settings = Settings(_env_file=None)
    assert (settings.llm_backend, settings.llm_command, settings.llm_model) == (
        "claude_code",
        "claude",
        "sonnet",
    )
    assert settings.llm_timeout_s == 90
    assert settings.prompts_dir.name == "prompts"
    assert isinstance(create_llm(settings), ClaudeCliLLMClient)


def test_llm_settings_come_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("TUTOR_LLM_MODEL", "haiku")
    monkeypatch.setenv("TUTOR_LLM_TIMEOUT_S", "12.5")
    monkeypatch.setenv("TUTOR_PROMPTS_DIR", str(tmp_path))
    settings = Settings(_env_file=None)
    assert (settings.llm_model, settings.llm_timeout_s, settings.prompts_dir) == (
        "haiku",
        12.5,
        tmp_path,
    )


@pytest.mark.parametrize("name", ["TUTOR_LLM_TIMEOUT_S", "TUTOR_LLM_COMMAND"])
def test_invalid_llm_settings_are_rejected(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setenv(name, "0" if name.endswith("_S") else "")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_unknown_backend_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUTOR_LLM_BACKEND", "gpt")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_agy_backend_is_built_from_its_own_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUTOR_LLM_BACKEND", "agy")
    monkeypatch.setenv("TUTOR_AGY_MODEL", "gemini-4-neon-medium")
    monkeypatch.setenv("TUTOR_AGY_TIMEOUT_S", "30")
    settings = Settings(_env_file=None)
    assert (settings.agy_command, settings.agy_model, settings.agy_timeout_s) == (
        "agy",
        "gemini-4-neon-medium",
        30,
    )
    assert isinstance(create_llm(settings), AgyCliLLMClient)


@pytest.mark.parametrize("name", ["TUTOR_AGY_TIMEOUT_S", "TUTOR_AGY_COMMAND", "TUTOR_AGY_MODEL"])
def test_invalid_agy_settings_are_rejected(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setenv(name, "0" if name.endswith("_S") else "")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_live_llm_defaults_to_claude_cli_with_gemini_settings_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(_env_file=None)
    assert settings.live_llm_backend == "claude_code"
    assert isinstance(create_live_llm(settings), ClaudeCliLLMClient)
    assert settings.gemini_model == "gemini-3.8-flash"
    assert settings.gemini_location == "global"
    assert settings.gemini_thinking_budget == 0

    monkeypatch.setenv("TUTOR_LIVE_LLM_BACKEND", "agy")
    assert isinstance(create_live_llm(Settings(_env_file=None)), AgyCliLLMClient)
