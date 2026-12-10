"""Build an LLM client by backend name."""

from typing import assert_never

from app.adapters.llm.agy_cli import AgyCliLLMClient
from app.adapters.llm.claude_cli import ClaudeCliLLMClient
from app.adapters.llm.gemini_vertex import GeminiVertexLLMClient
from app.adapters.llm.groq_api import GroqClient
from app.adapters.llm.prompts import FilePromptLoader
from app.ports.llm import LLMClient
from app.settings import LlmBackend, Settings

__all__ = ["LlmBackend", "create_live_llm", "create_llm"]


def _build_backend(backend: LlmBackend, settings: Settings) -> LLMClient:
    loader = FilePromptLoader(settings.prompts_dir)
    if backend == "claude_code":
        return ClaudeCliLLMClient(
            loader,
            command=settings.llm_command,
            model=settings.llm_model,
            timeout_s=settings.llm_timeout_s,
        )
    if backend == "agy":
        return AgyCliLLMClient(
            loader,
            command=settings.agy_command,
            model=settings.agy_model,
            timeout_s=settings.agy_timeout_s,
        )
    if backend == "gemini_vertex":
        return GeminiVertexLLMClient(
            loader,
            project_id=settings.google_project_id,
            location=settings.gemini_location,
            model=settings.gemini_model,
            timeout_s=settings.gemini_timeout_s,
            thinking_budget=settings.gemini_thinking_budget,
            credentials_file=settings.google_credentials_file,
        )
    if backend == "groq":
        return GroqClient(
            loader,
            api_key=settings.groq_api_key,
            model=settings.groq_model,
            reasoning_effort=settings.groq_reasoning_effort,
            timeout_s=settings.groq_timeout_s,
        )
    assert_never(backend)


def create_llm(settings: Settings) -> LLMClient:
    """Build the default LLM client (used for offline / non-streaming jobs and Ask the tutor)."""
    return _build_backend(settings.llm_backend, settings)


def create_live_llm(settings: Settings) -> LLMClient:
    """Build the live conversational tutor LLM client (``TUTOR_LIVE_LLM_BACKEND``)."""
    return _build_backend(settings.live_llm_backend, settings)
