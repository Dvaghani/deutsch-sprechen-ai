import asyncio
import json
import logging
from collections.abc import Callable
from pathlib import Path

import httpx2
import pytest
from pydantic import BaseModel, SecretStr

from app.adapters.llm.factory import create_live_llm, create_llm
from app.adapters.llm.groq_api import GroqClient
from app.adapters.llm.prompts import FilePromptLoader
from app.ports.llm import (
    AsyncCloseable,
    LLMCallError,
    LLMRateLimitError,
    LLMResponseValidationError,
    LLMTimeoutError,
    LLMUnsupportedError,
)
from app.settings import Settings

KEY = "gsk_test_secret_value"


class Word(BaseModel):
    word: str
    gender: str


def completion(content: str, **headers: str) -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 7},
        },
        headers={
            "x-ratelimit-remaining-requests": "999",
            "x-ratelimit-remaining-tokens": "7000",
            **headers,
        },
    )


GOOD = json.dumps({"word": "Hund", "gender": "m"})


class Server:
    """Scripted fake of the Groq endpoint: one canned response (or exception) per request."""

    def __init__(self, *script: httpx2.Response | Exception | Callable[[], None]) -> None:
        self._script = list(script)
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        item = self._script.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            item()
            raise AssertionError("callables must not be reached")
        return item

    def body(self, index: int = 0) -> dict[str, object]:
        parsed: dict[str, object] = json.loads(self.requests[index].content)
        return parsed


class Sleeps:
    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)


@pytest.fixture
def prompts_dir(tmp_path: Path) -> Path:
    (tmp_path / "word.md").write_text("version: 7\nGender of {{word}}?", encoding="utf-8")
    return tmp_path


def make_client(
    prompts_dir: Path,
    server: Server,
    sleeps: Sleeps | None = None,
    *,
    model: str = "openai/gpt-oss-120b",
    timeout_s: float = 5.0,
    key: str | None = KEY,
) -> GroqClient:
    return GroqClient(
        FilePromptLoader(prompts_dir),
        api_key=SecretStr(key) if key is not None else None,
        model=model,
        reasoning_effort="low",
        timeout_s=timeout_s,
        transport=httpx2.MockTransport(server),
        sleep=sleeps or Sleeps(),
    )


async def run_generate(client: GroqClient) -> Word:
    try:
        return await client.generate("word", {"word": "Hund"}, Word)
    finally:
        await client.aclose()


def generate(client: GroqClient) -> Word:
    return asyncio.run(run_generate(client))


def test_request_has_model_effort_strict_schema_prompt_and_auth(prompts_dir: Path) -> None:
    server = Server(completion(GOOD))
    assert generate(make_client(prompts_dir, server)) == Word(word="Hund", gender="m")
    request = server.requests[0]
    assert request.url == "https://api.groq.com/openai/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    body = server.body()
    assert body["model"] == "openai/gpt-oss-120b"
    assert body["reasoning_effort"] == "low"
    fmt = body["response_format"]
    assert isinstance(fmt, dict)
    assert fmt["type"] == "json_schema"
    assert fmt["json_schema"]["strict"] is True
    assert fmt["json_schema"]["schema"]["required"] == ["word", "gender"]
    assert fmt["json_schema"]["schema"]["additionalProperties"] is False
    messages = body["messages"]
    assert isinstance(messages, list)
    assert [m["role"] for m in messages] == ["system", "user"]
    assert messages[1]["content"] == "Gender of Hund?"


def test_other_models_get_best_effort_schema_and_no_reasoning_effort(prompts_dir: Path) -> None:
    server = Server(completion(GOOD))
    generate(make_client(prompts_dir, server, model="qwen/qwen3.8-27b"))
    body = server.body()
    assert "reasoning_effort" not in body
    assert body["response_format"]["json_schema"]["strict"] is False  # type: ignore[index]


def test_validation_failure_is_retried_once_with_the_error(prompts_dir: Path) -> None:
    server = Server(completion('{"word": "Hund"}'), completion(GOOD))
    assert generate(make_client(prompts_dir, server)) == Word(word="Hund", gender="m")
    retry_prompt = server.body(1)["messages"][1]["content"]  # type: ignore[index]
    assert "Validation error: gender" in retry_prompt
    assert retry_prompt.startswith("Gender of Hund?")


def test_second_validation_failure_raises_typed_error(prompts_dir: Path) -> None:
    server = Server(completion("not json"), completion('{"word": 1, "gender": "m"}'))
    with pytest.raises(LLMResponseValidationError):
        generate(make_client(prompts_dir, server))
    assert len(server.requests) == 2


def test_empty_reply_is_a_call_error(prompts_dir: Path) -> None:
    with pytest.raises(LLMCallError, match="empty"):
        generate(make_client(prompts_dir, Server(completion(""))))


@pytest.mark.parametrize("status", [401, 403])
def test_rejected_key_gives_a_clear_error_without_the_key(prompts_dir: Path, status: int) -> None:
    server = Server(httpx2.Response(status, json={"error": {"message": f"bad {KEY}"}}))
    with pytest.raises(LLMCallError, match="rejected the API key") as info:
        generate(make_client(prompts_dir, server))
    assert KEY not in str(info.value)


def test_short_rate_limit_waits_and_retries_once(prompts_dir: Path) -> None:
    server = Server(httpx2.Response(429, headers={"retry-after": "2"}), completion(GOOD))
    sleeps = Sleeps()
    assert generate(make_client(prompts_dir, server, sleeps)).word == "Hund"
    assert sleeps.delays == [2.0]


@pytest.mark.parametrize(
    ("headers", "retry_after_s", "quota_exhausted"),
    [
        ({"retry-after": "30"}, 30.0, False),
        ({"retry-after": "7200"}, 7200.0, True),
        ({}, None, True),
    ],
)
def test_long_or_unknown_rate_limit_raises_without_waiting(
    prompts_dir: Path,
    headers: dict[str, str],
    retry_after_s: float | None,
    quota_exhausted: bool,
) -> None:
    server = Server(httpx2.Response(429, headers=headers))
    sleeps = Sleeps()
    with pytest.raises(LLMRateLimitError, match="rate limit") as info:
        generate(make_client(prompts_dir, server, sleeps))
    assert info.value.retry_after_s == retry_after_s
    assert info.value.quota_exhausted is quota_exhausted
    assert isinstance(info.value, LLMCallError)
    assert sleeps.delays == []
    assert len(server.requests) == 1


def test_server_error_is_retried_once_with_backoff(prompts_dir: Path) -> None:
    server = Server(httpx2.Response(503), completion(GOOD))
    sleeps = Sleeps()
    assert generate(make_client(prompts_dir, server, sleeps)).word == "Hund"
    assert len(sleeps.delays) == 1


def test_repeated_server_error_raises(prompts_dir: Path) -> None:
    server = Server(httpx2.Response(500), httpx2.Response(502, json={"error": {"message": "x"}}))
    with pytest.raises(LLMCallError, match="server error 502"):
        generate(make_client(prompts_dir, server))


def test_timeout_raises_timeout_error(prompts_dir: Path) -> None:
    server = Server(httpx2.ReadTimeout("slow"))
    with pytest.raises(LLMTimeoutError):
        generate(make_client(prompts_dir, server))


def test_network_failure_raises_call_error(prompts_dir: Path) -> None:
    server = Server(httpx2.ConnectError("no route"))
    with pytest.raises(LLMCallError, match="ConnectError"):
        generate(make_client(prompts_dir, server))


def test_rejected_strict_schema_falls_back_to_best_effort_once_per_model(
    prompts_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    rejected = httpx2.Response(400, json={"error": {"message": "schema not supported"}})
    server = Server(rejected, completion(GOOD), completion(GOOD))

    async def twice() -> None:
        client = make_client(prompts_dir, server)
        try:
            await client.generate("word", {"word": "Hund"}, Word)
            await client.generate("word", {"word": "Hund"}, Word)
        finally:
            await client.aclose()

    with caplog.at_level(logging.WARNING, logger="app.adapters.llm.groq_api"):
        asyncio.run(twice())
    strict_flags = [
        server.body(i)["response_format"]["json_schema"]["strict"]  # type: ignore[index]
        for i in range(3)
    ]
    assert strict_flags == [True, False, False]
    assert sum("rejected the strict schema" in r.message for r in caplog.records) == 1


def test_bad_request_that_is_not_a_schema_problem_still_raises(prompts_dir: Path) -> None:
    server = Server(
        httpx2.Response(400, json={"error": {"message": "nope"}}),
        httpx2.Response(400, json={"error": {"message": "nope"}}),
    )
    with pytest.raises(LLMCallError, match="Groq error 400: nope"):
        generate(make_client(prompts_dir, server))


def test_json_validate_failed_counts_as_a_validation_failure_and_retries(
    prompts_dir: Path,
) -> None:
    failed = httpx2.Response(
        400, json={"error": {"message": "bad json", "code": "json_validate_failed"}}
    )
    server = Server(failed, completion(GOOD))
    assert generate(make_client(prompts_dir, server)).word == "Hund"
    assert "did not match the required JSON schema" in server.body(1)["messages"][1]["content"]  # type: ignore[index]


def test_log_line_has_metrics_but_neither_key_nor_prompt_text(
    prompts_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG - 1, logger="app.adapters.llm.groq_api"):
        generate(make_client(prompts_dir, Server(completion(GOOD))))
    (line,) = [r.getMessage() for r in caplog.records if r.getMessage().startswith("llm_call")]
    for expected in (
        "backend=groq",
        "prompt=word",
        "version=7",
        "model=openai/gpt-oss-120b",
        "attempts=1",
        "prompt_tokens=11",
        "completion_tokens=7",
        "remaining_requests=999",
        "remaining_tokens=7000",
        "outcome=ok",
    ):
        assert expected in line
    assert KEY not in caplog.text
    assert "Hund" not in line


def test_streaming_is_unsupported(prompts_dir: Path) -> None:
    client = make_client(prompts_dir, Server())
    with pytest.raises(LLMUnsupportedError):
        client.generate_stream("word", {"word": "Hund"}, Word, stream_field="say")
    asyncio.run(client.aclose())


def test_missing_key_fails_at_construction(prompts_dir: Path) -> None:
    with pytest.raises(LLMCallError, match="GROQ_API_KEY"):
        make_client(prompts_dir, Server(), key=None)
    with pytest.raises(LLMCallError, match="GROQ_API_KEY"):
        make_client(prompts_dir, Server(), key="")


def test_client_can_be_closed_through_the_port(prompts_dir: Path) -> None:
    client = make_client(prompts_dir, Server())
    assert isinstance(client, AsyncCloseable)
    asyncio.run(client.aclose())


def test_key_never_appears_in_settings_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", KEY)
    settings = Settings(_env_file=None)
    assert settings.groq_api_key is not None
    assert settings.groq_api_key.get_secret_value() == KEY
    assert KEY not in repr(settings)
    assert KEY not in str(settings)


def test_settings_defaults_and_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    settings = Settings(_env_file=None)
    assert settings.groq_api_key is None
    assert (settings.groq_model, settings.groq_reasoning_effort, settings.groq_timeout_s) == (
        "openai/gpt-oss-120b",
        "low",
        20,
    )
    assert settings.llm_backend == settings.live_llm_backend == "claude_code"
    monkeypatch.setenv("TUTOR_GROQ_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setenv("TUTOR_GROQ_REASONING_EFFORT", "high")
    monkeypatch.setenv("TUTOR_GROQ_TIMEOUT_S", "7")
    monkeypatch.setenv("GROQ_API_KEY", "   ")
    changed = Settings(_env_file=None)
    assert (changed.groq_model, changed.groq_reasoning_effort, changed.groq_timeout_s) == (
        "openai/gpt-oss-20b",
        "high",
        7,
    )
    assert changed.groq_api_key is None  # a blank key counts as unset


@pytest.mark.parametrize("name", ["TUTOR_GROQ_TIMEOUT_S", "TUTOR_GROQ_REASONING_EFFORT"])
def test_invalid_groq_settings_are_rejected(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setenv(name, "0" if name.endswith("_S") else "extreme")
    with pytest.raises(ValueError, match=name.removeprefix("TUTOR_").lower()):
        Settings(_env_file=None)


def test_factory_builds_groq_for_both_roles(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUTOR_LLM_BACKEND", "groq")
    monkeypatch.setenv("TUTOR_LIVE_LLM_BACKEND", "groq")
    monkeypatch.setenv("GROQ_API_KEY", KEY)
    settings = Settings(_env_file=None)
    assert isinstance(create_llm(settings), GroqClient)
    assert isinstance(create_live_llm(settings), GroqClient)


def test_factory_without_key_fails_clearly_only_when_groq_is_selected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    create_llm(Settings(_env_file=None))  # default backend: no key needed
    monkeypatch.setenv("TUTOR_LIVE_LLM_BACKEND", "groq")
    with pytest.raises(LLMCallError, match="GROQ_API_KEY"):
        create_live_llm(Settings(_env_file=None))
