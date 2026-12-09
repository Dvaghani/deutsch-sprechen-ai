import asyncio
import json
import logging
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
from pydantic import BaseModel

from app.adapters.llm.agy_cli import STRIPPED_ENV_VARS, AgyCliLLMClient
from app.adapters.llm.claude_cli import ProcessResult
from app.adapters.llm.prompts import FilePromptLoader
from app.ports.llm import (
    LLMCallError,
    LLMResponseValidationError,
    LLMTimeoutError,
)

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

    @property
    def prompt(self) -> str:
        (arg,) = [a for a in self.argv if a.startswith("--print=")]
        return arg.removeprefix("--print=")

    def value_of(self, flag: str) -> str:
        return self.argv[self.argv.index(flag) + 1]


class ScriptedRunner:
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


def success(**overrides: object) -> str:
    base = json.loads(fixture_stdout("agy_success.json"))
    base.update(overrides)
    return json.dumps(base)


@pytest.fixture
def prompts_dir(tmp_path: Path) -> Path:
    (tmp_path / "word.md").write_text("version: 7\nGender of {{word}}?", encoding="utf-8")
    return tmp_path


def make_client(prompts_dir: Path, runner: object, timeout_s: float = 5.0) -> AgyCliLLMClient:
    return AgyCliLLMClient(
        FilePromptLoader(prompts_dir),
        command="agy-test",
        model="gemini-4-neon-low",
        timeout_s=timeout_s,
        runner=runner,  # type: ignore[arg-type]  # test doubles implement the callable protocol
    )


def generate(client: AgyCliLLMClient) -> Word:
    return asyncio.run(client.generate("word", {"word": "Hund"}, Word))


def test_command_line_is_isolated_and_carries_schema_model_and_timeout(
    prompts_dir: Path,
) -> None:
    runner = ScriptedRunner(ok(fixture_stdout("agy_success.json")))
    client = make_client(prompts_dir, runner)
    assert generate(client) == Word(word="Hund", gender="m")
    call = runner.calls[0]
    assert call.argv[0] == "agy-test"
    assert call.value_of("--output-format") == "json"
    assert json.loads(call.value_of("--json-schema"))["required"] == ["word", "gender"]
    assert call.value_of("--model") == "gemini-4-neon-low"
    assert call.value_of("--print-timeout") == "5s"
    assert "--sandbox" in call.argv
    assert "--disable-slash-commands" in call.argv
    assert "--dangerously-skip-permissions" not in call.argv
    assert call.cwd == client.workdir
    assert call.cwd.is_dir()
    assert list(call.cwd.iterdir()) == []


def test_system_prompt_is_a_delimited_block_before_the_task(prompts_dir: Path) -> None:
    runner = ScriptedRunner(ok(fixture_stdout("agy_success.json")))
    generate(make_client(prompts_dir, runner))
    prompt = runner.calls[0].prompt
    assert prompt.startswith("<system>\n")
    assert prompt.index("</system>") < prompt.index("<task>\nGender of Hund?\n</task>")


def test_fractional_timeout_is_rounded_up_for_print_timeout(prompts_dir: Path) -> None:
    runner = ScriptedRunner(ok(fixture_stdout("agy_success.json")))
    generate(make_client(prompts_dir, runner, timeout_s=2.2))
    assert runner.calls[0].value_of("--print-timeout") == "3s"


def test_api_keys_are_removed_from_the_child_environment(
    prompts_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in STRIPPED_ENV_VARS:
        monkeypatch.setenv(name, "secret")
    runner = ScriptedRunner(ok(fixture_stdout("agy_success.json")))
    generate(make_client(prompts_dir, runner))
    assert not set(STRIPPED_ENV_VARS) & set(runner.calls[0].env)


def test_success_logs_info_without_the_prompt(
    prompts_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    runner = ScriptedRunner(ok(fixture_stdout("agy_success.json")))
    with caplog.at_level(logging.INFO):
        generate(make_client(prompts_dir, runner))
    assert "prompt=word version=7 model=gemini-4-neon-low attempts=1" in caplog.text
    assert "outcome=ok" in caplog.text
    assert "Gender of Hund" not in caplog.text


def test_falls_back_to_response_text_when_structured_output_missing(prompts_dir: Path) -> None:
    stdout = success(structured_output=None, response='{"word": "Katze", "gender": "f"}\n')
    assert generate(make_client(prompts_dir, ScriptedRunner(ok(stdout)))) == Word(
        word="Katze", gender="f"
    )


def test_invalid_answer_is_retried_once_with_the_validation_error(
    prompts_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    bad = success(structured_output={"word": "Hund"})
    runner = ScriptedRunner(ok(bad), ok(fixture_stdout("agy_success.json")))
    with caplog.at_level(logging.INFO):
        result = generate(make_client(prompts_dir, runner))
    assert result.gender == "m"
    assert len(runner.calls) == 2
    assert "gender: Field required" in runner.calls[1].prompt
    assert "outcome=validation_retry" in caplog.text


def test_retry_prompt_does_not_echo_the_invalid_input(prompts_dir: Path) -> None:
    bad = success(structured_output={"word": 5, "gender": "secret-learner-text"})
    runner = ScriptedRunner(ok(bad), ok(fixture_stdout("agy_success.json")))
    generate(make_client(prompts_dir, runner))
    assert "secret-learner-text" not in runner.calls[1].prompt


def test_two_invalid_answers_raise_validation_error(prompts_dir: Path) -> None:
    bad = success(structured_output={"word": "Hund"})
    runner = ScriptedRunner(ok(bad), ok(bad))
    with pytest.raises(LLMResponseValidationError) as info:
        generate(make_client(prompts_dir, runner))
    assert "gender" in info.value.validation_error
    assert len(runner.calls) == 2


def test_non_zero_exit_raises_call_error_with_reason_and_no_prompt(prompts_dir: Path) -> None:
    result = ProcessResult(1, fixture_stdout("agy_error_unknown_model.json"), "boom")
    runner = ScriptedRunner(result)
    with pytest.raises(LLMCallError) as info:
        generate(make_client(prompts_dir, runner))
    message = str(info.value)
    assert "exit code 1" in message
    assert "status=ERROR" in message
    assert "invalid model selection" in message
    assert "stderr: boom" in message
    assert "Gender of" not in message
    assert len(runner.calls) == 1


def test_error_status_with_exit_zero_is_a_call_error(prompts_dir: Path) -> None:
    runner = ScriptedRunner(ok(fixture_stdout("agy_error_unknown_model.json")))
    with pytest.raises(LLMCallError):
        generate(make_client(prompts_dir, runner))


@pytest.mark.parametrize("stdout", ["Segmentation fault", "[]", '"text"', ""])
def test_garbage_stdout_raises_call_error(prompts_dir: Path, stdout: str) -> None:
    with pytest.raises(LLMCallError):
        generate(make_client(prompts_dir, ScriptedRunner(ok(stdout))))


def test_missing_executable_raises_call_error(prompts_dir: Path) -> None:
    async def runner(*_: object) -> ProcessResult:
        raise FileNotFoundError("agy-test")

    with pytest.raises(LLMCallError, match="Cannot run"):
        generate(make_client(prompts_dir, runner))


def test_agy_print_timeout_raises_timeout_error_and_is_not_retried(prompts_dir: Path) -> None:
    result = ProcessResult(3, fixture_stdout("agy_error_print_timeout.json"), "")
    runner = ScriptedRunner(result)
    with pytest.raises(LLMTimeoutError):
        generate(make_client(prompts_dir, runner))
    assert len(runner.calls) == 1


def test_hung_process_raises_timeout_error_and_is_not_retried(
    prompts_dir: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr("app.adapters.llm.agy_cli.OUTER_TIMEOUT_GRACE_S", 0.0)
    calls = 0

    async def runner(*_: object) -> ProcessResult:
        nonlocal calls
        calls += 1
        await asyncio.sleep(10)
        raise AssertionError("unreachable")

    with caplog.at_level(logging.INFO), pytest.raises(LLMTimeoutError):
        generate(make_client(prompts_dir, runner, timeout_s=0.05))
    assert calls == 1
    assert "outcome=timeout" in caplog.text
