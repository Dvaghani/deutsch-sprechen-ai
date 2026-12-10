"""LLM backend that calls the Google Antigravity CLI in print mode (``agy -p``).

Uses the Antigravity plan login, so Gemini or Claude models run on that plan's quota.
Facts about the installed CLI that shape this adapter (probed, not assumed):

- ``-p``/``--print`` takes the prompt as its value; stdin is not read. The prompt is therefore
  passed as ``--print=<prompt>`` (the ``=`` form also survives prompts that start with ``-``).
- There is no system-prompt flag, so the system prompt is the first block of the user prompt,
  delimited by ``<system>`` tags, followed by the task in ``<task>`` tags.
- ``--output-format json`` prints one object with ``status`` (``SUCCESS`` or ``ERROR``),
  ``response`` (text), ``structured_output`` (the parsed ``--json-schema`` answer) and, on
  failure, ``error`` and ``finished_reason`` (``print_timeout`` when ``--print-timeout`` fires).
- agy is an agent with tools. It runs in an empty temporary directory with ``--sandbox`` and
  ``--disable-slash-commands``; ``--dangerously-skip-permissions`` is never passed, so a tool
  call that needs approval is denied in print mode instead of waiting for it.
"""

import asyncio
import json
import logging
import math
import os
import tempfile
import time
from collections.abc import AsyncIterator, Mapping
from pathlib import Path

from pydantic import ValidationError

from app.adapters.llm.claude_cli import (
    MAX_ATTEMPTS,
    MAX_STDERR_CHARS,
    ProcessResult,
    ProcessRunner,
    build_retry_prompt,
    format_validation_error,
    run_subprocess,
)
from app.adapters.llm.json_schema import cli_json_schema
from app.adapters.llm.prompts import FilePromptLoader
from app.ports.llm import (
    LLMCallError,
    LLMResponseValidationError,
    LLMStreamEvent,
    LLMTimeoutError,
    LLMUnsupportedError,
    ResponseT,
)

logger = logging.getLogger(__name__)

# Removed from the child environment so the CLI uses the plan login, never an API key.
STRIPPED_ENV_VARS = ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY")
# agy enforces --print-timeout itself and reports it cleanly; the outer timeout is a backstop.
OUTER_TIMEOUT_GRACE_S = 10.0
STATUS_SUCCESS = "SUCCESS"
FINISHED_REASON_PRINT_TIMEOUT = "print_timeout"
SYSTEM_PROMPT = (
    "You are a data service. Answer only with data that matches the required JSON schema. "
    "Do not add explanations. Do not use tools."
)


def build_full_prompt(task: str) -> str:
    """Put the system prompt in front of the task; agy has no system-prompt flag."""
    return f"<system>\n{SYSTEM_PROMPT}\n</system>\n\n<task>\n{task}\n</task>"


class AgyCliLLMClient:
    def __init__(
        self,
        loader: FilePromptLoader,
        *,
        command: str = "agy",
        model: str = "gemini-4-neon-low",
        timeout_s: float = 90.0,
        runner: ProcessRunner = run_subprocess,
    ) -> None:
        self._loader = loader
        self._command = command
        self._model = model
        self._timeout_s = timeout_s
        self._runner = runner
        # Empty cwd so the agent finds no project files; removed when the client is collected.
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

    def generate_stream(
        self,
        prompt_id: str,
        variables: Mapping[str, str],
        response_model: type[ResponseT],
        *,
        stream_field: str | None = None,
    ) -> AsyncIterator[LLMStreamEvent[ResponseT]]:
        raise LLMUnsupportedError("AgyCliLLMClient does not support streaming")

    def _argv(self, prompt: str, schema: str) -> list[str]:
        return [
            self._command,
            f"--print={build_full_prompt(prompt)}",
            "--output-format",
            "json",
            "--json-schema",
            schema,
            "--sandbox",
            "--disable-slash-commands",
            "--print-timeout",
            f"{math.ceil(self._timeout_s)}s",
            "--model",
            self._model,
        ]

    async def _call(self, prompt: str, schema: str) -> str:
        try:
            result = await asyncio.wait_for(
                self._runner(self._argv(prompt, schema), "", self.workdir, self._env),
                timeout=self._timeout_s + OUTER_TIMEOUT_GRACE_S,
            )
        except TimeoutError as exc:
            raise LLMTimeoutError(f"LLM call timed out after {self._timeout_s:g} s") from exc
        except OSError as exc:
            raise LLMCallError(f"Cannot run {self._command!r}: {exc}") from exc
        logger.debug("LLM raw output:\n%s", result.stdout)
        envelope = _parse_envelope(result.stdout)
        if (
            envelope is not None
            and envelope.get("finished_reason") == FINISHED_REASON_PRINT_TIMEOUT
        ):
            raise LLMTimeoutError(f"LLM call timed out after {self._timeout_s:g} s")
        if result.returncode != 0 or envelope is None or envelope.get("status") != STATUS_SUCCESS:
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
        text = envelope.get("response")
        if not isinstance(text, str):
            raise LLMCallError("LLM output has neither structured_output nor a text response")
        return response_model.model_validate_json(text)


def _parse_envelope(stdout: str) -> dict[str, object] | None:
    try:
        envelope = json.loads(stdout)
    except json.JSONDecodeError:
        return None
    return envelope if isinstance(envelope, dict) else None


def _describe_failure(result: ProcessResult, envelope: Mapping[str, object] | None) -> str:
    parts = [f"exit code {result.returncode}"]
    if envelope is None:
        parts.append("stdout is not a JSON object")
    else:
        for key in ("status", "finished_reason"):
            if envelope.get(key):
                parts.append(f"{key}={envelope[key]}")
        error = envelope.get("error")
        if isinstance(error, str) and error:
            parts.append(f"error: {error[:MAX_STDERR_CHARS]}")
    stderr = result.stderr.strip()[:MAX_STDERR_CHARS]
    if stderr:
        parts.append(f"stderr: {stderr}")
    return "LLM call failed: " + ", ".join(parts)
