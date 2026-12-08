from app.domain.language_check import edit_distance, is_near, is_non_german, reference_share
from app.domain.text_compare import normalize_words

REFERENCE = normalize_words("Ich habe ein Hund zu Hause.")


def test_edit_distance_counts_single_character_changes() -> None:
    assert edit_distance("hund", "hund") == 0
    assert edit_distance("hund", "hunde") == 1
    assert edit_distance("", "abc") == 3
    assert edit_distance("kitten", "sitting") == 3


def test_exact_german_transcript_is_not_flagged() -> None:
    assert not is_non_german(REFERENCE, normalize_words("Ich habe ein Hund zu Hause"))


def test_learner_error_corrected_by_the_model_is_not_flagged() -> None:
    assert not is_non_german(REFERENCE, normalize_words("Ich habe einen Hund zu Hause."))


def test_english_translation_is_flagged() -> None:
    assert is_non_german(REFERENCE, normalize_words("I have a dog at home."))


def test_spanish_transcript_is_flagged() -> None:
    assert is_non_german(REFERENCE, normalize_words("Tengo un perro en casa"))


def test_empty_transcript_is_not_flagged_as_another_language() -> None:
    assert not is_non_german(REFERENCE, [])
    assert reference_share(REFERENCE, []) == 1.0


def test_umlaut_words_are_compared_as_unicode() -> None:
    reference = normalize_words("Wir kaufen drei Äpfel")
    assert not is_non_german(reference, normalize_words("Wir kaufen drei Apfel"))


def test_short_foreign_words_do_not_match_short_german_words() -> None:
    assert not is_near("i", "ich")
    assert not is_near("a", "ein")
    assert is_near("hunde", "hund")
    assert is_near("kinder", "kindern")
