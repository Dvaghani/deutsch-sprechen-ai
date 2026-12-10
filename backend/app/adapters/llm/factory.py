"""Build an LLM client by backend name."""

from typing import assert_never

from app.adapters.llm.agy_cli import AgyCliLLMClient
from app.adapters.llm.claude_cli import ClaudeCliLLMClient
from app.adapters.llm.gemini_vertex import GeminiVertexLLMClient
from app.adapters.llm.groq_api import GroqClient
from app.adapters.llm.prompts import FilePromptLoader
from app.ports.llm import LLMClient
from app.settings import LlmBackend, Settings

__all__ = ["LlmBackend", "build_backend", "configured_model", "create_live_llm", "create_llm"]


def configured_model(backend: LlmBackend, settings: Settings) -> str:
    """The model id the settings name for ``backend``."""
    if backend == "claude_code":
        return settings.llm_model
    if backend == "agy":
        return settings.agy_model
    if backend == "gemini_vertex":
        return settings.gemini_model
    if backend == "groq":
        return settings.groq_model
    assert_never(backend)


def build_backend(backend: LlmBackend, settings: Settings, model: str | None = None) -> LLMClient:
    """Build one client; ``model`` overrides the model the settings name for ``backend``."""
    chosen = model or configured_model(backend, settings)
    loader = FilePromptLoader(settings.prompts_dir)
    if backend == "claude_code":
        return ClaudeCliLLMClient(
            loader,
            command=settings.llm_command,
            model=chosen,
            timeout_s=settings.llm_timeout_s,
        )
    if backend == "agy":
        return AgyCliLLMClient(
            loader,
            command=settings.agy_command,
            model=chosen,
            timeout_s=settings.agy_timeout_s,
        )
    if backend == "gemini_vertex":
        return GeminiVertexLLMClient(
            loader,
            project_id=settings.google_project_id,
            location=settings.gemini_location,
            model=chosen,
            timeout_s=settings.gemini_timeout_s,
            thinking_budget=settings.gemini_thinking_budget,
            credentials_file=settings.google_credentials_file,
        )
    if backend == "groq":
        return GroqClient(
            loader,
            api_key=settings.groq_api_key,
            model=chosen,
            reasoning_effort=settings.groq_reasoning_effort,
            timeout_s=settings.groq_timeout_s,
        )
    assert_never(backend)


def create_llm(settings: Settings) -> LLMClient:
    """Build the default LLM client (used for offline / non-streaming jobs and Ask the tutor)."""
    return build_backend(settings.llm_backend, settings)


def create_live_llm(settings: Settings) -> LLMClient:
    """Build the live conversational tutor LLM client (``TUTOR_LIVE_LLM_BACKEND``)."""
    return build_backend(settings.live_llm_backend, settings)
