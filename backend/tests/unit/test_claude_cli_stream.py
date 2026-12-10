"""Streaming ``claude -p --output-format stream-json`` adapter and the line-streaming runner."""

import asyncio
import json
import logging
import sys
from collections.abc import AsyncGenerator, Mapping, Sequence
from pathlib import Path

import pytest
from pydantic import BaseModel

from app.adapters.llm.claude_cli import ClaudeCliLLMClient
from app.adapters.llm.cli_stream import ProcessExitError, stream_subprocess_lines
from app.adapters.llm.prompts import FilePromptLoader
from app.ports.llm import (
    LLMCallError,
    LLMResponseValidationError,
    LLMStreamEvent,
    LLMTimeoutError,
)


class Reply(BaseModel):
    say: str
    n: int


def partial(text: str) -> str:
    return json.dumps(
        {
            "type": "stream_event",
            "event": {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "input_json_delta", "partial_json": text},
            },
        }
    )


def result(structured: object, **overrides: object) -> str:
    event: dict[str, object] = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "structured_output": structured,
    }
    event.update(overrides)
    return json.dumps(event)


INIT = json.dumps({"type": "system", "subtype": "init"})
TEXT_EVENT = json.dumps(
    {
        "type": "stream_event",
        "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "{x"}},
    }
)


class ScriptedLines:
    """Each call yields the next script of lines (or raises its exception) and records argv."""

    def __init__(self, *scripts: Sequence[str] | BaseException, hang: bool = False) -> None:
        self._scripts = list(scripts)
        self._hang = hang
        self.calls: list[tuple[list[str], str]] = []
        self.closed = 0

    async def __call__(
        self, argv: Sequence[str], stdin: str, cwd: Path, env: Mapping[str, str]
    ) -> AsyncGenerator[str]:
        self.calls.append((list(argv), stdin))
        script = self._scripts.pop(0)
        try:
            if isinstance(script, BaseException):
                raise script
            for line in script:
                yield line
            if self._hang:
                await asyncio.sleep(60)
        finally:
            self.closed += 1


@pytest.fixture
def prompts_dir(tmp_path: Path) -> Path:
    (tmp_path / "turn.md").write_text("version: 3\nSay something about {{topic}}.", "utf-8")
    return tmp_path


def make_client(
    prompts_dir: Path, lines: ScriptedLines, timeout_s: float = 5.0
) -> ClaudeCliLLMClient:
    return ClaudeCliLLMClient(
        FilePromptLoader(prompts_dir),
        command="claude-test",
        model="sonnet",
        timeout_s=timeout_s,
        stream_runner=lines,
    )


def collect(client: ClaudeCliLLMClient) -> list[LLMStreamEvent[Reply]]:
    async def run() -> list[LLMStreamEvent[Reply]]:
        return [
            event
            async for event in client.generate_stream(
                "turn", {"topic": "Hunde"}, Reply, stream_field="say"
            )
        ]

    return asyncio.run(run())


def test_say_text_streams_before_the_validated_final_answer(
    prompts_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    lines = ScriptedLines(
        [
            INIT,
            partial('{"say": "Hal'),
            TEXT_EVENT,
            partial("lo! \\u00dcben"),
            partial(' wir.", "n": 2}'),
            result({"say": "Hallo! Üben wir.", "n": 2}),
        ]
    )
    with caplog.at_level(logging.INFO):
        events = collect(make_client(prompts_dir, lines))

    assert [e.text_delta for e in events[:-1]] == ["Hal", "lo! Üben", " wir."]
    assert events[-1].final == Reply(say="Hallo! Üben wir.", n=2)
    argv, stdin = lines.calls[0]
    assert stdin == "Say something about Hunde."
    assert argv[argv.index("--output-format") + 1] == "stream-json"
    assert "--include-partial-messages" in argv
    assert "--verbose" in argv
    assert "outcome=ok" in caplog.text
    assert "Hunde" not in caplog.text  # prompts only at debug level


def test_invalid_answer_is_retried_once_without_streaming_the_retry(prompts_dir: Path) -> None:
    lines = ScriptedLines(
        [partial('{"say": "Eins."}'), result({"say": "Eins."})],
        [partial('{"say": "Zwei.", "n": 1}'), result({"say": "Zwei.", "n": 1})],
    )
    events = collect(make_client(prompts_dir, lines))

    assert [e.text_delta for e in events if e.final is None] == ["Eins."]
    assert events[-1].final == Reply(say="Zwei.", n=1)
    assert "Validation error" in lines.calls[1][1]


def test_second_invalid_answer_raises_validation_error(prompts_dir: Path) -> None:
    lines = ScriptedLines([result({"say": "x"})], [result({"say": "y"})])
    with pytest.raises(LLMResponseValidationError):
        collect(make_client(prompts_dir, lines))


def test_error_result_event_raises_call_error(prompts_dir: Path) -> None:
    lines = ScriptedLines([result(None, subtype="error_during_execution", is_error=True)])
    with pytest.raises(LLMCallError, match="error_during_execution"):
        collect(make_client(prompts_dir, lines))


def test_stream_without_result_event_raises_call_error(prompts_dir: Path) -> None:
    lines = ScriptedLines([partial('{"say": "Hallo')])
    with pytest.raises(LLMCallError, match="without a result"):
        collect(make_client(prompts_dir, lines))


def test_process_failure_raises_call_error_with_stderr(prompts_dir: Path) -> None:
    lines = ScriptedLines(ProcessExitError(1, "Error: not logged in"))
    with pytest.raises(LLMCallError, match="not logged in"):
        collect(make_client(prompts_dir, lines))


def test_missing_command_raises_call_error(prompts_dir: Path) -> None:
    lines = ScriptedLines(FileNotFoundError("claude-test"))
    with pytest.raises(LLMCallError, match="Cannot run"):
        collect(make_client(prompts_dir, lines))


def test_silent_process_times_out_and_is_closed(prompts_dir: Path) -> None:
    lines = ScriptedLines([partial('{"say": "Hal')], hang=True)
    with pytest.raises(LLMTimeoutError):
        collect(make_client(prompts_dir, lines, timeout_s=0.2))
    assert lines.closed == 1


SCRIPT = "import sys\nprint(sys.stdin.read().upper())\nprint()\nprint('zwei')\n"


def test_runner_yields_stdout_lines_of_a_real_process(tmp_path: Path) -> None:
    async def run() -> list[str]:
        argv = [sys.executable, "-I", "-c", SCRIPT]
        return [line async for line in stream_subprocess_lines(argv, "eins", tmp_path, {})]

    assert asyncio.run(run()) == ["EINS", "zwei"]


def test_runner_raises_with_stderr_on_non_zero_exit(tmp_path: Path) -> None:
    script = "import sys\nprint('teil')\nsys.stderr.write('kaputt')\nsys.exit(3)\n"

    async def run() -> list[str]:
        argv = [sys.executable, "-I", "-c", script]
        return [line async for line in stream_subprocess_lines(argv, "", tmp_path, {})]

    with pytest.raises(ProcessExitError) as info:
        asyncio.run(run())
    assert info.value.returncode == 3
    assert info.value.stderr == "kaputt"
