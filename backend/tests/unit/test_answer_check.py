import pytest

from app.domain.answer_check import check_exact_answer

EXPECTED = ["Ich habe einen Hund.", "Ich habe keinen Hund."]


def test_exact_answer_is_correct_and_reports_the_matched_entry() -> None:
    result = check_exact_answer("Ich habe einen Hund.", EXPECTED)
    assert result.correct
    assert result.matched == "Ich habe einen Hund."
    assert result.expected == tuple(EXPECTED)


def test_any_expected_entry_matches() -> None:
    assert check_exact_answer("ich habe keinen hund", EXPECTED).matched == EXPECTED[1]


@pytest.mark.parametrize(
    "answer", ["ICH HABE EINEN HUND", "ich habe einen hund!", "  Ich   habe einen  Hund . "]
)
def test_case_punctuation_and_spacing_are_ignored(answer: str) -> None:
    assert check_exact_answer(answer, EXPECTED).correct


def test_eszett_equals_double_s() -> None:
    assert check_exact_answer("Wir essen Straße", ["Wir essen Strasse"]).correct


def test_umlauts_matter() -> None:
    assert not check_exact_answer("Ich schlafe schon", ["Ich schläfe schon"]).correct
    assert check_exact_answer("Ich schläfe schon", ["Ich schläfe schon"]).correct


def test_decomposed_umlaut_matches_composed() -> None:
    assert check_exact_answer("Schön", ["Schön"]).correct


def test_wrong_answer_is_not_correct() -> None:
    result = check_exact_answer("Ich habe ein Hund.", EXPECTED)
    assert not result.correct
    assert result.matched is None


def test_blank_or_punctuation_only_answer_never_matches() -> None:
    assert not check_exact_answer("?!", ["?!", ""]).correct
    assert not check_exact_answer("", [""]).correct


def test_no_expected_answers_is_never_correct() -> None:
    result = check_exact_answer("Hallo", [])
    assert not result.correct
    assert result.expected == ()
