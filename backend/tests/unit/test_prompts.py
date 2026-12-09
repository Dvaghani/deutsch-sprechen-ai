from pathlib import Path

import pytest

from app.adapters.llm.prompts import FilePromptLoader
from app.domain.prompts import PromptTemplate, parse_prompt, validate_prompt_id
from app.ports.llm import PromptFormatError, PromptNotFoundError


def test_parse_reads_version_and_body() -> None:
    template = parse_prompt("demo", "version: 3\n\nHallo {{name}}\n")
    assert template == PromptTemplate("demo", 3, "Hallo {{name}}")


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Hallo\n",
        "version: 0\nbody",
        "version: -1\nbody",
        "version: x\nbody",
        "Version: 1\nb",
        "version: 1",
        "version: 1\n   \n",
        "\nversion: 1\nbody",
    ],
)
def test_parse_rejects_bad_version_line_or_empty_body(text: str) -> None:
    with pytest.raises(PromptFormatError):
        parse_prompt("demo", text)


def test_parse_accepts_windows_line_endings() -> None:
    assert parse_prompt("demo", "version: 2\r\nbody").version == 2


@pytest.mark.parametrize(
    "prompt_id", ["../secret", "a/b", "", "Upper", "1abc", "a.md", "ä", "a" * 65]
)
def test_unsafe_prompt_ids_are_rejected(prompt_id: str) -> None:
    with pytest.raises(PromptFormatError):
        validate_prompt_id(prompt_id)


def test_render_fills_placeholders_including_umlauts() -> None:
    template = parse_prompt("demo", "version: 1\n{{a}} und {{b}}, {{a}}")
    assert template.render({"a": "Straße", "b": "😀"}) == "Straße und 😀, Straße"


def test_render_fails_on_missing_variable() -> None:
    template = parse_prompt("demo", "version: 1\n{{a}} {{b}}")
    with pytest.raises(PromptFormatError, match=r"missing.*'b'"):
        template.render({"a": "x"})


def test_render_fails_on_unused_variable() -> None:
    template = parse_prompt("demo", "version: 1\n{{a}}")
    with pytest.raises(PromptFormatError, match=r"unused.*'z'"):
        template.render({"a": "x", "z": "y"})


def test_render_does_not_expand_placeholders_inside_values() -> None:
    template = parse_prompt("demo", "version: 1\n{{a}} {{b}}")
    assert template.render({"a": "{{b}}", "b": "B"}) == "{{b}} B"


def test_loader_reads_prompt_file(tmp_path: Path) -> None:
    (tmp_path / "demo.md").write_text("version: 4\nHi {{x}}", encoding="utf-8")
    template = FilePromptLoader(tmp_path).load("demo")
    assert (template.prompt_id, template.version) == ("demo", 4)


def test_loader_raises_not_found_for_missing_file(tmp_path: Path) -> None:
    with pytest.raises(PromptNotFoundError):
        FilePromptLoader(tmp_path).load("nothing")


def test_loader_refuses_path_traversal(tmp_path: Path) -> None:
    (tmp_path.parent / "outside.md").write_text("version: 1\nx", encoding="utf-8")
    with pytest.raises(PromptFormatError):
        FilePromptLoader(tmp_path).load("../outside")


def test_loader_reports_invalid_utf8(tmp_path: Path) -> None:
    (tmp_path / "bad.md").write_bytes(b"version: 1\n\xff\xfe")
    with pytest.raises(PromptFormatError):
        FilePromptLoader(tmp_path).load("bad")


def test_shipped_latency_probe_prompt_is_valid() -> None:
    from app.settings import Settings

    template = FilePromptLoader(Settings(_env_file=None).prompts_dir).load("latency_probe")
    assert template.placeholders == {"noun"}
    assert template.version >= 1
