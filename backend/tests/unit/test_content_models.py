from typing import Any

import pytest
from pydantic import ValidationError

from app.domain.content import CommonError, SkillItemSpec, missing_highlights
from app.domain.schemas import Example, Exercise
from app.domain.text import normalize_answer, tokenize
from tests.content_builders import exercise_data, skill, skill_data


def test_tokenize_ignores_case_punctuation_and_keeps_umlauts() -> None:
    assert tokenize("Ich HABE, äh, einen Käse-Hund!") == ("ich", "habe", "äh", "einen", "käse-hund")


def test_tokenize_normalises_decomposed_umlauts() -> None:
    assert tokenize("Schön") == tokenize("Schön")


def test_normalize_answer_ignores_case_punctuation_and_spacing() -> None:
    assert normalize_answer("  Ich habe  einen Hund. ") == normalize_answer("ich habe einen hund")


@pytest.mark.parametrize(
    ("de", "highlight", "missing"),
    [
        ("Ich habe einen Hund.", ["einen"], ()),
        ("Ich habe einen Hund.", ["EINEN", "Hund"], ()),
        ("Ich habe einen Hund.", ["einen Hund"], ()),
        ("Ich habe einen Hund.", ["Hund einen"], ("Hund einen",)),
        ("Ich habe einen Hund.", ["ein"], ("ein",)),
        ("Ich habe einen Hund.", ["Katze"], ("Katze",)),
        ("Ich habe einen Hund.", ["..."], ("...",)),
        ("Das Maß ist groß.", ["groß"], ()),
    ],
)
def test_missing_highlights(de: str, highlight: list[str], missing: tuple[str, ...]) -> None:
    example = Example(de=de, en="x", highlight=tuple(highlight))
    assert missing_highlights(example) == missing


def test_a_valid_skill_item_parses_and_converts_to_a_skill_item() -> None:
    spec = skill("grammar.b", order=20, prerequisites=["grammar.a"], title="B")
    item = spec.to_skill_item()
    assert (item.skill_id, item.level, item.order, item.title) == ("grammar.b", "A1", 20, "B")
    assert item.prerequisites == ("grammar.a",)


@pytest.mark.parametrize("count", [0, 1, 2, 6])
def test_example_count_outside_three_to_five_is_rejected(count: int) -> None:
    example = {"de": "Der Hund.", "en": "The dog.", "highlight": ["Der"]}
    with pytest.raises(ValidationError):
        SkillItemSpec.model_validate(skill_data(examples=[example] * count))


@pytest.mark.parametrize("count", [3, 4, 5])
def test_three_to_five_examples_are_accepted(count: int) -> None:
    example = {"de": "Der Hund.", "en": "The dog.", "highlight": ["Der"]}
    assert len(skill(examples=[example] * count).examples) == count


def test_highlight_missing_from_the_sentence_names_the_example() -> None:
    good = skill_data()["examples"]
    bad = {"de": "Der Hund.", "en": "The dog.", "highlight": ["Katze"]}
    with pytest.raises(ValidationError, match=r"examples\.1\.highlight"):
        SkillItemSpec.model_validate(skill_data(examples=[good[0], bad, good[2]]))


@pytest.mark.parametrize(
    "overrides",
    [
        {"kind": "idiom"},
        {"level": "C1"},
        {"order": -1},
        {"skill_id": "has space"},
        {"title": ""},
        {"rule_en": ""},
        {"surprise": 1},
        {"prerequisites": ["x", "x"]},
    ],
)
def test_invalid_skill_fields_are_rejected(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        SkillItemSpec.model_validate(skill_data(**overrides))


def test_common_error_where_wrong_equals_right_is_rejected() -> None:
    with pytest.raises(ValidationError):
        CommonError(wrong="Ich habe einen Hund.", right="ich habe einen hund", note_en="x")


def test_optional_fields_default_to_empty() -> None:
    spec = skill()
    assert spec.prerequisites == ()
    assert spec.common_errors == ()


def test_exercise_wrong_answers_default_to_empty() -> None:
    data = exercise_data(1)
    del data["wrong_answers"]
    assert Exercise.model_validate(data).wrong_answers == ()


# --- topic and vocabulary -------------------------------------------------------------------


def vocab_entries(count: int, **overrides: Any) -> list[dict[str, Any]]:
    return [{"de": f"das Wort {n}", "en": f"word {n}", **overrides} for n in range(count)]


def test_topic_is_optional_and_vocab_defaults_to_empty() -> None:
    spec = skill()
    assert spec.topic is None
    assert spec.vocab == ()


def test_topic_and_vocab_with_pictures_parse() -> None:
    spec = skill(
        topic="Familie",
        vocab=[{"de": "die Mutter", "en": "mother", "picture": "woman"}],
    )
    assert spec.topic == "Familie"
    assert spec.vocab[0].picture == "woman"


def test_empty_topic_is_rejected() -> None:
    with pytest.raises(ValidationError):
        skill(topic="")


def test_a_vocabulary_item_needs_ten_vocab_entries() -> None:
    with pytest.raises(ValidationError, match="at least 10 entries, found 9"):
        skill(kind="vocabulary", vocab=vocab_entries(9))
    assert skill(kind="vocabulary", vocab=vocab_entries(10)).kind == "vocabulary"


def test_a_vocabulary_item_without_vocab_is_rejected() -> None:
    with pytest.raises(ValidationError, match="at least 10 entries, found 0"):
        skill(kind="vocabulary")


@pytest.mark.parametrize("kind", ["grammar", "sound", "chunk"])
def test_other_kinds_need_no_vocab(kind: str) -> None:
    assert skill(kind=kind).vocab == ()


@pytest.mark.parametrize("bare", ["Hund", "Käse", "Übung", "Straße"])
def test_a_bare_capitalised_noun_is_rejected_in_a_vocabulary_item(bare: str) -> None:
    entries = vocab_entries(10)
    entries[4] = {"de": bare, "en": "x"}
    with pytest.raises(ValidationError, match=r"vocab\.4\.de.*without its article"):
        skill(kind="vocabulary", vocab=entries)


@pytest.mark.parametrize("fine", ["der Hund", "die Eltern", "guten Tag", "gehen", "Guten Tag"])
def test_articles_phrases_and_lower_case_words_pass_the_noun_rule(fine: str) -> None:
    entries = vocab_entries(10)
    entries[0] = {"de": fine, "en": "x"}
    assert skill(kind="vocabulary", vocab=entries)


def test_the_noun_rule_applies_only_to_vocabulary_items() -> None:
    assert skill(kind="grammar", vocab=[{"de": "Hund", "en": "dog"}]).vocab[0].de == "Hund"


def test_skill_vocab_picture_id_is_checked_for_format() -> None:
    with pytest.raises(ValidationError, match="picture"):
        skill(vocab=[{"de": "der Hund", "en": "dog", "picture": "Dog"}])
