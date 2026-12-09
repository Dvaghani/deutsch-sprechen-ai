"""LLM port: one typed, validated call, plus the errors any backend can raise.

Nothing here may mention a specific backend (Claude Code CLI, Anthropic API, ...).
"""

from collections.abc import Mapping
from typing import Protocol, TypeVar

from pydantic import BaseModel

ResponseT = TypeVar("ResponseT", bound=BaseModel)


class LLMError(Exception):
    """Base class for LLM errors."""


class PromptNotFoundError(LLMError):
    """No prompt file exists for the requested prompt id."""


class PromptFormatError(LLMError):
    """A prompt id, prompt file or its variables are malformed."""


class LLMTimeoutError(LLMError):
    """The backend did not answer within the configured timeout."""


class LLMCallError(LLMError):
    """The backend failed: it could not be started, exited with an error or returned junk."""


class LLMResponseValidationError(LLMError):
    """The answer still did not match the response model after the one retry."""

    def __init__(self, prompt_id: str, validation_error: str) -> None:
        super().__init__(f"Response to prompt {prompt_id!r} failed validation: {validation_error}")
        self.prompt_id = prompt_id
        self.validation_error = validation_error


class LLMClient(Protocol):
    async def generate(
        self,
        prompt_id: str,
        variables: Mapping[str, str],
        response_model: type[ResponseT],
    ) -> ResponseT:
        """Render prompt ``prompt_id`` with ``variables`` and return a validated answer.

        Raise a subclass of ``LLMError`` on any failure.
        """
        ...
