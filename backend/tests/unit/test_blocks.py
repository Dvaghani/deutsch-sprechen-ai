import json
from copy import deepcopy
from typing import Any, get_args

import pytest
from pydantic import TypeAdapter, ValidationError

from app.domain.blocks import (
    BLOCK_CATALOG,
    Block,
    BlockModel,
    CalloutBlock,
    DialogueBlock,
    NounCardBlock,
    block_picture_ids,
    block_type_name,
)

BLOCK = TypeAdapter(Block)
EXAMPLES = {block_type_name(model): example for model, example in BLOCK_CATALOG}


def example(name: str, **changes: Any) -> dict[str, Any]:
    data = deepcopy(EXAMPLES[name])
    data.update(changes)
    return data


def rejects(name: str, match: str, **changes: Any) -> None:
    with pytest.raises(ValidationError, match=match):
        BLOCK.validate_python(example(name, **changes))


# --- catalog ----------------------------------------------------------------------------------


def test_every_block_in_the_union_has_one_catalog_entry() -> None:
    union_members = set(get_args(get_args(Block)[0]))
    assert union_members == {model for model, _ in BLOCK_CATALOG}
    assert len(EXAMPLES) == len(BLOCK_CATALOG) == 12


@pytest.mark.parametrize("model_and_example", BLOCK_CATALOG, ids=lambda pair: pair[0].__name__)
def test_every_example_validates_as_its_own_block(
    model_and_example: tuple[type[BlockModel], dict[str, Any]],
) -> None:
    model, data = model_and_example
    parsed = BLOCK.validate_python(data)
    assert type(parsed) is model
    assert parsed.type == data["type"]
    assert model.model_validate(json.loads(parsed.model_dump_json())) == parsed


@pytest.mark.parametrize("model_and_example", BLOCK_CATALOG, ids=lambda pair: pair[0].__name__)
def test_every_block_has_a_docstring_that_says_when_to_use_it(
    model_and_example: tuple[type[BlockModel], dict[str, Any]],
) -> None:
    doc = model_and_example[0].__doc__ or ""
    assert len(doc) > 60
    assert "use" in doc.lower()


def test_unknown_block_type_is_rejected() -> None:
    with pytest.raises(ValidationError, match="type"):
        BLOCK.validate_python({"type": "hologram"})


def test_missing_block_type_is_rejected() -> None:
    with pytest.raises(ValidationError):
        BLOCK.validate_python({"noun": "Hund"})


@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_unknown_props_are_rejected_on_every_block(name: str) -> None:
    rejects(name, "surprise", surprise=1)


def test_blocks_are_immutable() -> None:
    parsed = CalloutBlock.model_validate(EXAMPLES["callout"])
    with pytest.raises(ValidationError):
        parsed.tone = "tip"  # type: ignore[misc]  # the point of the test: frozen model


# --- picture ids ------------------------------------------------------------------------------


@pytest.mark.parametrize("bad", ["Dog", "red-apple", "red apple", "_dog", "dog_", "dog__x", ""])
def test_picture_id_must_be_lowercase_snake_case(bad: str) -> None:
    rejects("noun_card", "picture", picture=bad)


@pytest.mark.parametrize("good", ["dog", "red_apple", "1st_place_medal"])
def test_picture_id_accepts_snake_case(good: str) -> None:
    assert BLOCK.validate_python(example("noun_card", picture=good))


def test_block_picture_ids_collects_every_reference() -> None:
    assert block_picture_ids(NounCardBlock.model_validate(EXAMPLES["noun_card"])) == ("dog",)
    assert block_picture_ids(BLOCK.validate_python(EXAMPLES["vocab_grid"])) == ("dog", "cat")
    assert block_picture_ids(BLOCK.validate_python(EXAMPLES["picture_scene"])) == ("dog", "house")
    assert block_picture_ids(BLOCK.validate_python(EXAMPLES["dialogue"])) == ("woman", "man")
    assert block_picture_ids(BLOCK.validate_python(EXAMPLES["callout"])) == ()
    assert block_picture_ids(BLOCK.validate_python(example("noun_card", picture=None))) == ()


# --- noun_card --------------------------------------------------------------------------------


def test_noun_must_start_with_a_capital() -> None:
    rejects("noun_card", "capital", noun="hund")


def test_noun_with_umlaut_capital_is_fine() -> None:
    assert BLOCK.validate_python(example("noun_card", noun="Ärztin", article="die"))


def test_noun_card_article_must_be_der_die_or_das() -> None:
    rejects("noun_card", "article", article="ein")


def test_noun_card_without_plural_must_say_so_explicitly() -> None:
    assert BLOCK.validate_python(example("noun_card", plural=None))
    data = example("noun_card")
    del data["plural"]
    with pytest.raises(ValidationError, match="plural"):
        BLOCK.validate_python(data)


# --- article_table ----------------------------------------------------------------------------


def test_article_table_defaults_show_all_columns_and_three_rows() -> None:
    parsed = BLOCK.validate_python({"type": "article_table", "case": "dative"})
    assert parsed.columns == ("masculine", "feminine", "neuter", "plural")  # type: ignore[union-attr]
    assert parsed.rows == ("definite", "indefinite", "negative")  # type: ignore[union-attr]


def test_article_table_rejects_unknown_case_column_or_row() -> None:
    rejects("article_table", "case", case="genitive")
    rejects("article_table", "columns", columns=["masculine", "dual"])
    rejects("article_table", "rows", rows=["definite", "partitive"])


def test_article_table_rejects_empty_or_repeated_selections() -> None:
    rejects("article_table", "columns", columns=[])
    rejects("article_table", "rows", rows=[])
    rejects("article_table", "repeat", columns=["neuter", "neuter"])
    rejects("article_table", "repeat", rows=["definite", "definite"])


def test_article_table_highlight_source_must_differ_from_the_case() -> None:
    rejects(
        "article_table", "differ from case", case="accusative", highlight_changes_from="accusative"
    )
    assert BLOCK.validate_python(example("article_table", highlight_changes_from=None))


# --- transform --------------------------------------------------------------------------------


def test_transform_before_and_after_must_differ() -> None:
    rejects("transform", "must differ", before="Ich sehe den Hund.", after="Ich sehe den Hund.")


def test_transform_label_is_optional() -> None:
    data = example("transform")
    del data["label_en"]
    assert BLOCK.validate_python(data)


# --- word_order -------------------------------------------------------------------------------


def tokens(*pairs: tuple[str, str]) -> list[dict[str, str]]:
    return [{"text": text, "role": role} for text, role in pairs]


def test_word_order_needs_at_least_two_tokens() -> None:
    rejects("word_order", "at least 2", tokens=tokens(("Geh", "verb")), highlight_position=None)


def test_word_order_needs_a_verb_token() -> None:
    rejects(
        "word_order",
        "'verb'",
        tokens=tokens(("Ich", "subject"), ("auf", "verb_part")),
        highlight_position=None,
    )


@pytest.mark.parametrize("position", [0, 5, -1])
def test_word_order_highlight_position_must_be_inside_the_sentence(position: int) -> None:
    rejects("word_order", "outside 1..4", highlight_position=position)


@pytest.mark.parametrize("position", [1, 4, None])
def test_word_order_accepts_first_last_and_no_highlight(position: int | None) -> None:
    assert BLOCK.validate_python(example("word_order", highlight_position=position))


def test_word_order_rejects_an_unknown_role() -> None:
    rejects("word_order", "role", tokens=tokens(("Ich", "subject"), ("gehe", "predicate")))


# --- separable_verb ---------------------------------------------------------------------------


def test_separable_verb_infinitive_must_start_with_the_prefix() -> None:
    rejects("separable_verb", "must start with", prefix="an")


def test_separable_verb_infinitive_must_be_longer_than_the_prefix() -> None:
    rejects("separable_verb", "longer", infinitive="auf", sentence="Ich auf.")


def test_separable_verb_prefix_must_occur_as_a_word_in_the_sentence() -> None:
    rejects("separable_verb", "does not occur", sentence="Ich stehe um sieben Uhr.")
    rejects("separable_verb", "does not occur", sentence="Ich stehe aufrecht.")


def test_separable_verb_prefix_match_ignores_case_and_punctuation() -> None:
    assert BLOCK.validate_python(example("separable_verb", sentence="Steh doch Auf!"))


# --- conjugation_table ------------------------------------------------------------------------


def test_conjugation_forms_need_exactly_the_six_keys() -> None:
    forms = deepcopy(EXAMPLES["conjugation_table"]["forms"])
    del forms["ihr"]
    rejects("conjugation_table", "ihr", forms=forms)
    rejects("conjugation_table", "extra", forms={**forms, "ihr": "sprecht", "extra": "x"})


def test_conjugation_forms_must_not_be_empty() -> None:
    forms = {**EXAMPLES["conjugation_table"]["forms"], "wir": ""}
    rejects("conjugation_table", "wir", forms=forms)


def test_conjugation_highlight_keys_are_checked() -> None:
    rejects("conjugation_table", "highlight", highlight=["er"])
    rejects("conjugation_table", "repeat", highlight=["du", "du"])
    assert BLOCK.validate_python(example("conjugation_table", highlight=[]))


def test_conjugation_tense_is_checked() -> None:
    rejects("conjugation_table", "tense", tense="future")
    assert BLOCK.validate_python(example("conjugation_table", tense="praeteritum"))


# --- dialogue ---------------------------------------------------------------------------------


def line(de: str, **extra: Any) -> dict[str, Any]:
    return {"speaker": "A", "voice": "female", "de": de, "en": "x", **extra}


def test_dialogue_needs_two_to_twelve_lines() -> None:
    rejects("dialogue", "at least 2", lines=[line("Hallo.")])
    rejects("dialogue", "at most 12", lines=[line("Hallo.")] * 13)
    assert BLOCK.validate_python(example("dialogue", lines=[line("Hallo.")] * 12))


def test_dialogue_highlight_must_occur_in_the_line() -> None:
    rejects("dialogue", "not found", lines=[line("Hallo Anna."), line("Hi.", highlight=["Katze"])])


def test_dialogue_highlight_matching_ignores_case_and_punctuation_and_allows_phrases() -> None:
    lines = [line("Hast du einen Hund?", highlight=["EINEN hund", "du"]), line("Ja.")]
    assert BLOCK.validate_python(example("dialogue", lines=lines))


def test_dialogue_highlight_is_not_a_substring_match() -> None:
    rejects(
        "dialogue",
        "not found",
        lines=[line("Ich habe einen Hund."), line("Hi.", highlight=["ein"])],
    )


def test_dialogue_with_umlauts_validates() -> None:
    lines = [line("Möchtest du Käse?", highlight=["Käse"]), line("Ja, gern.")]
    parsed = BLOCK.validate_python(example("dialogue", lines=lines))
    assert isinstance(parsed, DialogueBlock)


# --- vocab_grid and picture_scene -------------------------------------------------------------


def test_vocab_grid_needs_two_to_twenty_four_items() -> None:
    item = {"de": "der Hund", "en": "dog"}
    rejects("vocab_grid", "at least 2", items=[item])
    rejects("vocab_grid", "at most 24", items=[item] * 25)
    assert BLOCK.validate_python(example("vocab_grid", items=[item] * 24))


def test_vocab_grid_items_picture_is_optional() -> None:
    assert BLOCK.validate_python(example("vocab_grid", items=[{"de": "der Hund", "en": "dog"}] * 2))


def test_picture_scene_needs_one_to_eight_pictures() -> None:
    rejects("picture_scene", "at least 1", pictures=[])
    rejects("picture_scene", "at most 8", pictures=[{"picture": "dog"}] * 9)
    assert BLOCK.validate_python(example("picture_scene", pictures=[{"picture": "dog"}] * 8))


def test_picture_scene_picture_is_required() -> None:
    rejects("picture_scene", "picture", pictures=[{"label_de": "der Hund"}])


# --- contrast_pair ----------------------------------------------------------------------------


def test_contrast_pair_wrong_and_right_must_differ() -> None:
    rejects(
        "contrast_pair",
        "must differ",
        wrong={"de": "Ich habe einen Hund."},
        right={"de": "Ich habe einen Hund.", "en": "I have a dog."},
    )


def test_contrast_pair_may_differ_only_in_capitalisation() -> None:
    assert BLOCK.validate_python(
        example(
            "contrast_pair",
            wrong={"de": "ich habe einen hund."},
            right={"de": "Ich habe einen Hund.", "en": "I have a dog."},
        )
    )


def test_contrast_pair_right_needs_english_and_wrong_does_not() -> None:
    rejects("contrast_pair", "en", right={"de": "Ich habe einen Hund."})
    assert BLOCK.validate_python(example("contrast_pair", wrong={"de": "Ich habe ein Hund."}))


# --- clock ------------------------------------------------------------------------------------


@pytest.mark.parametrize("time", ["00:00", "09:05", "14:30", "23:59"])
def test_clock_accepts_valid_times(time: str) -> None:
    assert BLOCK.validate_python(example("clock", time=time))


@pytest.mark.parametrize(
    "time", ["24:00", "12:60", "9:05", "14:3", "1430", "14:30:00", "ab:cd", ""]
)
def test_clock_rejects_invalid_times(time: str) -> None:
    rejects("clock", "time", time=time)


def test_clock_informal_reading_is_optional() -> None:
    data = example("clock")
    del data["informal_de"]
    assert BLOCK.validate_python(data)


# --- callout ----------------------------------------------------------------------------------


@pytest.mark.parametrize("tone", ["tip", "warning", "culture", "memory_trick"])
def test_callout_tones(tone: str) -> None:
    assert BLOCK.validate_python(example("callout", tone=tone))


def test_callout_rejects_an_unknown_tone_and_empty_text() -> None:
    rejects("callout", "tone", tone="joke")
    rejects("callout", "text_en", text_en="")


def test_dialogue_voice_is_required_and_one_of_female_or_male() -> None:
    no_voice = {"speaker": "A", "de": "Hallo.", "en": "x"}
    rejects("dialogue", "voice", lines=[no_voice, line("Hi.")])
    rejects("dialogue", "voice", lines=[line("Hallo."), line("Hi.", voice="robot")])


def test_a_speaker_must_keep_one_voice_within_a_dialogue() -> None:
    rejects("dialogue", "more than one voice", lines=[line("Hallo."), line("Hi.", voice="male")])
    two = [line("Hallo."), line("Hi.", speaker="B", voice="male"), line("Wie geht's?")]
    assert BLOCK.validate_python(example("dialogue", lines=two))
