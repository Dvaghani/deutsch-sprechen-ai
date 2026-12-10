import sys
from pathlib import Path

from app.settings import Settings

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from llm_latency import active_model, apply_overrides


def test_model_override_goes_to_the_selected_backend() -> None:
    base = Settings(_env_file=None)
    claude = apply_overrides(base, None, "haiku")
    assert (claude.llm_backend, claude.llm_model, claude.agy_model) == (
        "claude_code",
        "haiku",
        base.agy_model,
    )
    agy = apply_overrides(base, "agy", "gemini-4-neon-high")
    assert (agy.llm_backend, agy.llm_model, active_model(agy)) == (
        "agy",
        base.llm_model,
        "gemini-4-neon-high",
    )


def test_no_overrides_keep_settings() -> None:
    base = Settings(_env_file=None)
    assert apply_overrides(base, None, None) == base
    assert active_model(base) == base.llm_model


def test_groq_backend_and_model_override_use_the_groq_model_field() -> None:
    base = Settings(_env_file=None)
    groq = apply_overrides(base, "groq", "openai/gpt-oss-20b")
    assert (groq.llm_backend, groq.llm_model, groq.groq_model) == (
        "groq",
        base.llm_model,
        "openai/gpt-oss-20b",
    )
    assert active_model(groq) == "openai/gpt-oss-20b"
    assert active_model(apply_overrides(base, "groq", None)) == base.groq_model
