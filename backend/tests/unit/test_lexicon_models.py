import json

import pytest
from pydantic import ValidationError

from app.domain.lexicon import (
    FormLink,
    LexiconEntry,
    dumps_entries,
    dumps_forms,
    is_form_key,
    is_lemma_id_for,
    lemma_id_for,
)
from tests.lexicon_builders import noun_entry, verb_entry, word_entry


def test_lemma_id_is_lemma_plus_part_of_speech_suffix() -> None:
    assert lemma_id_for("Hund", "noun") == "Hund_n"
    assert lemma_id_for("haben", "verb") == "haben_v"
    assert lemma_id_for("groß", "adjective") == "groß_adj"
    assert lemma_id_for("guten Tag", "phrase") == "guten-Tag_phr"
    assert lemma_id_for("Bank", "noun", homograph=2) == "Bank_n2"


def test_lemma_id_accepts_a_homograph_number_only() -> None:
    assert is_lemma_id_for("Bank_n2", "Bank", "noun")
    assert not is_lemma_id_for("Bank_v", "Bank", "noun")
    assert not is_lemma_id_for("Bank_nx", "Bank", "noun")


def test_a_noun_entry_is_valid() -> None:
    entry = noun_entry()
    assert (entry.gender, entry.plural, entry.en) == ("m", "Hunde", ("dog",))


def test_entry_is_frozen_and_rejects_unknown_fields() -> None:
    entry = noun_entry()
    with pytest.raises(ValidationError):
        entry.lemma = "Katze"  # type: ignore[misc]
    with pytest.raises(ValidationError):
        LexiconEntry.model_validate({**entry.model_dump(), "colour": "blue"})


def test_lemma_id_must_match_lemma_and_pos() -> None:
    with pytest.raises(ValidationError, match="lemma_id"):
        noun_entry(lemma_id="Katze_n")


@pytest.mark.parametrize("glosses", [[], ["a", "b", "c", "d"]])
def test_one_to_three_glosses(glosses: list[str]) -> None:
    with pytest.raises(ValidationError):
        noun_entry(en=glosses)


def test_a_noun_needs_a_gender() -> None:
    with pytest.raises(ValidationError, match="gender"):
        noun_entry(gender=None)


def test_a_noun_starts_with_a_capital_letter() -> None:
    with pytest.raises(ValidationError, match="capital"):
        noun_entry("hund", lemma_id="hund_n")


def test_a_plural_only_noun_has_no_separate_plural() -> None:
    assert noun_entry("Eltern", "pl_only", None).gender == "pl_only"
    with pytest.raises(ValidationError, match="plural-only"):
        noun_entry("Eltern", "pl_only", "Eltern")


def test_a_proper_noun_may_carry_a_gender_for_its_article() -> None:
    entry = word_entry("Schweiz", "proper_noun", gender="f")
    assert entry.gender == "f"
    assert word_entry("Berlin", "proper_noun").gender is None


def test_gender_and_plural_are_noun_only() -> None:
    with pytest.raises(ValidationError, match="only for nouns"):
        word_entry("schnell", "adjective", gender="m")
    with pytest.raises(ValidationError, match="plural"):
        word_entry("schnell", "adjective", plural="schnelle")


def test_a_verb_needs_auxiliary_and_participle() -> None:
    with pytest.raises(ValidationError, match="perfect_auxiliary"):
        verb_entry(auxiliary=None)
    with pytest.raises(ValidationError, match="participle"):
        verb_entry(participle=None)


def test_a_verb_may_be_separable_and_irregular() -> None:
    entry = verb_entry("aufstehen", "sein", "aufgestanden", separable_prefix="auf", irregular=True)
    assert (entry.separable_prefix, entry.irregular) == ("auf", True)


def test_verb_fields_are_verb_only() -> None:
    with pytest.raises(ValidationError, match="verb-only"):
        word_entry("schnell", "adjective", participle="geschnellt")
    with pytest.raises(ValidationError, match="verb-only"):
        noun_entry(irregular=True)


def test_form_key_is_what_tokenize_gives() -> None:
    assert is_form_key("hund")
    assert is_form_key("strasse")
    assert is_form_key("geht's")
    assert not is_form_key("Hund")
    assert not is_form_key("straße")  # tokenize folds ß to ss
    assert not is_form_key("zwei wörter")
    assert not is_form_key("")


def test_entries_dump_sorted_without_nulls_and_round_trips() -> None:
    entries = {
        e.lemma_id: e for e in (verb_entry(), noun_entry("Äpfel", "m", None, lemma_id="Äpfel_n"))
    }
    text = dumps_entries(entries)
    data = json.loads(text)
    assert list(data) == ["gehen_v", "Äpfel_n"]  # case-insensitive, by code point (umlauts last)
    assert "plural" not in data["Äpfel_n"]
    assert "irregular" not in data["gehen_v"]
    assert "Äpfel" in text  # not escaped
    assert {k: LexiconEntry.model_validate(v) for k, v in data.items()} == entries
    assert text.startswith('{\n  "gehen_v": {\n    "lemma_id"')


def test_forms_dump_sorted_one_line_per_form() -> None:
    forms = {
        "sie": (FormLink(lemma_id="sie_pron", note_en="she"), FormLink(lemma_id="Sie_pron")),
        "ärztin": (FormLink(lemma_id="Ärztin_n"),),
        "abend": (FormLink(lemma_id="Abend_n"),),
    }
    lines = dumps_forms(forms).splitlines()
    assert lines[0] == "{" and lines[-1] == "}"
    assert [line.split(":")[0].strip().strip('"') for line in lines[1:-1]] == [
        "abend",
        "sie",
        "ärztin",
    ]
    assert json.loads("\n".join(lines))["sie"][0] == {"lemma_id": "Sie_pron"}  # sorted by lemma_id


def test_empty_forms_dump_is_valid_json() -> None:
    assert json.loads(dumps_forms({})) == {}
