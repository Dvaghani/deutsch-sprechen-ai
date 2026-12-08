import pytest

from app.domain.text_compare import Op, align_words, normalize_words, word_error_rate


def test_normalize_lowercases_and_strips_punctuation() -> None:
    assert normalize_words("Ich habe, einen Hund!") == ["ich", "habe", "einen", "hund"]


def test_normalize_keeps_umlauts_and_eszett() -> None:
    assert normalize_words("Süße Grüße aus Straße") == ["süße", "grüße", "aus", "straße"]


def test_normalize_composes_decomposed_umlauts() -> None:
    decomposed = "Müller"
    assert normalize_words(decomposed) == ["müller"]
    assert normalize_words(decomposed) == normalize_words("Müller")


def test_normalize_drops_apostrophes_inside_words() -> None:
    assert normalize_words("Wie geht's") == ["wie", "gehts"]
    assert normalize_words(f"geht{chr(0x2019)}s") == ["gehts"]


def test_normalize_empty_and_punctuation_only() -> None:
    assert normalize_words("") == []
    assert normalize_words(f"  ?!... {chr(0x2013)} ") == []


def test_normalize_keeps_digits_and_splits_on_hyphen_and_underscore() -> None:
    assert normalize_words("Zimmer-Nr_5") == ["zimmer", "nr", "5"]


def test_normalize_handles_emoji() -> None:
    assert normalize_words("Hallo 😀 Welt") == ["hallo", "welt"]


def test_identical_sentences_align_as_matches() -> None:
    pairs = align_words(["a", "b"], ["a", "b"])
    assert [p.op for p in pairs] == [Op.MATCH, Op.MATCH]


def test_substitution_pair_carries_both_words_and_indices() -> None:
    pairs = align_words(["ich", "habe", "einen", "hund"], ["ich", "habe", "ein", "hund"])
    sub = next(p for p in pairs if p.op is Op.SUB)
    assert (sub.ref, sub.hyp, sub.ref_index, sub.hyp_index) == ("einen", "ein", 2, 2)


def test_deletion_and_insertion() -> None:
    deleted = align_words(["a", "b", "c"], ["a", "c"])
    assert [p.op for p in deleted] == [Op.MATCH, Op.DEL, Op.MATCH]
    assert deleted[1].ref == "b"
    assert deleted[1].hyp is None
    inserted = align_words(["a", "c"], ["a", "b", "c"])
    assert [p.op for p in inserted] == [Op.MATCH, Op.INS, Op.MATCH]
    assert inserted[1].hyp == "b"
    assert inserted[1].ref_index is None


def test_umlaut_and_plain_vowel_are_different_words() -> None:
    assert [p.op for p in align_words(["schön"], ["schon"])] == [Op.SUB]
    assert word_error_rate(["schön"], ["schon"]) == 1.0


def test_empty_inputs() -> None:
    assert align_words([], []) == []
    assert [p.op for p in align_words([], ["a"])] == [Op.INS]
    assert [p.op for p in align_words(["a"], [])] == [Op.DEL]
    assert word_error_rate([], []) == 0.0
    assert word_error_rate(["a", "b"], []) == 1.0
    assert word_error_rate([], ["a", "b"]) == 2.0


@pytest.mark.parametrize(
    ("ref", "hyp", "expected"),
    [
        ("ich habe einen hund", "ich habe einen hund", 0.0),
        ("ich habe einen hund", "ich habe ein hund", 0.25),
        ("ich habe einen hund", "ich habe hund", 0.25),
        ("ich habe einen hund", "ich habe einen großen hund", 0.25),
        ("a b", "c d e", 1.5),
    ],
)
def test_word_error_rate(ref: str, hyp: str, expected: float) -> None:
    assert word_error_rate(ref.split(), hyp.split()) == pytest.approx(expected)


def test_alignment_covers_every_word_exactly_once() -> None:
    ref = ["er", "kauft", "einen", "kuchen", "für", "die", "party"]
    hyp = ["er", "kauft", "ein", "kuchen", "die", "party", "heute"]
    pairs = align_words(ref, hyp)
    assert [p.ref_index for p in pairs if p.ref_index is not None] == list(range(len(ref)))
    assert [p.hyp_index for p in pairs if p.hyp_index is not None] == list(range(len(hyp)))
