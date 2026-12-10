"""LLM backend that calls the Claude Code CLI in print mode (``claude -p``).

Uses the Pro-plan login. Each call is a fresh subprocess, so expect about two seconds of overhead.
"""

import asyncio
import contextlib
import json
import logging
import os
import tempfile
import time
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pydantic import ValidationError

from app.adapters.llm.cli_stream import LineStreamRunner, ProcessExitError, stream_subprocess_lines
from app.adapters.llm.json_schema import cli_json_schema
from app.adapters.llm.json_stream import JsonStringFieldExtractor
from app.adapters.llm.prompts import FilePromptLoader
from app.ports.llm import (
    LLMCallError,
    LLMResponseValidationError,
    LLMStreamEvent,
    LLMTimeoutError,
    ResponseT,
)

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 2  # the first call plus one retry with the validation error
MAX_STDERR_CHARS = 300
MAX_VALIDATION_ERROR_CHARS = 2000
# Removed from the child environment so the CLI uses the Pro login, never an API key.
STRIPPED_ENV_VARS = ("ANTHROPIC_API_KEY",)
SYSTEM_PROMPT = (
    "You are a data service. Answer only with data that matches the required JSON schema. "
    "Do not add explanations."
)


@dataclass(frozen=True)
class ProcessResult:
    returncode: int
    stdout: str
    stderr: str


class ProcessRunner(Protocol):
    async def __call__(
        self, argv: Sequence[str], stdin: str, cwd: Path, env: Mapping[str, str]
    ) -> ProcessResult:
        """Run ``argv`` with ``stdin`` as input. Must kill the process if cancelled."""
        ...


async def run_subprocess(
    argv: Sequence[str], stdin: str, cwd: Path, env: Mapping[str, str]
) -> ProcessResult:
    """Default runner: asyncio subprocess, no shell. The caller enforces the timeout (cancel)."""
    process = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=cwd,
        env=dict(env),
    )
    try:
        stdout, stderr = await process.communicate(stdin.encode("utf-8"))
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    return ProcessResult(
        returncode=process.returncode if process.returncode is not None else -1,
        stdout=stdout.decode("utf-8", errors="replace"),
        stderr=stderr.decode("utf-8", errors="replace"),
    )


def format_validation_error(error: ValidationError) -> str:
    """Compact, input-free description of a validation error (safe to log and to re-send)."""
    lines = [
        f"{'.'.join(str(part) for part in item['loc']) or '<root>'}: {item['msg']}"
        for item in error.errors(include_input=False, include_url=False)
    ]
    return "; ".join(lines)[:MAX_VALIDATION_ERROR_CHARS]


def build_retry_prompt(prompt: str, validation_error: str) -> str:
    return (
        f"{prompt}\n\n"
        "Your previous answer did not match the required JSON schema.\n"
        f"Validation error: {validation_error}\n"
        "Answer again and fix this error."
    )


class ClaudeCliLLMClient:
    def __init__(
        self,
        loader: FilePromptLoader,
        *,
        command: str = "claude",
        model: str = "sonnet",
        timeout_s: float = 90.0,
        runner: ProcessRunner = run_subprocess,
        stream_runner: LineStreamRunner = stream_subprocess_lines,
    ) -> None:
        self._loader = loader
        self._command = command
        self._model = model
        self._timeout_s = timeout_s
        self._runner = runner
        self._stream_runner = stream_runner
        # Empty cwd so the CLI finds no project CLAUDE.md; removed when the client is collected.
        self._workdir = tempfile.TemporaryDirectory(prefix="tutor-llm-")
        self._env = {k: v for k, v in os.environ.items() if k not in STRIPPED_ENV_VARS}

    @property
    def workdir(self) -> Path:
        return Path(self._workdir.name)

    async def generate(
        self,
        prompt_id: str,
        variables: Mapping[str, str],
        response_model: type[ResponseT],
    ) -> ResponseT:
        template = self._loader.load(prompt_id)
        base_prompt = prompt = template.render(variables)
        schema = cli_json_schema(response_model)
        started = time.perf_counter()
        attempts = 0
        outcome = "call_error"
        try:
            last_error = ""
            for attempts in range(1, MAX_ATTEMPTS + 1):
                logger.debug("LLM prompt %s attempt %d:\n%s", prompt_id, attempts, prompt)
                stdout = await self._call(prompt, schema)
                try:
                    result = self._parse(stdout, response_model)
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
                "llm_call prompt=%s version=%d model=%s attempts=%d latency_ms=%d outcome=%s",
                prompt_id,
                template.version,
                self._model,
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
        """Stream the answer with ``--output-format stream-json --include-partial-messages``.

        The structured answer arrives as partial JSON of the CLI's structured-output tool call;
        ``stream_field`` text is decoded from it as it comes. A retry after a validation error
        yields no deltas (the first attempt's text was already shown).
        """
        template = self._loader.load(prompt_id)
        base_prompt = prompt = template.render(variables)
        schema = cli_json_schema(response_model)
        started = time.perf_counter()
        first_delta_ms: float | None = None
        attempts = 0
        outcome = "call_error"
        try:
            last_error = ""
            for attempts in range(1, MAX_ATTEMPTS + 1):
                logger.debug("LLM stream prompt %s attempt %d:\n%s", prompt_id, attempts, prompt)
                extractor = JsonStringFieldExtractor(stream_field) if stream_field else None
                envelope: dict[str, object] | None = None
                async for kind, payload in self._stream_events(prompt, schema):
                    if kind == "result":
                        envelope = payload if isinstance(payload, dict) else None
                        continue
                    delta = extractor.feed(str(payload)) if extractor is not None else str(payload)
                    if delta and attempts == 1:
                        if first_delta_ms is None:
                            first_delta_ms = (time.perf_counter() - started) * 1000
                        yield LLMStreamEvent(text_delta=delta)
                try:
                    result = self._parse_envelope_answer(envelope, response_model)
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
                "llm_stream prompt=%s version=%d model=%s attempts=%d first_delta_ms=%s "
                "latency_ms=%d outcome=%s",
                prompt_id,
                template.version,
                self._model,
                attempts,
                f"{first_delta_ms:.0f}" if first_delta_ms is not None else "none",
                (time.perf_counter() - started) * 1000,
                outcome,
            )

    async def _stream_events(self, prompt: str, schema: str) -> AsyncIterator[tuple[str, object]]:
        """Yield ("json", partial JSON text) while the answer streams, then ("result", envelope)."""
        deadline = asyncio.get_running_loop().time() + self._timeout_s
        lines = self._stream_runner(self._stream_argv(schema), prompt, self.workdir, self._env)
        try:
            async with contextlib.aclosing(lines):
                while True:
                    remaining = deadline - asyncio.get_running_loop().time()
                    if remaining <= 0:
                        raise TimeoutError
                    try:
                        line = await asyncio.wait_for(anext(lines), timeout=remaining)
                    except StopAsyncIteration:
                        return
                    event = _parse_envelope(line)
                    if event is None:
                        continue
                    if event.get("type") == "result":
                        if _is_failure(event):
                            raise LLMCallError(_describe_failure(ProcessResult(0, line, ""), event))
                        yield "result", event
                    elif (partial := _partial_json(event)) is not None:
                        yield "json", partial
        except TimeoutError as exc:
            raise LLMTimeoutError(f"LLM call timed out after {self._timeout_s:g} s") from exc
        except ProcessExitError as exc:
            detail = f"exit code {exc.returncode}" + (
                f", stderr: {exc.stderr}" if exc.stderr else ""
            )
            raise LLMCallError(f"LLM call failed: {detail}") from exc
        except OSError as exc:
            raise LLMCallError(f"Cannot run {self._command!r}: {exc}") from exc

    @classmethod
    def _parse_envelope_answer(
        cls, envelope: dict[str, object] | None, response_model: type[ResponseT]
    ) -> ResponseT:
        if envelope is None:
            raise LLMCallError("LLM stream ended without a result event")
        return cls._parse(json.dumps(envelope), response_model)

    def _stream_argv(self, schema: str) -> list[str]:
        argv = self._argv(schema)
        fmt = argv.index("--output-format")
        argv[fmt + 1] = "stream-json"
        return [*argv, "--verbose", "--include-partial-messages"]

    def _argv(self, schema: str) -> list[str]:
        return [
            self._command,
            "-p",
            "--output-format",
            "json",
            "--json-schema",
            schema,
            "--tools",
            "",
            "--strict-mcp-config",
            "--no-session-persistence",
            "--setting-sources",
            "",
            "--system-prompt",
            SYSTEM_PROMPT,
            "--model",
            self._model,
        ]

    async def _call(self, prompt: str, schema: str) -> str:
        try:
            result = await asyncio.wait_for(
                self._runner(self._argv(schema), prompt, self.workdir, self._env),
                timeout=self._timeout_s,
            )
        except TimeoutError as exc:
            raise LLMTimeoutError(f"LLM call timed out after {self._timeout_s:g} s") from exc
        except OSError as exc:
            raise LLMCallError(f"Cannot run {self._command!r}: {exc}") from exc
        logger.debug("LLM raw output:\n%s", result.stdout)
        envelope = _parse_envelope(result.stdout)
        if result.returncode != 0 or envelope is None or _is_failure(envelope):
            raise LLMCallError(_describe_failure(result, envelope))
        return result.stdout

    @staticmethod
    def _parse(stdout: str, response_model: type[ResponseT]) -> ResponseT:
        envelope = _parse_envelope(stdout)
        if envelope is None:  # _call already checked; keeps the type checker honest
            raise LLMCallError("LLM output is not a JSON object")
        structured = envelope.get("structured_output")
        if structured is not None:
            return response_model.model_validate(structured)
        text = envelope.get("result")
        if not isinstance(text, str):
            raise LLMCallError("LLM output has neither structured_output nor a text result")
        return response_model.model_validate_json(text)


def _parse_envelope(stdout: str) -> dict[str, object] | None:
    try:
        envelope = json.loads(stdout)
    except json.JSONDecodeError:
        return None
    return envelope if isinstance(envelope, dict) else None


def _partial_json(event: Mapping[str, object]) -> str | None:
    """Partial JSON of the structured-output tool call in a stream-json ``stream_event``."""
    if event.get("type") != "stream_event":
        return None
    inner = event.get("event")
    if not isinstance(inner, dict) or inner.get("type") != "content_block_delta":
        return None
    delta = inner.get("delta")
    if not isinstance(delta, dict) or delta.get("type") != "input_json_delta":
        return None
    partial = delta.get("partial_json")
    return partial if isinstance(partial, str) else None


def _is_failure(envelope: Mapping[str, object]) -> bool:
    return bool(envelope.get("is_error")) or envelope.get("subtype") != "success"


def _describe_failure(result: ProcessResult, envelope: Mapping[str, object] | None) -> str:
    parts = [f"exit code {result.returncode}"]
    if envelope is None:
        parts.append("stdout is not a JSON object")
    else:
        for key in ("subtype", "terminal_reason", "api_error_status"):
            if envelope.get(key) is not None:
                parts.append(f"{key}={envelope[key]}")
    stderr = result.stderr.strip()[:MAX_STDERR_CHARS]
    if stderr:
        parts.append(f"stderr: {stderr}")
    return "LLM call failed: " + ", ".join(parts)
