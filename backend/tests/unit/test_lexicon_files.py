import json
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import Engine

from app.adapters.content.files import read_content_dir
from app.adapters.content.lexicon_files import (
    ENTRIES_FILENAME,
    FORMS_FILENAME,
    LEXICON_DIRNAME,
    read_lexicon,
    read_lexicon_texts,
    write_lexicon,
)
from app.adapters.content.loader import load_content
from app.domain.lexicon import FormLink, Lexicon, dumps_entries, dumps_forms
from app.settings import REPO_ROOT
from tests.content_builders import bundle_data, skill_data, write_test_manifest
from tests.lexicon_builders import lexicon_of, noun_entry, verb_entry


def write_files(root: Path, entries: object, forms: object) -> None:
    directory = root / LEXICON_DIRNAME
    directory.mkdir(parents=True, exist_ok=True)
    (directory / ENTRIES_FILENAME).write_text(json.dumps(entries), encoding="utf-8")
    (directory / FORMS_FILENAME).write_text(json.dumps(forms), encoding="utf-8")


def entry_data(**overrides: Any) -> dict[str, Any]:
    return {**noun_entry().model_dump(mode="json", exclude_none=True), **overrides}


def messages(root: Path) -> list[str]:
    return [str(issue) for issue in read_lexicon(root)[1]]


def test_a_folder_without_lexicon_has_none_and_no_issue(tmp_path: Path) -> None:
    assert read_lexicon(tmp_path) == (None, [])


def test_a_valid_lexicon_reads_back(tmp_path: Path) -> None:
    write_files(
        tmp_path,
        {"Hund_n": entry_data()},
        {
            "hund": [{"lemma_id": "Hund_n"}],
            "hunde": [{"lemma_id": "Hund_n", "note_en": "plural of Hund"}],
        },
    )
    lexicon, issues = read_lexicon(tmp_path)
    assert issues == [] and lexicon is not None
    assert lexicon.entries["Hund_n"].plural == "Hunde"
    assert lexicon.forms["hunde"] == (FormLink(lemma_id="Hund_n", note_en="plural of Hund"),)


def test_a_missing_file_is_an_error(tmp_path: Path) -> None:
    (tmp_path / LEXICON_DIRNAME).mkdir()
    assert read_lexicon(tmp_path)[0] is None
    assert len([m for m in messages(tmp_path) if "file is missing" in m]) == 2


def test_broken_json_and_wrong_top_level_are_errors(tmp_path: Path) -> None:
    directory = tmp_path / LEXICON_DIRNAME
    directory.mkdir()
    (directory / ENTRIES_FILENAME).write_text("{oops", encoding="utf-8")
    (directory / FORMS_FILENAME).write_text("[]", encoding="utf-8")
    found = messages(tmp_path)
    assert any("entries.json" in m and "cannot parse" in m for m in found)
    assert any("forms.json" in m and "JSON object" in m for m in found)


def test_non_utf8_is_an_error(tmp_path: Path) -> None:
    directory = tmp_path / LEXICON_DIRNAME
    directory.mkdir()
    (directory / ENTRIES_FILENAME).write_bytes(b"\xff\xfe")
    (directory / FORMS_FILENAME).write_text("{}", encoding="utf-8")
    assert any("not valid UTF-8" in m for m in messages(tmp_path))


def test_an_invalid_entry_is_reported_with_its_key_and_field(tmp_path: Path) -> None:
    broken = entry_data(lemma_id="Katze_n", lemma="Katze", gender=None)
    write_files(tmp_path, {"Hund_n": entry_data(en=[]), "Katze_n": broken}, {})
    found = messages(tmp_path)
    assert any("entries.json: Hund_n.en" in m for m in found)
    assert any("entries.json: Katze_n" in m and "needs a gender" in m for m in found)


def test_an_entry_key_must_equal_its_lemma_id(tmp_path: Path) -> None:
    write_files(tmp_path, {"Katze_n": entry_data()}, {})
    lexicon, issues = read_lexicon(tmp_path)
    assert any("must equal lemma_id 'Hund_n'" in str(i) for i in issues)
    assert lexicon is not None and lexicon.entries == {}


def test_an_unknown_entry_field_is_an_error(tmp_path: Path) -> None:
    write_files(tmp_path, {"Hund_n": entry_data(colour="brown")}, {})
    assert any("Hund_n.colour" in m for m in messages(tmp_path))


def test_a_form_key_must_be_a_normalised_single_word(tmp_path: Path) -> None:
    write_files(
        tmp_path,
        {},
        {
            "Hund": [{"lemma_id": "Hund_n"}],
            "zwei wörter": [{"lemma_id": "x"}],
            "straße": [{"lemma_id": "x"}],
        },
    )
    found = messages(tmp_path)
    assert len([m for m in found if "one lower-case word" in m]) == 3


def test_a_form_needs_valid_links(tmp_path: Path) -> None:
    write_files(tmp_path, {}, {"hund": [], "katze": [{"note_en": "x"}], "haus": "Haus_n"})
    found = messages(tmp_path)
    assert any("forms.json: hund" in m and "at least one link" in m for m in found)
    assert any("forms.json: katze.0.lemma_id" in m for m in found)
    assert any("forms.json: haus" in m for m in found)


def test_write_is_canonical_and_stable(tmp_path: Path) -> None:
    lexicon = lexicon_of([verb_entry(), noun_entry()], {"hund": ["Hund_n"], "gehen": ["gehen_v"]})
    write_lexicon(tmp_path, lexicon)
    entries_text, forms_text = read_lexicon_texts(tmp_path)
    assert entries_text == dumps_entries(lexicon.entries)
    assert forms_text == dumps_forms(lexicon.forms)
    again, issues = read_lexicon(tmp_path)
    assert issues == [] and again == lexicon
    write_lexicon(tmp_path, again or Lexicon({}, {}))
    assert read_lexicon_texts(tmp_path) == (entries_text, forms_text)


def test_umlauts_are_written_as_utf8(tmp_path: Path) -> None:
    write_lexicon(
        tmp_path,
        lexicon_of([noun_entry("Äpfel", "m", None, lemma_id="Äpfel_n")], {"äpfel": ["Äpfel_n"]}),
    )
    assert "Äpfel" in (tmp_path / LEXICON_DIRNAME / ENTRIES_FILENAME).read_text(encoding="utf-8")


def test_no_texts_when_the_files_are_missing(tmp_path: Path) -> None:
    assert read_lexicon_texts(tmp_path) == (None, None)


# --- through the content reader ------------------------------------------------------------


def write_content(root: Path) -> None:
    write_test_manifest(root)
    (root / "skills").mkdir()
    (root / "skills" / "grammar.a.yaml").write_text(
        yaml.safe_dump(skill_data(), allow_unicode=True), encoding="utf-8"
    )
    (root / "lessons").mkdir()
    (root / "lessons" / "L1.json").write_text(json.dumps(bundle_data("L1")), encoding="utf-8")


def test_content_without_a_lexicon_folder_validates(tmp_path: Path) -> None:
    write_content(tmp_path)
    assert read_content_dir(tmp_path).issues == ()


def test_an_incomplete_lexicon_fails_the_default_read_but_not_the_tolerant_one(
    tmp_path: Path,
) -> None:
    write_content(tmp_path)
    write_lexicon(tmp_path, lexicon_of([noun_entry()]))
    strict = read_content_dir(tmp_path)
    assert any("words without a lexicon form" in str(i) for i in strict.errors)
    assert read_content_dir(tmp_path, require_lexicon=False).errors == ()


def test_lexicon_parse_errors_always_fail_the_read(tmp_path: Path) -> None:
    write_content(tmp_path)
    write_files(tmp_path, {"Hund_n": entry_data(en=[])}, {})
    assert any(
        "entries.json" in str(i) for i in read_content_dir(tmp_path, require_lexicon=False).errors
    )


# --- the real lexicon ----------------------------------------------------------------------


def test_the_real_lexicon_parses_and_links_resolve() -> None:
    lexicon, issues = read_lexicon(REPO_ROOT / "content")
    assert issues == [] and lexicon is not None
    assert lexicon.entries and lexicon.forms
    unknown = {link.lemma_id for links in lexicon.forms.values() for link in links} - set(
        lexicon.entries
    )
    assert unknown == set()


def test_the_real_lexicon_files_are_in_canonical_format() -> None:
    lexicon, _ = read_lexicon(REPO_ROOT / "content")
    assert lexicon is not None
    assert read_lexicon_texts(REPO_ROOT / "content") == (
        dumps_entries(lexicon.entries),
        dumps_forms(lexicon.forms),
    ), "run: make lexicon-forms ARGS=--format"


def test_loading_into_the_database_does_not_wait_for_a_complete_lexicon(
    tmp_path: Path, migrated_engine: Engine
) -> None:
    write_content(tmp_path)
    write_lexicon(tmp_path, lexicon_of([noun_entry()]))
    report, result = load_content(tmp_path, migrated_engine)
    assert report.ok and result.changed
