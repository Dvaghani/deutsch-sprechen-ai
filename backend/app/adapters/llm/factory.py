"""Build an LLM client by backend name."""

from typing import assert_never

from app.adapters.llm.agy_cli import AgyCliLLMClient
from app.adapters.llm.claude_cli import ClaudeCliLLMClient
from app.adapters.llm.prompts import FilePromptLoader
from app.ports.llm import LLMClient
from app.settings import LlmBackend, Settings

__all__ = ["LlmBackend", "create_llm"]


def create_llm(settings: Settings) -> LLMClient:
    backend = settings.llm_backend
    if backend == "claude_code":
        return ClaudeCliLLMClient(
            FilePromptLoader(settings.prompts_dir),
            command=settings.llm_command,
            model=settings.llm_model,
            timeout_s=settings.llm_timeout_s,
        )
    if backend == "agy":
        return AgyCliLLMClient(
            FilePromptLoader(settings.prompts_dir),
            command=settings.agy_command,
            model=settings.agy_model,
            timeout_s=settings.agy_timeout_s,
        )
    assert_never(backend)
