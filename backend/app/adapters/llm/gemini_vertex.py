"""LLM backend using Gemini on Vertex AI via the official ``google-genai`` async SDK.

Reuses a single ``genai.Client`` (persistent HTTP connection pool) across calls, runs natively
on the asyncio event loop (never blocking), and streams structured JSON replies with
``thinkingBudget: 0`` for low time-to-first-token on live tutor turns.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Mapping
from pathlib import Path
from typing import Any, Protocol

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import ValidationError

from app.adapters.google_common import load_google_identity
from app.adapters.llm.claude_cli import (
    MAX_ATTEMPTS,
    build_retry_prompt,
    format_validation_error,
)
from app.adapters.llm.json_stream import JsonStringFieldExtractor
from app.adapters.llm.prompts import FilePromptLoader
from app.ports.llm import (
    LLMCallError,
    LLMResponseValidationError,
    LLMStreamEvent,
    LLMTimeoutError,
    ResponseT,
)
from app.ports.speech import SpeechCredentialsError

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
DEFAULT_GEMINI_LOCATION = "global"
DEFAULT_GEMINI_TIMEOUT_S = 30.0
DEFAULT_GEMINI_THINKING_BUDGET = 0

SYSTEM_PROMPT = (
    "You are a structured service for a German language tutor. Return ONLY valid JSON matching "
    "the required JSON schema. Never wrap JSON in markdown fences or add extra keys."
)


class _TextResponse(Protocol):
    @property
    def text(self) -> str | None: ...


class AsyncModelsAPI(Protocol):
    """Minimal subset of ``google.genai.models.AsyncModels`` used by this adapter."""

    async def generate_content(
        self,
        *,
        model: str,
        contents: Any,  # SDK accepts str | Content | list[...]; we pass str
        config: types.GenerateContentConfig | None = None,
    ) -> _TextResponse: ...

    async def generate_content_stream(
        self,
        *,
        model: str,
        contents: Any,  # SDK accepts str | Content | list[...]; we pass str
        config: types.GenerateContentConfig | None = None,
    ) -> AsyncIterator[_TextResponse]: ...


def _build_vertex_client(
    *,
    project_id: str | None,
    location: str,
    credentials_file: Path | None,
) -> genai.Client:
    try:
        identity = load_google_identity(credentials_file)
    except SpeechCredentialsError as exc:
        raise LLMCallError(f"Vertex AI credentials unavailable: {exc}") from exc

    resolved_project = project_id or identity.project_id
    if not resolved_project:
        raise LLMCallError(
            "Vertex AI requires a GCP project id (set TUTOR_GOOGLE_PROJECT_ID in .env)"
        )

    return genai.Client(
        vertexai=True,
        project=resolved_project,
        location=location,
        credentials=identity.credentials,
    )


def _strip_json_fences(raw: str) -> str:
    """Defensively unwrap ```json ... ``` fences if the model ever adds them."""
    text = raw.strip()
    if text.startswith("```"):
        first_nl = text.find("\n")
        if first_nl != -1:
            text = text[first_nl + 1 :]
        if text.endswith("```"):
            text = text[:-3]
    return text.strip()


def _parse_response(raw: str, response_model: type[ResponseT]) -> ResponseT:
    cleaned = _strip_json_fences(raw)
    if not cleaned:
        raise LLMCallError("Vertex AI returned an empty response")
    return response_model.model_validate_json(cleaned)


class GeminiVertexLLMClient:
    """Persistent async Vertex AI Gemini client behind the ``LLMClient`` port."""

    def __init__(
        self,
        loader: FilePromptLoader,
        *,
        project_id: str | None = None,
        location: str = DEFAULT_GEMINI_LOCATION,
        model: str = DEFAULT_GEMINI_MODEL,
        timeout_s: float = DEFAULT_GEMINI_TIMEOUT_S,
        thinking_budget: int = DEFAULT_GEMINI_THINKING_BUDGET,
        credentials_file: Path | None = None,
        models_client: AsyncModelsAPI | None = None,
    ) -> None:
        self._loader = loader
        self._model = model
        self._location = location
        self._timeout_s = timeout_s
        self._thinking_budget = thinking_budget
        self._client: genai.Client | None = None
        if models_client is not None:
            self._models: AsyncModelsAPI = models_client
        else:
            self._client = _build_vertex_client(
                project_id=project_id,
                location=location,
                credentials_file=credentials_file,
            )
            self._models = self._client.aio.models

    def _build_config(self, response_model: type[ResponseT]) -> types.GenerateContentConfig:
        return types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            response_mime_type="application/json",
            response_json_schema=response_model.model_json_schema(),
            thinking_config=types.ThinkingConfig(thinking_budget=self._thinking_budget),
        )

    async def generate(
        self,
        prompt_id: str,
        variables: Mapping[str, str],
        response_model: type[ResponseT],
    ) -> ResponseT:
        template = self._loader.load(prompt_id)
        base_prompt = prompt = template.render(variables)
        config = self._build_config(response_model)
        started = time.perf_counter()
        attempts = 0
        outcome = "call_error"
        try:
            last_error = ""
            for attempts in range(1, MAX_ATTEMPTS + 1):
                logger.debug("Vertex LLM prompt %s attempt %d:\n%s", prompt_id, attempts, prompt)
                raw = await self._call_once(prompt, config)
                try:
                    result = _parse_response(raw, response_model)
                except ValidationError as exc:
                    last_error = format_validation_error(exc)
                    prompt = build_retry_prompt(base_prompt, last_error)
                    continue
                outcome = "ok" if attempts == 1 else "validation_retry"
                return result
            outcome = "invalid"
            raise LLMResponseValidationError(prompt_id, last_error)
        except LLMTimeoutError:
            outcome = "timeout"
            raise
        finally:
            logger.info(
                "llm_call backend=gemini_vertex prompt=%s version=%d model=%s location=%s "
                "attempts=%d latency_ms=%d outcome=%s",
                prompt_id,
                template.version,
                self._model,
                self._location,
                attempts,
                (time.perf_counter() - started) * 1000,
                outcome,
            )

    async def generate_stream(
        self,
        prompt_id: str,
        variables: Mapping[str, str],
        response_model: type[ResponseT],
        *,
        stream_field: str | None = None,
    ) -> AsyncIterator[LLMStreamEvent[ResponseT]]:
        template = self._loader.load(prompt_id)
        base_prompt = prompt = template.render(variables)
        config = self._build_config(response_model)
        started = time.perf_counter()
        ttft_ms: float | None = None
        attempts = 0
        outcome = "call_error"
        try:
            last_error = ""
            for attempts in range(1, MAX_ATTEMPTS + 1):
                logger.debug(
                    "Vertex LLM stream prompt %s attempt %d:\n%s", prompt_id, attempts, prompt
                )
                extractor = (
                    JsonStringFieldExtractor(stream_field) if stream_field is not None else None
                )
                raw_parts: list[str] = []
                async for piece in self._stream_once(prompt, config):
                    raw_parts.append(piece)
                    delta = extractor.feed(piece) if extractor is not None else piece
                    if delta:
                        if ttft_ms is None:
                            ttft_ms = (time.perf_counter() - started) * 1000
                        if attempts == 1:
                            yield LLMStreamEvent(text_delta=delta)
                full_raw = "".join(raw_parts)
                try:
                    result = _parse_response(full_raw, response_model)
                except ValidationError as exc:
                    last_error = format_validation_error(exc)
                    prompt = build_retry_prompt(base_prompt, last_error)
                    continue
                outcome = "ok" if attempts == 1 else "validation_retry"
                yield LLMStreamEvent(final=result)
                return
            outcome = "invalid"
            raise LLMResponseValidationError(prompt_id, last_error)
        except LLMTimeoutError:
            outcome = "timeout"
            raise
        finally:
            logger.info(
                "llm_stream backend=gemini_vertex prompt=%s version=%d model=%s location=%s "
                "attempts=%d ttft_ms=%s latency_ms=%d outcome=%s",
                prompt_id,
                template.version,
                self._model,
                self._location,
                attempts,
                f"{ttft_ms:.0f}" if ttft_ms is not None else "none",
                (time.perf_counter() - started) * 1000,
                outcome,
            )

    async def _call_once(self, prompt: str, config: types.GenerateContentConfig) -> str:
        try:
            async with asyncio.timeout(self._timeout_s):
                response = await self._models.generate_content(
                    model=self._model,
                    contents=prompt,
                    config=config,
                )
        except TimeoutError as exc:
            raise LLMTimeoutError(f"Vertex AI call timed out after {self._timeout_s:g} s") from exc
        except genai_errors.APIError as exc:
            raise LLMCallError(f"Vertex AI API error ({exc.code}): {exc.message}") from exc
        except Exception as exc:
            raise LLMCallError(f"Vertex AI call failed ({type(exc).__name__}): {exc}") from exc
        return response.text or ""

    async def _stream_once(
        self, prompt: str, config: types.GenerateContentConfig
    ) -> AsyncIterator[str]:
        try:
            async with asyncio.timeout(self._timeout_s):
                stream = await self._models.generate_content_stream(
                    model=self._model,
                    contents=prompt,
                    config=config,
                )
                async for chunk in stream:
                    text = chunk.text
                    if text:
                        yield text
        except TimeoutError as exc:
            raise LLMTimeoutError(
                f"Vertex AI stream timed out after {self._timeout_s:g} s"
            ) from exc
        except genai_errors.APIError as exc:
            raise LLMCallError(f"Vertex AI API error ({exc.code}): {exc.message}") from exc
        except Exception as exc:
            raise LLMCallError(f"Vertex AI stream failed ({type(exc).__name__}): {exc}") from exc
