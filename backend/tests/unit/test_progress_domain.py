from datetime import UTC, datetime

import pytest

from app.domain.progress import (
    LessonProgressSummary,
    apply_exercise_attempt,
    build_lesson_progress_detail,
    compute_lesson_percent,
    compute_lesson_status,
    count_slides_seen,
    recompute_lesson_progress,
    record_slide_seen,
    summarize_lesson_progress,
    summarize_level_progress,
)
from app.domain.schemas import Exercise
from tests.content_builders import exercise_data

T0 = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
T1 = datetime(2026, 12, 9, 10, 5, tzinfo=UTC)
T2 = datetime(2026, 12, 9, 10, 10, tzinfo=UTC)


def test_count_slides_seen_handles_none_and_clamps() -> None:
    assert count_slides_seen(None, 6) == 0
    assert count_slides_seen(0, 6) == 1
    assert count_slides_seen(5, 6) == 6
    assert count_slides_seen(99, 6) == 6
    assert count_slides_seen(0, 0) == 0


def test_lesson_percent_and_status_transitions() -> None:
    assert compute_lesson_percent(0, 4, 0, 6) == 0
    assert compute_lesson_status(0, 4, 0, 6) == "not_started"

    assert compute_lesson_percent(2, 4, 3, 6) == 50
    assert compute_lesson_status(2, 4, 3, 6) == "in_progress"

    assert compute_lesson_percent(4, 4, 6, 6) == 100
    assert compute_lesson_status(4, 4, 6, 6) == "done"

    # Zero-unit edge case stays safe.
    assert compute_lesson_percent(0, 0, 0, 0) == 0
    assert compute_lesson_status(0, 0, 0, 0) == "not_started"


def test_record_slide_seen_keeps_maximum_and_validates_bounds() -> None:
    rec = record_slide_seen(
        None, lesson_id="L-1", slide_index=2, slide_count=5, exercise_count=2, now=T0
    )
    assert rec.max_slide_seen == 2
    assert rec.completed_at is None

    # Going back to slide 0 must not decrease max_slide_seen.
    earlier = record_slide_seen(
        rec, lesson_id="L-1", slide_index=0, slide_count=5, exercise_count=2, now=T1
    )
    assert earlier.max_slide_seen == 2
    assert earlier.updated_at == T1

    # Advancing to last slide when there are 0 exercises marks completed_at.
    done = record_slide_seen(
        None, lesson_id="L-2", slide_index=1, slide_count=2, exercise_count=0, now=T2
    )
    assert done.completed_at == T2

    with pytest.raises(ValueError, match="out of range"):
        record_slide_seen(
            None, lesson_id="L-1", slide_index=5, slide_count=5, exercise_count=0, now=T0
        )


def test_retry_never_counts_as_first_try_correct() -> None:
    first = apply_exercise_attempt(
        None,
        exercise_id="ex-1",
        lesson_id="L-1",
        answer="Ich sehe der Hund.",
        correct=False,
        now=T0,
    )
    assert first.first_try_correct is False
    assert first.latest_correct is False
    assert first.last_wrong_answer == "Ich sehe der Hund."
    assert first.attempts == 1

    retry = apply_exercise_attempt(
        first,
        exercise_id="ex-1",
        lesson_id="L-1",
        answer="Ich sehe den Hund.",
        correct=True,
        now=T1,
    )
    assert retry.first_try_correct is False  # stays False!
    assert retry.latest_correct is True
    assert retry.latest_answer == "Ich sehe den Hund."
    assert retry.last_wrong_answer == "Ich sehe der Hund."
    assert retry.attempts == 2


def test_first_try_correct_stays_true_even_if_later_wrong_attempt() -> None:
    first = apply_exercise_attempt(
        None,
        exercise_id="ex-1",
        lesson_id="L-1",
        answer="Ich sehe den Hund.",
        correct=True,
        now=T0,
    )
    assert first.first_try_correct is True
    second = apply_exercise_attempt(
        first,
        exercise_id="ex-1",
        lesson_id="L-1",
        answer="Ich sehe der Hund.",
        correct=False,
        now=T1,
    )
    assert second.first_try_correct is True
    assert second.latest_correct is False
    assert second.last_wrong_answer == "Ich sehe der Hund."


def test_recompute_and_build_detail_lists_mistakes_with_expected_answers() -> None:
    ex1 = Exercise.model_validate(
        exercise_data(0, lesson_id="L-1", exercise_id="ex-1", expected=["Ich sehe den Hund."])
    )
    ex2 = Exercise.model_validate(
        exercise_data(1, lesson_id="L-1", exercise_id="ex-2", expected=["Ich habe einen Bruder."])
    )
    ex3 = Exercise.model_validate(
        exercise_data(3, lesson_id="L-1", exercise_id="ex-3", expected=["Er liest das Buch."])
    )

    # ex-1: wrong then fixed on retry; ex-2: right first try; ex-3: wrong and left wrong
    r1 = apply_exercise_attempt(
        apply_exercise_attempt(
            None, exercise_id="ex-1", lesson_id="L-1", answer="der Hund", correct=False, now=T0
        ),
        exercise_id="ex-1",
        lesson_id="L-1",
        answer="Ich sehe den Hund.",
        correct=True,
        now=T1,
    )
    r2 = apply_exercise_attempt(
        None,
        exercise_id="ex-2",
        lesson_id="L-1",
        answer="Ich habe einen Bruder.",
        correct=True,
        now=T1,
    )
    r3 = apply_exercise_attempt(
        None, exercise_id="ex-3", lesson_id="L-1", answer="den Buch", correct=False, now=T2
    )

    slides_rec = record_slide_seen(
        None, lesson_id="L-1", slide_index=1, slide_count=2, exercise_count=3, now=T0
    )
    rec = recompute_lesson_progress(
        slides_rec, [r1, r2, r3], lesson_id="L-1", slide_count=2, exercise_count=3, now=T2
    )
    assert rec.exercises_attempted == 3
    assert rec.exercises_correct_first_try == 1
    assert rec.exercises_correct == 2
    assert rec.completed_at == T2

    detail = build_lesson_progress_detail(
        "L-1", slide_count=2, exercises=[ex1, ex2, ex3], record=rec, results=[r1, r2, r3]
    )
    assert detail.slides_seen == 2
    assert detail.percent == 100
    assert detail.status == "done"
    assert [m.exercise_id for m in detail.mistakes] == ["ex-1", "ex-3"]
    assert detail.mistakes[0].learner_answer == "der Hund"
    assert detail.mistakes[0].corrected_on_retry is True
    assert detail.mistakes[1].learner_answer == "den Buch"
    assert detail.mistakes[1].corrected_on_retry is False
    assert detail.mistakes[1].expected == ("Er liest das Buch.",)


def test_summarize_lesson_and_level_progress() -> None:
    empty = summarize_lesson_progress(None, slide_count=4, exercise_count=6)
    assert empty == LessonProgressSummary(
        slides_seen=0, exercises_done=0, exercises_correct=0, percent=0, status="not_started"
    )

    level_empty = summarize_level_progress("A2", [])
    assert level_empty.percent == 0
    assert level_empty.lesson_count == 0

    done = LessonProgressSummary(
        slides_seen=4, exercises_done=6, exercises_correct=6, percent=100, status="done"
    )
    half = LessonProgressSummary(
        slides_seen=2, exercises_done=3, exercises_correct=2, percent=50, status="in_progress"
    )
    level = summarize_level_progress("A1", [done, half, empty])
    assert level.lesson_count == 3
    assert level.lessons_done == 1
    assert level.lessons_in_progress == 1
    assert level.percent == 50
