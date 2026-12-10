"""Unit tests for the pure drill-answer checker rules (no model, no I/O)."""

import math

import pytest

from app.domain.content import CommonError
from app.domain.drill_check import (
    MAX_DRILL_CANDIDATES,
    DrillCandidates,
    decide_drill_answer,
    drill_candidates,
    is_drill_attempt,
    is_hard_to_hear_pair,
)

NEG_INF = float("-inf")


def _ce(wrong: str, right: str) -> CommonError:
    return CommonError(wrong=wrong, right=right, note_en="note")


# --- drill_candidates -------------------------------------------------------------------


def test_candidates_put_expected_first_then_wrong() -> None:
    result = drill_candidates(["Ich sehe den Hund."], ["Ich sehe der Hund."], [])
    assert result == DrillCandidates(
        expected=("Ich sehe den Hund.",), wrong=("Ich sehe der Hund.",)
    )
    assert result.all == ("Ich sehe den Hund.", "Ich sehe der Hund.")


def test_candidates_add_common_errors_for_an_expected_answer_only() -> None:
    result = drill_candidates(
        ["Ich sehe den Hund."],
        [],
        [
            _ce("Ich sehe einen Hund.", "ich sehe den hund"),
            _ce("Ich kaufe ein Brot.", "Ich kaufe das Brot."),
        ],
    )
    assert result is not None
    assert result.wrong == ("Ich sehe einen Hund.",)


def test_candidates_dedupe_by_normalized_form_and_drop_wrong_equal_to_expected() -> None:
    result = drill_candidates(
        ["Ich sehe den Hund."],
        ["Ich sehe der Hund.", "ich sehe der hund", "Ich sehe den Hund!"],
        [_ce("Ich sehe der Hund", "Ich sehe den Hund")],
    )
    assert result is not None
    assert result.wrong == ("Ich sehe der Hund.",)


def test_candidates_dedupe_expected() -> None:
    result = drill_candidates(["Den Hund.", "den hund"], ["Der Hund."], [])
    assert result is not None
    assert result.expected == ("Den Hund.",)


def test_candidates_are_capped_with_expected_first() -> None:
    wrong = [f"Falsch {i}" for i in range(20)]
    result = drill_candidates(["Richtig eins", "Richtig zwei"], wrong, [])
    assert result is not None
    assert len(result.all) == MAX_DRILL_CANDIDATES
    assert result.expected == ("Richtig eins", "Richtig zwei")
    assert result.wrong[0] == "Falsch 0"


def test_candidates_none_without_expected_or_wrong() -> None:
    assert drill_candidates([], ["Falsch"], []) is None
    assert drill_candidates(["Richtig"], [], []) is None
    assert drill_candidates(["Richtig"], ["richtig!"], []) is None


# --- is_hard_to_hear_pair ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("gute", "guter"),
        ("meine", "meiner"),
        ("neu", "neue"),
        ("Kinder", "Kindern"),
        ("mein", "meine"),
        ("Brüder", "Bruder"),
        ("Äpfel", "Apfel"),
        ("Ich habe meine Tasche.", "Ich habe mein Tasche."),
        ("Ich kenne die Brüder.", "Ich kenne die Bruder."),
        ("Sie hat gute Äpfel.", "Sie hat guter Apfel."),
    ],
)
def test_hard_to_hear_pairs(a: str, b: str) -> None:
    assert is_hard_to_hear_pair(a, b)
    assert is_hard_to_hear_pair(b, a)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("der", "den"),
        ("ein", "einen"),
        ("spielen", "spielt"),
        ("kommt", "kommen"),
        ("Ich sehe den Hund.", "Ich sehe der Hund."),
        ("Ich habe einen Hund.", "Ich habe ein Hund."),
        ("Kind", "Kinder"),
    ],
)
def test_easy_to_hear_pairs(a: str, b: str) -> None:
    assert not is_hard_to_hear_pair(a, b)


def test_one_easy_word_among_hard_ones_makes_the_pair_easy() -> None:
    assert not is_hard_to_hear_pair("Meine Brüder spielen.", "Meiner Bruder spielt.")


def test_identical_or_differently_long_strings_are_not_hard_pairs() -> None:
    assert not is_hard_to_hear_pair("Ich sehe den Hund.", "ich sehe den hund")
    assert not is_hard_to_hear_pair("Ich sehe den Hund.", "Ich sehe den großen Hund.")
    assert not is_hard_to_hear_pair("", "")
    assert not is_hard_to_hear_pair("", "Hund")


# --- decide_drill_answer ----------------------------------------------------------------

CANDS = DrillCandidates(
    expected=("Ich sehe den Hund.",),
    wrong=("Ich sehe der Hund.", "Ich sehe die Hund."),
)


def test_confident_expected_is_correct() -> None:
    verdict = decide_drill_answer(CANDS, [-10.0, -20.0, -25.0], 2.0)
    assert verdict is not None
    assert (verdict.kind, verdict.heard, verdict.target) == (
        "correct",
        "Ich sehe den Hund.",
        "Ich sehe den Hund.",
    )
    assert verdict.margin == pytest.approx(10.0)


def test_margin_exactly_at_threshold_is_confident() -> None:
    right = decide_drill_answer(CANDS, [-10.0, -12.0, -30.0], 2.0)
    wrong = decide_drill_answer(CANDS, [-12.0, -10.0, -30.0], 2.0)
    assert right is not None and right.kind == "correct"
    assert wrong is not None and wrong.kind == "incorrect"


def test_confident_easy_wrong_is_incorrect_with_heard_and_target() -> None:
    verdict = decide_drill_answer(CANDS, [-20.0, -10.0, -15.0], 2.0)
    assert verdict is not None
    assert verdict.kind == "incorrect"
    assert verdict.heard == "Ich sehe der Hund."
    assert verdict.target == "Ich sehe den Hund."
    assert verdict.margin == pytest.approx(-10.0)
    assert not verdict.hard_pair


def test_best_wrong_is_the_highest_scoring_wrong_candidate() -> None:
    verdict = decide_drill_answer(CANDS, [-20.0, -15.0, -10.0], 2.0)
    assert verdict is not None
    assert verdict.heard == "Ich sehe die Hund."


def test_margin_below_threshold_is_unsure_and_heard_is_overall_best() -> None:
    near_right = decide_drill_answer(CANDS, [-10.0, -11.0, -30.0], 2.0)
    near_wrong = decide_drill_answer(CANDS, [-11.0, -10.0, -30.0], 2.0)
    assert near_right is not None and near_wrong is not None
    assert (near_right.kind, near_right.heard) == ("unsure", "Ich sehe den Hund.")
    assert (near_wrong.kind, near_wrong.heard) == ("unsure", "Ich sehe der Hund.")
    assert near_wrong.target == "Ich sehe den Hund."


def test_hard_pair_with_confident_wrong_pick_is_unsure() -> None:
    cands = DrillCandidates(
        expected=("Ich habe meine Tasche.",), wrong=("Ich habe meiner Tasche.",)
    )
    verdict = decide_drill_answer(cands, [-30.0, -10.0], 2.0)
    assert verdict is not None
    assert verdict.kind == "unsure"
    assert verdict.hard_pair
    assert verdict.heard == "Ich habe meiner Tasche."


def test_hard_pair_with_confident_correct_pick_is_still_correct() -> None:
    cands = DrillCandidates(
        expected=("Ich habe meine Tasche.",), wrong=("Ich habe meiner Tasche.",)
    )
    verdict = decide_drill_answer(cands, [-10.0, -30.0], 2.0)
    assert verdict is not None
    assert verdict.kind == "correct"
    assert verdict.hard_pair


def test_infinite_wrong_score_with_finite_expected_is_correct() -> None:
    verdict = decide_drill_answer(CANDS, [-10.0, NEG_INF, NEG_INF], 2.0)
    assert verdict is not None
    assert verdict.kind == "correct"
    assert math.isinf(verdict.margin)


def test_infinite_expected_score_with_finite_wrong_is_incorrect() -> None:
    verdict = decide_drill_answer(CANDS, [NEG_INF, -10.0, NEG_INF], 2.0)
    assert verdict is not None
    assert verdict.kind == "incorrect"


def test_all_scores_unusable_gives_no_verdict() -> None:
    assert decide_drill_answer(CANDS, [NEG_INF, NEG_INF, NEG_INF], 2.0) is None
    assert decide_drill_answer(CANDS, [math.nan, math.nan, NEG_INF], 2.0) is None


def test_likelihood_count_mismatch_raises() -> None:
    with pytest.raises(ValueError, match="likelihood"):
        decide_drill_answer(CANDS, [-1.0, -2.0], 2.0)


def test_several_expected_answers_use_the_best_of_them() -> None:
    cands = DrillCandidates(
        expected=("Ich sehe den Hund.", "Den Hund sehe ich."),
        wrong=("Der Hund sehe ich.",),
    )
    verdict = decide_drill_answer(cands, [-30.0, -10.0, -25.0], 2.0)
    assert verdict is not None
    assert (verdict.kind, verdict.heard) == ("correct", "Den Hund sehe ich.")


# --- is_drill_attempt -------------------------------------------------------------------


def test_transcript_close_to_a_candidate_is_an_attempt() -> None:
    assert is_drill_attempt("Ich sehe der Hund", CANDS)
    assert is_drill_attempt("sehe den hund", CANDS)


def test_unrelated_transcript_is_not_an_attempt() -> None:
    assert not is_drill_attempt("Can you repeat that?", CANDS)
    assert not is_drill_attempt("Hilfe", CANDS)


def test_empty_transcript_is_not_an_attempt() -> None:
    assert not is_drill_attempt("", CANDS)
    assert not is_drill_attempt("  ...  ", CANDS)


def test_attempt_needs_at_least_half_of_the_candidate_tokens() -> None:
    assert is_drill_attempt("Ich sehe", CANDS)  # 2 of 4 tokens
    assert not is_drill_attempt("Ich", CANDS)  # 1 of 4 tokens
