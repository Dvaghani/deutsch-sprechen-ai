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


class UnknownLlmModelError(ValueError):
    """A model id that is not in the allow-list of ``LlmChoices``."""


@dataclass(frozen=True)
class LlmOption:
    """One model a learner can pick: the id sent by the front end and its human label."""

    value: str
    label: str


class LlmChoices:
    """The allowed live-tutor models, each with its own ready client (built once at startup).

    Read-only after construction, so one instance is shared by all requests.
    """

    def __init__(
        self,
        clients: Mapping[str, LLMClient],
        labels: Mapping[str, str],
        default_id: str,
    ) -> None:
        if default_id not in clients:
            raise ValueError(f"default model {default_id!r} has no client")
        self._clients = dict(clients)
        self._labels = {model_id: labels.get(model_id, model_id) for model_id in self._clients}
        self._default_id = default_id

    @classmethod
    def single(cls, client: LLMClient, model_id: str = "default") -> "LlmChoices":
        """A registry with exactly one model."""
        return cls({model_id: client}, {}, model_id)

    @property
    def default_id(self) -> str:
        return self._default_id

    @property
    def default(self) -> LLMClient:
        return self._clients[self._default_id]

    def options(self) -> tuple[LlmOption, ...]:
        return tuple(LlmOption(value=i, label=self._labels[i]) for i in self._clients)

    def __contains__(self, model_id: object) -> bool:
        return model_id in self._clients

    def get(self, model_id: str | None = None) -> LLMClient:
        """The client for ``model_id`` (the default for ``None``); raise on an unknown id."""
        if model_id is None:
            return self.default
        try:
            return self._clients[model_id]
        except KeyError:
            raise UnknownLlmModelError(f"Unknown tutor model {model_id!r}") from None

    def clients(self) -> tuple[LLMClient, ...]:
        return tuple(self._clients.values())
