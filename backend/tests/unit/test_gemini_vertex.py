"""Unit tests for the Gemini Vertex AI LLM adapter and streaming JSON field extractor."""

import asyncio
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from google.genai import types
from pydantic import BaseModel, Field

from app.adapters.llm.agy_cli import AgyCliLLMClient
from app.adapters.llm.gemini_vertex import GeminiVertexLLMClient
from app.adapters.llm.json_stream import JsonStringFieldExtractor
from app.adapters.llm.prompts import FilePromptLoader
from app.ports.llm import (
    LLMCallError,
    LLMResponseValidationError,
    LLMTimeoutError,
    LLMUnsupportedError,
)


class SampleReply(BaseModel):
    say: str = Field(min_length=1)
    count: int = Field(ge=0)


@dataclass(frozen=True)
class FakeResponse:
    text: str | None


class FakeAsyncModels:
    def __init__(
        self,
        responses: Sequence[str] = (),
        stream_chunks: Sequence[Sequence[str]] = (),
        error: Exception | None = None,
        delay_s: float = 0.0,
    ) -> None:
        self._responses = list(responses)
        self._stream_chunks = [list(chunks) for chunks in stream_chunks]
        self._error = error
        self._delay_s = delay_s
        self.calls: list[tuple[str, str, types.GenerateContentConfig | None]] = []

    async def generate_content(
        self,
        *,
        model: str,
        contents: Any,
        config: types.GenerateContentConfig | None = None,
    ) -> FakeResponse:
        self.calls.append((model, str(contents), config))
        if self._delay_s > 0:
            await asyncio.sleep(self._delay_s)
        if self._error is not None:
            raise self._error
        return FakeResponse(text=self._responses.pop(0))

    async def generate_content_stream(
        self,
        *,
        model: str,
        contents: Any,
        config: types.GenerateContentConfig | None = None,
    ) -> AsyncIterator[FakeResponse]:
        self.calls.append((model, str(contents), config))
        if self._error is not None:
            raise self._error
        chunks = self._stream_chunks.pop(0)

        async def _iter() -> AsyncIterator[FakeResponse]:
            for chunk in chunks:
                if self._delay_s > 0:
                    await asyncio.sleep(self._delay_s)
                yield FakeResponse(text=chunk)

        return _iter()


@pytest.fixture
def prompts_dir(tmp_path: Path) -> Path:
    (tmp_path / "sample.md").write_text("version: 2\nSay hello to {{name}}.\n", encoding="utf-8")
    return tmp_path


def test_json_string_field_extractor_streams_escapes_and_unicode() -> None:
    extractor = JsonStringFieldExtractor("say")
    payload = r'{"meta": {"x": "ignore"}, "say": "Hi \"there\"!\n{de:Sch\u00f6n!}", "count": 2}'
    pieces = [extractor.feed(payload[i : i + 3]) for i in range(0, len(payload), 3)]
    assert "".join(pieces) == 'Hi "there"!\n{de:Schön!}'
    assert extractor.done


def test_json_string_field_extractor_skips_nested_arrays_before_target() -> None:
    extractor = JsonStringFieldExtractor("say")
    payload = '{"actions": [{"type": "show_block", "say": "nested"}], "say": "Top level."}'
    assert extractor.feed(payload) == "Top level."
    assert extractor.done


def test_gemini_generate_sets_thinking_budget_and_schema(prompts_dir: Path) -> None:
    fake = FakeAsyncModels(responses=['{"say": "Hello!", "count": 1}'])
    client = GeminiVertexLLMClient(
        FilePromptLoader(prompts_dir),
        model="gemini-3.8-flash",
        location="global",
        thinking_budget=0,
        models_client=fake,
    )
    reply = asyncio.run(client.generate("sample", {"name": "Anna"}, SampleReply))
    assert reply == SampleReply(say="Hello!", count=1)
    assert len(fake.calls) == 1
    model, contents, config = fake.calls[0]
    assert model == "gemini-3.8-flash"
    assert "Anna" in contents
    assert config is not None
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema == SampleReply.model_json_schema()
    assert config.thinking_config is not None
    assert config.thinking_config.thinking_budget == 0


def test_gemini_generate_retries_once_on_validation_error(prompts_dir: Path) -> None:
    fake = FakeAsyncModels(responses=['{"say": "", "count": -1}', '{"say": "Fixed!", "count": 2}'])
    client = GeminiVertexLLMClient(FilePromptLoader(prompts_dir), models_client=fake)
    reply = asyncio.run(client.generate("sample", {"name": "Tom"}, SampleReply))
    assert reply == SampleReply(say="Fixed!", count=2)
    assert len(fake.calls) == 2
    assert "Validation error:" in fake.calls[1][1]


def test_gemini_generate_raises_after_second_invalid_response(prompts_dir: Path) -> None:
    fake = FakeAsyncModels(responses=['{"say": ""}', '{"say": ""}'])
    client = GeminiVertexLLMClient(FilePromptLoader(prompts_dir), models_client=fake)
    with pytest.raises(LLMResponseValidationError):
        asyncio.run(client.generate("sample", {"name": "Tom"}, SampleReply))


def test_gemini_generate_stream_emits_say_deltas_then_final(prompts_dir: Path) -> None:
    fake = FakeAsyncModels(
        stream_chunks=[['{"say": "Good ', 'morning! {de:Hallo!}", ', '"count": 3}']]
    )
    client = GeminiVertexLLMClient(FilePromptLoader(prompts_dir), models_client=fake)

    async def collect() -> tuple[list[str], SampleReply | None]:
        deltas: list[str] = []
        final: SampleReply | None = None
        async for event in client.generate_stream(
            "sample", {"name": "Tom"}, SampleReply, stream_field="say"
        ):
            if event.text_delta:
                deltas.append(event.text_delta)
            if event.final is not None:
                final = event.final
        return deltas, final

    deltas, final = asyncio.run(collect())
    assert deltas == ["Good ", "morning! {de:Hallo!}"]
    assert final == SampleReply(say="Good morning! {de:Hallo!}", count=3)


def test_gemini_generate_stream_retries_once_on_invalid_json(prompts_dir: Path) -> None:
    fake = FakeAsyncModels(
        stream_chunks=[
            ['{"say": "", "count": -5}'],
            ['{"say": "Retry ok.", "count": 1}'],
        ]
    )
    client = GeminiVertexLLMClient(FilePromptLoader(prompts_dir), models_client=fake)

    async def collect() -> SampleReply | None:
        final: SampleReply | None = None
        async for event in client.generate_stream(
            "sample", {"name": "Tom"}, SampleReply, stream_field="say"
        ):
            if event.final is not None:
                final = event.final
        return final

    assert asyncio.run(collect()) == SampleReply(say="Retry ok.", count=1)
    assert len(fake.calls) == 2


def test_gemini_timeout_and_error_translation(prompts_dir: Path) -> None:
    slow = FakeAsyncModels(responses=['{"say": "Late", "count": 1}'], delay_s=0.2)
    client = GeminiVertexLLMClient(
        FilePromptLoader(prompts_dir), timeout_s=0.02, models_client=slow
    )
    with pytest.raises(LLMTimeoutError):
        asyncio.run(client.generate("sample", {"name": "Tom"}, SampleReply))

    broken = FakeAsyncModels(error=RuntimeError("network down"))
    client2 = GeminiVertexLLMClient(FilePromptLoader(prompts_dir), models_client=broken)
    with pytest.raises(LLMCallError, match="network down"):
        asyncio.run(client2.generate("sample", {"name": "Tom"}, SampleReply))


def test_agy_backend_raises_unsupported_for_streaming(prompts_dir: Path) -> None:
    # The claude CLI streams (see test_claude_cli_stream.py); agy has no streaming output.
    agy = AgyCliLLMClient(FilePromptLoader(prompts_dir))
    with pytest.raises(LLMUnsupportedError):
        agy.generate_stream("sample", {"name": "Tom"}, SampleReply)
