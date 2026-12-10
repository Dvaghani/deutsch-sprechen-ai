"""LLM port: typed, validated generation and streaming, plus the errors any backend can raise.

Nothing here may mention a specific backend (Claude Code CLI, Vertex AI, Anthropic API, ...).
"""

from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from typing import Protocol, TypeVar, runtime_checkable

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


# A rate limit that clears sooner than this is a hiccup; a longer (or unknown) wait means the
# backend's daily quota is used up.
DAILY_QUOTA_MIN_RETRY_AFTER_S = 60.0


class LLMRateLimitError(LLMCallError):
    """The backend refused the call because of a rate limit or quota."""

    def __init__(self, message: str, retry_after_s: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_s = retry_after_s

    @property
    def quota_exhausted(self) -> bool:
        """True when waiting will not help soon: the daily quota is gone."""
        return self.retry_after_s is None or self.retry_after_s > DAILY_QUOTA_MIN_RETRY_AFTER_S


class LLMUnsupportedError(LLMError):
    """The backend does not support the requested operation (such as streaming)."""


class LLMResponseValidationError(LLMError):
    """The answer still did not match the response model after the one retry."""

    def __init__(self, prompt_id: str, validation_error: str) -> None:
        super().__init__(f"Response to prompt {prompt_id!r} failed validation: {validation_error}")
        self.prompt_id = prompt_id
        self.validation_error = validation_error


@dataclass(frozen=True)
class LLMStreamEvent[T: BaseModel]:
    """One event yielded by ``LLMClient.generate_stream``.

    ``text_delta`` carries incremental text from the streamed field as tokens arrive.
    The last event carries ``final`` (the validated response model instance).
    """

    text_delta: str = ""
    final: T | None = None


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

    def generate_stream(
        self,
        prompt_id: str,
        variables: Mapping[str, str],
        response_model: type[ResponseT],
        *,
        stream_field: str | None = None,
    ) -> AsyncIterator[LLMStreamEvent[ResponseT]]:
        """Stream incremental text deltas while generating a validated ``response_model``.

        When ``stream_field`` is set (e.g. ``"say"``), ``text_delta`` yields incremental unescaped
        chunks of that top-level JSON string field as tokens arrive; otherwise ``text_delta`` yields
        raw streamed text chunks. The final yielded event has ``final`` populated.

        Backends without streaming support raise ``LLMUnsupportedError``.
        """
        ...


@runtime_checkable
class AsyncCloseable(Protocol):
    """An ``LLMClient`` holding a connection pool implements this; the app calls it on shutdown."""

    async def aclose(self) -> None: ...
