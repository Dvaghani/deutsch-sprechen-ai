"""The live tutor's selectable models: settings, registry, factory and shutdown."""

import pytest
from pydantic import ValidationError

from app.adapters.llm.choices import create_live_llm_choices, live_model_ids
from app.adapters.llm.claude_cli import ClaudeCliLLMClient
from app.adapters.llm.groq_api import GroqClient
from app.ports.llm import LlmChoices, UnknownLlmModelError
from app.settings import Settings
from tests.fakes.llm import FakeLLMClient


def test_groq_default_models_list_the_configured_model_first() -> None:
    settings = Settings(
        _env_file=None, live_llm_backend="groq", groq_model="qwen/qwen3.8-27b", groq_api_key="k"
    )
    assert live_model_ids(settings) == [
        "qwen/qwen3.8-27b",
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
    ]


def test_claude_default_models() -> None:
    assert live_model_ids(Settings(_env_file=None)) == ["sonnet", "haiku", "opus"]


def test_other_backends_offer_only_the_configured_model() -> None:
    settings = Settings(_env_file=None, live_llm_backend="agy")
    assert live_model_ids(settings) == [settings.agy_model]


def test_configured_model_is_added_when_the_list_lacks_it() -> None:
    settings = Settings(_env_file=None, live_llm_models=["haiku"], llm_model="sonnet")
    assert live_model_ids(settings) == ["sonnet", "haiku"]


def test_models_come_from_a_json_env_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUTOR_LIVE_LLM_MODELS", '["sonnet", "opus"]')
    assert Settings(_env_file=None).live_llm_models == ["sonnet", "opus"]


@pytest.mark.parametrize("models", [[], ["a", "a"], ["a", " "]])
def test_invalid_model_lists_are_rejected(models: list[str]) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, live_llm_models=models)


def test_factory_builds_one_client_per_model_with_labels() -> None:
    settings = Settings(_env_file=None, live_llm_backend="claude_code", llm_model="haiku")
    choices = create_live_llm_choices(settings)
    assert choices.default_id == "haiku"
    assert [(o.value, o.label) for o in choices.options()] == [
        ("haiku", "Claude Haiku"),
        ("sonnet", "Claude Sonnet"),
        ("opus", "Claude Opus"),
    ]
    clients = choices.clients()
    assert len({id(c) for c in clients}) == 3
    assert all(isinstance(c, ClaudeCliLLMClient) for c in clients)


def test_factory_builds_groq_clients() -> None:
    settings = Settings(_env_file=None, live_llm_backend="groq", groq_api_key="k")
    assert all(isinstance(c, GroqClient) for c in create_live_llm_choices(settings).clients())


def test_registry_lookup_default_and_unknown_id() -> None:
    a, b = FakeLLMClient({}), FakeLLMClient({})
    choices = LlmChoices({"a": a, "b": b}, {"a": "Model A"}, "a")
    assert choices.get() is a and choices.get(None) is a
    assert choices.get("b") is b
    assert "b" in choices and "c" not in choices
    assert [(o.value, o.label) for o in choices.options()] == [("a", "Model A"), ("b", "b")]
    with pytest.raises(UnknownLlmModelError):
        choices.get("c")


def test_registry_rejects_a_default_without_client() -> None:
    with pytest.raises(ValueError, match="no client"):
        LlmChoices({"a": FakeLLMClient({})}, {}, "z")
