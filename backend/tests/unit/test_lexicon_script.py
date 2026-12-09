import json
import sys
from pathlib import Path

import pytest

from app.adapters.content.lexicon_files import ENTRIES_FILENAME, LEXICON_DIRNAME, write_lexicon
from tests.content_builders import bundle_data
from tests.lexicon_builders import lexicon_of, noun_entry
from tests.unit.test_lexicon_files import write_content

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from lexicon import main


def two_lessons(root: Path) -> None:
    write_content(root)
    vocab = [
        {"de": "der Zebra", "en": "zebra"},
        *({"de": f"das Wort {n}", "en": "x"} for n in range(19)),
    ]
    (root / "lessons" / "L2.json").write_text(
        json.dumps(bundle_data("L2", vocab=vocab)), encoding="utf-8"
    )


def run(root: Path, *args: str) -> int:
    return main(["--content-dir", str(root), *args])


def test_a_mode_is_required(tmp_path: Path) -> None:
    two_lessons(tmp_path)
    with pytest.raises(SystemExit):
        run(tmp_path)


def test_missing_lists_forms_with_counts_lessons_and_an_example(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    two_lessons(tmp_path)
    assert run(tmp_path, "--missing") == 0
    records = {r["form"]: r for r in json.loads(capsys.readouterr().out)}
    assert records["hund"]["lessons"] == ["L1", "L2"] or records["hund"]["lessons"] == ["L1"]
    assert records["zebra"]["lessons"] == ["L2"] and records["zebra"]["example"] == "der Zebra"
    assert "ein" not in records  # only in wrong_answers
    assert "0" not in records


def test_missing_can_be_split_by_lesson(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    two_lessons(tmp_path)
    run(tmp_path, "--missing", "--lesson", "L2")
    forms = {r["form"] for r in json.loads(capsys.readouterr().out)}
    assert "zebra" in forms
    run(tmp_path, "--missing", "--lesson", "L1")
    assert "zebra" not in {r["form"] for r in json.loads(capsys.readouterr().out)}


def test_missing_as_tsv(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    two_lessons(tmp_path)
    run(tmp_path, "--missing", "--output", "tsv", "--lesson", "L2")
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "form\tcount\tlessons\texample"
    assert "zebra\t1\tL2\tder Zebra" in lines


def test_covered_forms_are_not_listed_and_stats_show_coverage(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    two_lessons(tmp_path)
    write_lexicon(
        tmp_path, lexicon_of([noun_entry("Zebra", "m", "Zebras")], {"zebra": ["Zebra_n"]})
    )
    assert run(tmp_path, "--missing", "--stats", "--lesson", "L2") == 0
    out = capsys.readouterr().out
    assert "required:" in out and "remaining:" in out
    stats_part = out.split("[")[0]
    assert "L2" in stats_part and "L1" not in stats_part  # --lesson limits the table
    assert '"form": "zebra"' not in out


def test_an_unknown_lesson_is_a_usage_error(tmp_path: Path) -> None:
    two_lessons(tmp_path)
    with pytest.raises(SystemExit):
        run(tmp_path, "--missing", "--lesson", "L9")


def test_broken_lexicon_files_stop_the_script(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    two_lessons(tmp_path)
    (tmp_path / LEXICON_DIRNAME).mkdir()
    (tmp_path / LEXICON_DIRNAME / ENTRIES_FILENAME).write_text("{oops", encoding="utf-8")
    assert run(tmp_path, "--stats") == 1
    assert "entries.json" in capsys.readouterr().err


def test_format_rewrites_the_files_canonically(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    two_lessons(tmp_path)
    write_lexicon(tmp_path, lexicon_of([noun_entry()]))
    path = tmp_path / LEXICON_DIRNAME / ENTRIES_FILENAME
    canonical = path.read_text(encoding="utf-8")
    path.write_text(json.dumps(json.loads(canonical)), encoding="utf-8")
    assert run(tmp_path, "--format") == 0
    assert path.read_text(encoding="utf-8") == canonical
    assert "rewrote 1 entries" in capsys.readouterr().out


def test_format_without_a_lexicon_folder_fails(tmp_path: Path) -> None:
    two_lessons(tmp_path)
    assert run(tmp_path, "--format") == 1
