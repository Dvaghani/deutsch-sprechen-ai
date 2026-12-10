"""LLM backend using Groq's OpenAI-compatible chat completions API.

Facts that shape this adapter (checked against the real API):

- Structured output is ``response_format`` of type ``json_schema``. Strict mode (constrained
  decoding) exists for the ``openai/gpt-oss-*`` models only; other models get ``strict: false``
  (best effort). The schema is converted by ``groq_strict_schema``. If Groq still rejects a
  schema with a 400, that response model falls back to ``strict: false`` for good (logged once).
- Structured output cannot be combined with streaming, so ``generate_stream`` is unsupported;
  the live service then falls back to ``generate``.
- Rate limits arrive as 429 with ``retry-after`` (seconds); limits and what is left are in the
  ``x-ratelimit-*`` response headers.

One ``httpx2.AsyncClient`` is built in the constructor (connection pooling, no TLS handshake per
call) and released by ``aclose``. The API key is a ``SecretStr``; it is only read to build the
``Authorization`` header and is never logged or put in an error message.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Final

import httpx2
from pydantic import BaseModel, SecretStr, ValidationError

from app.adapters.llm.claude_cli import (
    MAX_ATTEMPTS,
    build_retry_prompt,
    format_validation_error,
)
from app.adapters.llm.groq_schema import groq_strict_schema
from app.adapters.llm.prompts import FilePromptLoader
from app.ports.llm import (
    LLMCallError,
    LLMRateLimitError,
    LLMResponseValidationError,
    LLMStreamEvent,
    LLMTimeoutError,
    LLMUnsupportedError,
    ResponseT,
)

logger = logging.getLogger(__name__)

GROQ_BASE_URL: Final = "https://api.groq.com/openai/v1"
CHAT_COMPLETIONS_PATH: Final = "/chat/completions"
DEFAULT_GROQ_MODEL: Final = "openai/gpt-oss-120b"
DEFAULT_GROQ_TIMEOUT_S: Final = 20.0
STRICT_MODEL_PREFIX: Final = "openai/gpt-oss-"  # constrained decoding exists for these only
MAX_RATE_LIMIT_WAIT_S: Final = 3.0  # a longer retry-after is the caller's problem
SERVER_ERROR_BACKOFF_S: Final = 0.5
MAX_ERROR_MESSAGE_CHARS: Final = 300
JSON_VALIDATE_FAILED: Final = "json_validate_failed"
SYSTEM_PROMPT: Final = (
    "You are a data service for a German language tutor. Answer only with JSON that matches the "
    "required schema. Do not add explanations."
)


class _Message(BaseModel):
    content: str | None = None


class _Choice(BaseModel):
    message: _Message
    finish_reason: str | None = None


class _Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0


class _ChatResponse(BaseModel):
    choices: list[_Choice]
    usage: _Usage = _Usage()


class _ErrorDetail(BaseModel):
    message: str = ""
    code: str | None = None


class _ErrorBody(BaseModel):
    error: _ErrorDetail = _ErrorDetail()


@dataclass(frozen=True)
class _Completion:
    content: str
    finish_reason: str | None
    prompt_tokens: int
    completion_tokens: int
    remaining_requests: str
    remaining_tokens: str


class _SchemaRejectedError(Exception):
    """Groq answered 400 to a strict schema (internal; triggers the best-effort fallback)."""


class _OutputRejectedError(Exception):
    """Groq could not produce JSON that fits the schema (``json_validate_failed``)."""


@dataclass
class _CallStats:
    attempts: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    remaining_requests: str = "?"
    remaining_tokens: str = "?"

    def add(self, completion: _Completion) -> None:
        self.prompt_tokens += completion.prompt_tokens
        self.completion_tokens += completion.completion_tokens
        self.remaining_requests = completion.remaining_requests
        self.remaining_tokens = completion.remaining_tokens


def _error_text(response: httpx2.Response) -> tuple[str, str | None]:
    """Short message and code from an error body; empty when the body is not Groq's format."""
    try:
        detail = _ErrorBody.model_validate_json(response.content).error
    except ValidationError:
        return "", None
    return detail.message[:MAX_ERROR_MESSAGE_CHARS], detail.code


def _retry_after_s(response: httpx2.Response) -> float | None:
    try:
        return float(response.headers["retry-after"])
    except (KeyError, ValueError):
        return None


class GroqClient:
    """Groq chat completions behind the ``LLMClient`` port."""

    def __init__(
        self,
        loader: FilePromptLoader,
        *,
        api_key: SecretStr | None,
        model: str = DEFAULT_GROQ_MODEL,
        reasoning_effort: str = "low",
        timeout_s: float = DEFAULT_GROQ_TIMEOUT_S,
        base_url: str = GROQ_BASE_URL,
        transport: httpx2.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if api_key is None or not api_key.get_secret_value():
            raise LLMCallError("Groq needs an API key: set GROQ_API_KEY (see .env.example)")
        self._loader = loader
        self._model = model
        self._reasoning_effort = reasoning_effort
        self._timeout_s = timeout_s
        self._sleep = sleep
        self._strict = model.startswith(STRICT_MODEL_PREFIX)
        self._strict_rejected: set[type[BaseModel]] = set()
        self._client = httpx2.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key.get_secret_value()}"},
            timeout=httpx2.Timeout(timeout_s),
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def generate(
        self,
        prompt_id: str,
        variables: Mapping[str, str],
        response_model: type[ResponseT],
    ) -> ResponseT:
        template = self._loader.load(prompt_id)
        base_prompt = prompt = template.render(variables)
        started = time.perf_counter()
        stats = _CallStats()
        outcome = "call_error"
        try:
            last_error = ""
            for stats.attempts in range(1, MAX_ATTEMPTS + 1):
                logger.debug("Groq prompt %s attempt %d:\n%s", prompt_id, stats.attempts, prompt)
                try:
                    completion = await self._complete(prompt, response_model)
                except _OutputRejectedError as exc:
                    last_error = str(exc)
                else:
                    stats.add(completion)
                    try:
                        result = self._parse(completion, response_model)
                    except ValidationError as exc:
                        last_error = format_validation_error(exc)
                    else:
                        outcome = "ok" if stats.attempts == 1 else "validation_retry"
                        return result
                prompt = build_retry_prompt(base_prompt, last_error)
            outcome = "invalid"
            raise LLMResponseValidationError(prompt_id, last_error)
        except LLMTimeoutError:
            outcome = "timeout"
            raise
        finally:
            logger.info(
                "llm_call backend=groq prompt=%s version=%d model=%s attempts=%d latency_ms=%d "
                "prompt_tokens=%d completion_tokens=%d remaining_requests=%s remaining_tokens=%s "
                "outcome=%s",
                prompt_id,
                template.version,
                self._model,
                stats.attempts,
                (time.perf_counter() - started) * 1000,
                stats.prompt_tokens,
                stats.completion_tokens,
                stats.remaining_requests,
                stats.remaining_tokens,
                outcome,
            )

    def generate_stream(
        self,
        prompt_id: str,
        variables: Mapping[str, str],
        response_model: type[ResponseT],
        *,
        stream_field: str | None = None,
    ) -> AsyncIterator[LLMStreamEvent[ResponseT]]:
        raise LLMUnsupportedError("Groq cannot stream structured outputs; use generate()")

    @staticmethod
    def _parse(completion: _Completion, response_model: type[ResponseT]) -> ResponseT:
        if not completion.content.strip():
            raise LLMCallError(
                f"Groq returned an empty reply (finish_reason={completion.finish_reason})"
            )
        return response_model.model_validate_json(completion.content)

    async def _complete(self, prompt: str, response_model: type[ResponseT]) -> _Completion:
        """One completion; a schema Groq rejects in strict mode is retried best-effort."""
        strict = self._strict and response_model not in self._strict_rejected
        try:
            return await self._request(prompt, response_model, strict=strict)
        except _SchemaRejectedError:
            logger.warning(
                "Groq rejected the strict schema of %s; using best-effort json_schema for it",
                response_model.__name__,
            )
            self._strict_rejected.add(response_model)
            return await self._request(prompt, response_model, strict=False)

    def _build_body(
        self, prompt: str, response_model: type[ResponseT], *, strict: bool
    ) -> dict[str, object]:
        body: dict[str, object] = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": response_model.__name__,
                    "strict": strict,
                    "schema": groq_strict_schema(response_model),
                },
            },
        }
        if self._model.startswith(STRICT_MODEL_PREFIX):  # only gpt-oss takes reasoning_effort
            body["reasoning_effort"] = self._reasoning_effort
        return body

    async def _request(
        self, prompt: str, response_model: type[ResponseT], *, strict: bool
    ) -> _Completion:
        body = self._build_body(prompt, response_model, strict=strict)
        for transport_attempt in (1, 2):
            response = await self._post(body)
            status = response.status_code
            if status == httpx2.codes.OK:
                return self._read_completion(response)
            message, code = _error_text(response)
            if status in (httpx2.codes.UNAUTHORIZED, httpx2.codes.FORBIDDEN):
                raise LLMCallError("Groq rejected the API key (check GROQ_API_KEY)")
            if status == httpx2.codes.TOO_MANY_REQUESTS:
                wait = _retry_after_s(response)
                if transport_attempt == 1 and wait is not None and wait <= MAX_RATE_LIMIT_WAIT_S:
                    await self._sleep(wait)
                    continue
                raise LLMRateLimitError(
                    f"Groq rate limit reached (retry after {wait if wait is not None else '?'} s)",
                    retry_after_s=wait,
                )
            if status >= httpx2.codes.INTERNAL_SERVER_ERROR:
                if transport_attempt == 1:
                    await self._sleep(SERVER_ERROR_BACKOFF_S)
                    continue
                raise LLMCallError(f"Groq server error {status}: {message}")
            if status == httpx2.codes.BAD_REQUEST:
                if code == JSON_VALIDATE_FAILED:
                    raise _OutputRejectedError("the reply was not valid JSON for the schema")
                if strict:
                    raise _SchemaRejectedError
            raise LLMCallError(f"Groq error {status}: {message}")
        raise AssertionError("unreachable: the second attempt always returns or raises")

    async def _post(self, body: dict[str, object]) -> httpx2.Response:
        try:
            async with asyncio.timeout(self._timeout_s):
                return await self._client.post(CHAT_COMPLETIONS_PATH, json=body)
        except (TimeoutError, httpx2.TimeoutException) as exc:
            raise LLMTimeoutError(f"Groq call timed out after {self._timeout_s:g} s") from exc
        except httpx2.HTTPError as exc:
            raise LLMCallError(f"Groq call failed ({type(exc).__name__})") from exc

    @staticmethod
    def _read_completion(response: httpx2.Response) -> _Completion:
        try:
            parsed = _ChatResponse.model_validate_json(response.content)
        except ValidationError as exc:
            raise LLMCallError("Groq answered with an unexpected response format") from exc
        if not parsed.choices:
            raise LLMCallError("Groq answered without a choice")
        choice = parsed.choices[0]
        headers = response.headers
        return _Completion(
            content=choice.message.content or "",
            finish_reason=choice.finish_reason,
            prompt_tokens=parsed.usage.prompt_tokens,
            completion_tokens=parsed.usage.completion_tokens,
            remaining_requests=headers.get("x-ratelimit-remaining-requests", "?"),
            remaining_tokens=headers.get("x-ratelimit-remaining-tokens", "?"),
        )
