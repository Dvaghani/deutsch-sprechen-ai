import asyncio
import json
import logging
import os
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
from pydantic import BaseModel

from app.adapters.llm.claude_cli import ClaudeCliLLMClient, ProcessResult
from app.adapters.llm.prompts import FilePromptLoader
from app.domain.latency_probe import Article, NounFacts
from app.ports.llm import (
    LLMCallError,
    LLMResponseValidationError,
    LLMTimeoutError,
    PromptFormatError,
)
from app.settings import REPO_ROOT

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "llm"


class Word(BaseModel):
    word: str
    gender: str


class Call:
    def __init__(self, argv: Sequence[str], stdin: str, cwd: Path, env: Mapping[str, str]) -> None:
        self.argv = list(argv)
        self.stdin = stdin
        self.cwd = cwd
        self.env = dict(env)


class ScriptedRunner:
    """Returns the given results in order and records every call."""

    def __init__(self, *results: ProcessResult) -> None:
        self._results = list(results)
        self.calls: list[Call] = []

    async def __call__(
        self, argv: Sequence[str], stdin: str, cwd: Path, env: Mapping[str, str]
    ) -> ProcessResult:
        self.calls.append(Call(argv, stdin, cwd, env))
        return self._results.pop(0)


def fixture_stdout(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def ok(stdout: str) -> ProcessResult:
    return ProcessResult(0, stdout, "")


def envelope(**overrides: object) -> str:
    base = json.loads(fixture_stdout("success.json"))
    base.update(overrides)
    return json.dumps(base)


@pytest.fixture
def prompts_dir(tmp_path: Path) -> Path:
    (tmp_path / "word.md").write_text("version: 7\nGender of {{word}}?", encoding="utf-8")
    return tmp_path


def make_client(
    prompts_dir: Path, runner: ScriptedRunner | object, timeout_s: float = 5.0
) -> ClaudeCliLLMClient:
    return ClaudeCliLLMClient(
        FilePromptLoader(prompts_dir),
        command="claude-test",
        model="haiku",
        timeout_s=timeout_s,
        runner=runner,  # type: ignore[arg-type]  # test doubles implement the callable protocol
    )


def generate(client: ClaudeCliLLMClient, word: str = "Hund") -> Word:
    return asyncio.run(client.generate("word", {"word": word}, Word))


def test_success_returns_validated_instance_and_logs_info(
    prompts_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    runner = ScriptedRunner(ok(fixture_stdout("success.json")))
    with caplog.at_level(logging.INFO):
        result = generate(make_client(prompts_dir, runner))
    assert result == Word(word="Hund", gender="m")
    assert runner.calls[0].stdin == "Gender of Hund?"
    messages = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
    assert len(messages) == 1
    assert "prompt=word version=7 model=haiku attempts=1" in messages[0]
    assert "outcome=ok" in messages[0]
    assert "Gender of Hund" not in caplog.text


def test_prompt_only_logged_at_debug(prompts_dir: Path, caplog: pytest.LogCaptureFixture) -> None:
    runner = ScriptedRunner(ok(fixture_stdout("success.json")))
    with caplog.at_level(logging.DEBUG):
        generate(make_client(prompts_dir, runner))
    assert "Gender of Hund" in caplog.text


def test_falls_back_to_result_text_when_structured_output_missing(prompts_dir: Path) -> None:
    stdout = envelope(structured_output=None, result='{"word": "Katze", "gender": "f"}')
    runner = ScriptedRunner(ok(stdout))
    assert generate(make_client(prompts_dir, runner)) == Word(word="Katze", gender="f")


def test_invalid_answer_is_retried_once_with_the_validation_error(
    prompts_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    bad = envelope(structured_output={"word": "Hund"})
    runner = ScriptedRunner(ok(bad), ok(fixture_stdout("success.json")))
    with caplog.at_level(logging.INFO):
        result = generate(make_client(prompts_dir, runner))
    assert result.gender == "m"
    assert len(runner.calls) == 2
    retry_prompt = runner.calls[1].stdin
    assert retry_prompt.startswith("Gender of Hund?")
    assert "gender: Field required" in retry_prompt
    assert "outcome=validation_retry" in caplog.text
    assert "attempts=2" in caplog.text


def test_retry_prompt_does_not_echo_the_invalid_input(prompts_dir: Path) -> None:
    bad = envelope(structured_output={"word": 5, "gender": "secret-learner-text"})
    runner = ScriptedRunner(ok(bad), ok(fixture_stdout("success.json")))
    generate(make_client(prompts_dir, runner))
    assert "secret-learner-text" not in runner.calls[1].stdin


def test_unparseable_result_text_is_retried(prompts_dir: Path) -> None:
    bad = envelope(structured_output=None, result="not json at all")
    runner = ScriptedRunner(ok(bad), ok(fixture_stdout("success.json")))
    assert generate(make_client(prompts_dir, runner)).word == "Hund"


def test_two_invalid_answers_raise_validation_error(
    prompts_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    bad = envelope(structured_output={"word": "Hund"})
    runner = ScriptedRunner(ok(bad), ok(bad))
    with caplog.at_level(logging.INFO), pytest.raises(LLMResponseValidationError) as info:
        generate(make_client(prompts_dir, runner))
    assert "gender" in info.value.validation_error
    assert len(runner.calls) == 2
    assert "outcome=invalid" in caplog.text


def test_non_zero_exit_raises_call_error_with_reason_and_no_prompt(prompts_dir: Path) -> None:
    result = ProcessResult(
        1, fixture_stdout("error_unknown_model.json"), "[claude-code:unrecognized_model] {}"
    )
    runner = ScriptedRunner(result)
    with pytest.raises(LLMCallError) as info:
        generate(make_client(prompts_dir, runner))
    message = str(info.value)
    assert "exit code 1" in message
    assert "terminal_reason=api_error" in message
    assert "api_error_status=404" in message
    assert "unrecognized_model" in message
    assert "Gender of" not in message
    assert len(runner.calls) == 1


def test_is_error_with_exit_zero_is_a_call_error(prompts_dir: Path) -> None:
    runner = ScriptedRunner(ok(fixture_stdout("error_unknown_model.json")))
    with pytest.raises(LLMCallError):
        generate(make_client(prompts_dir, runner))


def test_garbage_stdout_raises_call_error(prompts_dir: Path) -> None:
    runner = ScriptedRunner(ok("Segmentation fault, probably"))
    with pytest.raises(LLMCallError, match="not a JSON object"):
        generate(make_client(prompts_dir, runner))


@pytest.mark.parametrize("stdout", ["[]", '"text"', ""])
def test_non_object_json_raises_call_error(prompts_dir: Path, stdout: str) -> None:
    with pytest.raises(LLMCallError):
        generate(make_client(prompts_dir, ScriptedRunner(ok(stdout))))


def test_missing_executable_raises_call_error(prompts_dir: Path) -> None:
    async def runner(*_: object) -> ProcessResult:
        raise FileNotFoundError("claude-test")

    with pytest.raises(LLMCallError, match="Cannot run"):
        generate(make_client(prompts_dir, runner))


def test_timeout_raises_and_is_not_retried(
    prompts_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    calls = 0

    async def slow_runner(*_: object) -> ProcessResult:
        nonlocal calls
        calls += 1
        await asyncio.sleep(5)
        return ok("{}")

    with caplog.at_level(logging.INFO), pytest.raises(LLMTimeoutError):
        generate(make_client(prompts_dir, slow_runner, timeout_s=0.05))
    assert calls == 1
    assert "outcome=timeout" in caplog.text


def test_prompt_errors_surface_before_any_process_runs(prompts_dir: Path) -> None:
    runner = ScriptedRunner()
    client = make_client(prompts_dir, runner)
    with pytest.raises(PromptFormatError):
        asyncio.run(client.generate("word", {}, Word))
    assert runner.calls == []


def test_argv_and_environment(prompts_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-secret")
    monkeypatch.setenv("TUTOR_PROBE", "kept")
    runner = ScriptedRunner(ok(fixture_stdout("success.json")))
    client = make_client(prompts_dir, runner)
    generate(client)
    call = runner.calls[0]
    argv = call.argv
    assert argv[:3] == ["claude-test", "-p", "--output-format"]
    assert argv[argv.index("--model") + 1] == "haiku"
    assert json.loads(argv[argv.index("--json-schema") + 1]) == Word.model_json_schema()
    assert argv[argv.index("--tools") + 1] == ""
    assert "--no-session-persistence" in argv
    assert "sk-test-secret" not in " ".join(argv)
    assert "ANTHROPIC_API_KEY" not in call.env
    assert call.env["TUTOR_PROBE"] == "kept"
    assert os.environ["ANTHROPIC_API_KEY"] == "sk-test-secret"
    assert call.cwd == client.workdir
    assert call.cwd.is_dir()
    assert list(call.cwd.iterdir()) == []
    assert REPO_ROOT not in (call.cwd, *call.cwd.parents)


def test_schema_with_nested_definitions_is_passed_through(
    prompts_dir: Path,
) -> None:
    (prompts_dir / "noun.md").write_text("version: 1\nNoun {{noun}}", encoding="utf-8")
    stdout = envelope(structured_output={"noun": "Hund", "article": "der", "plural": "Hunde"})
    runner = ScriptedRunner(ok(stdout))
    client = make_client(prompts_dir, runner)
    facts = asyncio.run(client.generate("noun", {"noun": "Hund"}, NounFacts))
    assert facts.article is Article.DER
    schema = json.loads(runner.calls[0].argv[runner.calls[0].argv.index("--json-schema") + 1])
    assert "$defs" in schema


def test_real_subprocess_runner_kills_process_on_timeout(tmp_path: Path) -> None:
    script = tmp_path / "sleepy.sh"
    script.write_text("#!/bin/sh\nsleep 30\n", encoding="utf-8")
    script.chmod(0o755)
    (tmp_path / "word.md").write_text("version: 1\n{{word}}", encoding="utf-8")
    client = ClaudeCliLLMClient(FilePromptLoader(tmp_path), command=str(script), timeout_s=0.3)
    with pytest.raises(LLMTimeoutError):
        generate(client)
