from datetime import date

import pytest

from app.domain.patterns import (
    RESOLVE_STREAK_SESSIONS,
    apply_session_result,
    default_description,
    derive_pattern_id,
    derive_status,
    pattern_id_for,
    plain_label,
    record_error,
)
from app.domain.schemas import ErrorRecord, Pattern

D1 = date(2026, 12, 1)
D2 = date(2026, 12, 5)


def error(**overrides: object) -> ErrorRecord:
    base: dict[str, object] = {
        "error_id": "err-1",
        "session_id": "s-1",
        "source": "speech",
        "learner_said": "Ich habe ein Hund.",
        "correct": "Ich habe einen Hund.",
        "category": "grammar",
        "subtype": "case.accusative.article",
        "severity": "meaning_ok",
    }
    base.update(overrides)
    return ErrorRecord.model_validate(base)


def pattern(**overrides: object) -> Pattern:
    base: dict[str, object] = {
        "pattern_id": "pat-grammar-case-accusative-article",
        "description": "d",
        "count": 3,
        "first_seen": D1,
        "last_seen": D1,
    }
    base.update(overrides)
    return Pattern.model_validate(base)


def test_derived_id_uses_category_subtype_and_rule() -> None:
    assert (
        derive_pattern_id("grammar", "case.accusative.article", "grammar.accusative.articles")
        == "pat-grammar-case-accusative-article-grammar-accusative-articles"
    )


def test_derived_id_without_rule_has_no_trailing_part() -> None:
    assert derive_pattern_id("word_order", "verb_second", None) == "pat-word-order-verb-second"


def test_derived_id_is_stable_and_safe_for_odd_input() -> None:
    first = derive_pattern_id("grammar", "Käse!! über", None)
    assert first == derive_pattern_id("grammar", "Käse!! über", None)
    assert first == "pat-grammar-k-se-ber"


def test_explicit_pattern_id_wins_over_derivation() -> None:
    assert pattern_id_for(error(pattern_id="pat-akk-masc")) == "pat-akk-masc"
    assert pattern_id_for(error()) == "pat-grammar-case-accusative-article"


def test_first_error_creates_an_active_pattern() -> None:
    created = record_error(None, error(rule_id="grammar.accusative.articles"), D2)
    assert created.count == 1
    assert created.first_seen == created.last_seen == D2
    assert created.status == "active"
    assert created.correct_streak_sessions == 0
    assert created.seen_in_free_talk is False
    assert created.rule_id == "grammar.accusative.articles"
    assert created.category == "grammar"
    assert created.description == default_description(error())


def test_caller_description_is_used_on_creation() -> None:
    created = record_error(None, error(), D2, description="Uses ein instead of einen")
    assert created.description == "Uses ein instead of einen"


def test_recording_into_a_pattern_counts_and_resets_progress() -> None:
    improving = pattern(correct_streak_sessions=2, seen_in_free_talk=True, status="improving")
    updated = record_error(improving, error(), D2)
    assert updated.count == 4
    assert updated.last_seen == D2
    assert updated.first_seen == D1
    assert updated.correct_streak_sessions == 0
    assert updated.seen_in_free_talk is False
    assert updated.status == "active"


def test_resolved_pattern_becomes_active_again_on_recurrence() -> None:
    resolved = pattern(correct_streak_sessions=3, seen_in_free_talk=True, status="resolved")
    updated = record_error(resolved, error(), D2)
    assert updated.status == "active"
    assert updated.correct_streak_sessions == 0


def test_recording_into_the_wrong_pattern_is_rejected() -> None:
    with pytest.raises(ValueError, match="belongs to"):
        record_error(pattern(pattern_id="pat-other"), error(), D2)


def test_correct_session_adds_one_to_streak() -> None:
    updated = apply_session_result(pattern(), "s-2", {"drill": 2}, had_error=False)
    assert updated.correct_streak_sessions == 1
    assert updated.status == "improving"
    assert updated.seen_in_free_talk is False


def test_same_session_is_counted_only_once() -> None:
    once = apply_session_result(pattern(), "s-2", {"drill": 1}, had_error=False)
    twice = apply_session_result(once, "s-2", {"drill": 5, "free_talk": 1}, had_error=False)
    assert twice == once


def test_session_with_an_error_does_not_count_even_with_correct_uses() -> None:
    start = pattern(correct_streak_sessions=1, status="improving")
    updated = apply_session_result(start, "s-2", {"drill": 3, "free_talk": 1}, had_error=True)
    assert updated == start


def test_error_then_session_close_leaves_streak_at_zero() -> None:
    mid = pattern(correct_streak_sessions=2, seen_in_free_talk=True, status="improving")
    after_error = record_error(mid, error(), D2)
    closed = apply_session_result(after_error, "s-9", {"drill": 2}, had_error=True)
    assert closed.correct_streak_sessions == 0
    assert closed.status == "active"


def test_session_without_use_changes_nothing() -> None:
    start = pattern(correct_streak_sessions=1, status="improving")
    assert apply_session_result(start, "s-2", {}, had_error=False) == start
    assert apply_session_result(start, "s-2", {"drill": 0}, had_error=False) == start


def test_free_talk_use_sets_the_flag() -> None:
    updated = apply_session_result(pattern(), "s-2", {"free_talk": 1}, had_error=False)
    assert updated.seen_in_free_talk is True


def test_pattern_resolves_after_three_correct_sessions_including_free_talk() -> None:
    current = pattern()
    current = apply_session_result(current, "s-2", {"drill": 1}, had_error=False)
    current = apply_session_result(current, "s-3", {"free_talk": 1}, had_error=False)
    assert current.status == "improving"
    current = apply_session_result(current, "s-4", {"drill": 1}, had_error=False)
    assert current.correct_streak_sessions == RESOLVE_STREAK_SESSIONS
    assert current.status == "resolved"


def test_three_drill_only_sessions_do_not_resolve() -> None:
    current = pattern()
    for n in range(2, 7):
        current = apply_session_result(current, f"s-{n}", {"drill": 4}, had_error=False)
    assert current.correct_streak_sessions == 5
    assert current.status == "improving"


def test_free_talk_before_an_error_does_not_count_after_the_error() -> None:
    current = apply_session_result(pattern(), "s-2", {"free_talk": 1}, had_error=False)
    current = record_error(current, error(), D2)
    for n in (3, 4, 5):
        current = apply_session_result(current, f"s-{n}", {"drill": 1}, had_error=False)
    assert current.status == "improving"


@pytest.mark.parametrize(
    ("streak", "free_talk", "status"),
    [
        (0, False, "active"),
        (0, True, "active"),
        (1, False, "improving"),
        (2, True, "improving"),
        (3, False, "improving"),
        (3, True, "resolved"),
        (7, True, "resolved"),
    ],
)
def test_status_rule(streak: int, free_talk: bool, status: str) -> None:
    assert derive_status(streak, free_talk) == status


@pytest.mark.parametrize(
    ("subtype", "expected"),
    [
        ("question.formal-w-question", "Formal W-question"),
        ("greeting.willkommen", "Greeting willkommen"),
        ("case.accusative.article", "Accusative article"),
        ("word_order", "Word order"),
    ],
)
def test_plain_label_turns_a_subtype_into_plain_words(subtype: str, expected: str) -> None:
    assert plain_label(pattern(subtype=subtype)) == expected


def test_plain_label_falls_back_to_the_description_without_a_subtype() -> None:
    assert plain_label(pattern(subtype=None, description="Uses der for den")) == "Uses der for den"
