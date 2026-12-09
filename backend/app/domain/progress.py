"""Pure lesson and level progress rules: slides seen, first-try accuracy, status, percentages.

No I/O. Stored rows are mapped to these immutable domain models at the repository boundary.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field

from app.domain.base import DomainModel, Text
from app.domain.schemas import CefrLevel, Exercise, IdStr

LessonStatus = Literal["not_started", "in_progress", "done"]


class ExerciseResult(DomainModel):
    """Stored outcome of one exercise for one learner.

    ``first_try_correct`` is fixed on the very first attempt and never flipped to ``True`` by a
    retry. ``last_wrong_answer`` preserves the most recent wrong answer so the summary screen can
    still list what was missed even after a successful retry.
    """

    exercise_id: IdStr
    lesson_id: IdStr
    first_try_correct: bool
    latest_correct: bool
    latest_answer: Text
    last_wrong_answer: Text | None = None
    attempts: Annotated[int, Field(ge=1)]
    updated_at: datetime


class LessonProgressRecord(DomainModel):
    """Persisted aggregate progress for one learner on one lesson."""

    lesson_id: IdStr
    max_slide_seen: Annotated[int, Field(ge=0)] | None = None
    exercises_attempted: Annotated[int, Field(ge=0)] = 0
    exercises_correct_first_try: Annotated[int, Field(ge=0)] = 0
    exercises_correct: Annotated[int, Field(ge=0)] = 0
    completed_at: datetime | None = None
    updated_at: datetime


class LessonProgressSummary(DomainModel):
    """Compact progress attached to each lesson summary in the lesson list."""

    slides_seen: Annotated[int, Field(ge=0)]
    exercises_done: Annotated[int, Field(ge=0)]
    exercises_correct: Annotated[int, Field(ge=0)]
    percent: Annotated[int, Field(ge=0, le=100)]
    status: LessonStatus


class LevelProgressSummary(DomainModel):
    """Overall progress across all lessons in one CEFR level."""

    level: CefrLevel
    lesson_count: Annotated[int, Field(ge=0)]
    lessons_done: Annotated[int, Field(ge=0)]
    lessons_in_progress: Annotated[int, Field(ge=0)]
    percent: Annotated[int, Field(ge=0, le=100)]


class ExerciseMistake(DomainModel):
    """One exercise the learner answered wrong, for the lesson summary's review list."""

    exercise_id: IdStr
    prompt_en: Text
    prompt_de: Text | None = None
    learner_answer: Text
    expected: tuple[Text, ...] = ()
    corrected_on_retry: bool


class LessonProgressDetail(DomainModel):
    """Full progress view for one lesson, used to resume slides and render the summary."""

    lesson_id: IdStr
    slide_count: Annotated[int, Field(ge=0)]
    max_slide_seen: Annotated[int, Field(ge=0)] | None
    slides_seen: Annotated[int, Field(ge=0)]
    exercise_count: Annotated[int, Field(ge=0)]
    exercises_attempted: Annotated[int, Field(ge=0)]
    exercises_correct_first_try: Annotated[int, Field(ge=0)]
    exercises_correct: Annotated[int, Field(ge=0)]
    percent: Annotated[int, Field(ge=0, le=100)]
    status: LessonStatus
    completed_at: datetime | None
    mistakes: tuple[ExerciseMistake, ...] = ()


def count_slides_seen(max_slide_seen: int | None, slide_count: int) -> int:
    """Convert 0-based ``max_slide_seen`` to the number of slides seen (0..slide_count)."""
    if max_slide_seen is None or slide_count <= 0:
        return 0
    return min(slide_count, max_slide_seen + 1)


def compute_lesson_percent(
    slides_seen: int, slide_count: int, exercises_done: int, exercise_count: int
) -> int:
    """Percentage of slides + exercises completed, rounded to 0..100."""
    total_units = max(0, slide_count) + max(0, exercise_count)
    if total_units == 0:
        return 0
    done_slides = min(max(0, slides_seen), max(0, slide_count))
    done_exercises = min(max(0, exercises_done), max(0, exercise_count))
    return min(100, max(0, round(100 * (done_slides + done_exercises) / total_units)))


def compute_lesson_status(
    slides_seen: int, slide_count: int, exercises_done: int, exercise_count: int
) -> LessonStatus:
    """Classify a lesson as not_started, in_progress, or done."""
    done_slides = min(max(0, slides_seen), max(0, slide_count))
    done_exercises = min(max(0, exercises_done), max(0, exercise_count))
    if done_slides == 0 and done_exercises == 0:
        return "not_started"
    total_units = max(0, slide_count) + max(0, exercise_count)
    if total_units > 0 and done_slides >= slide_count and done_exercises >= exercise_count:
        return "done"
    return "in_progress"


def summarize_lesson_progress(
    record: LessonProgressRecord | None,
    *,
    slide_count: int,
    exercise_count: int,
) -> LessonProgressSummary:
    """Build the compact progress block for a lesson card."""
    if record is None:
        return LessonProgressSummary(
            slides_seen=0,
            exercises_done=0,
            exercises_correct=0,
            percent=0,
            status="not_started",
        )
    seen = count_slides_seen(record.max_slide_seen, slide_count)
    done = min(record.exercises_attempted, max(0, exercise_count))
    correct = min(record.exercises_correct, done)
    return LessonProgressSummary(
        slides_seen=seen,
        exercises_done=done,
        exercises_correct=correct,
        percent=compute_lesson_percent(seen, slide_count, done, exercise_count),
        status=compute_lesson_status(seen, slide_count, done, exercise_count),
    )


def summarize_level_progress(
    level: CefrLevel, summaries: Sequence[LessonProgressSummary]
) -> LevelProgressSummary:
    """Aggregate lesson progress summaries into an overall level progress bar."""
    lesson_count = len(summaries)
    if lesson_count == 0:
        return LevelProgressSummary(
            level=level,
            lesson_count=0,
            lessons_done=0,
            lessons_in_progress=0,
            percent=0,
        )
    done = sum(1 for s in summaries if s.status == "done")
    in_progress = sum(1 for s in summaries if s.status == "in_progress")
    percent = round(sum(s.percent for s in summaries) / lesson_count)
    return LevelProgressSummary(
        level=level,
        lesson_count=lesson_count,
        lessons_done=done,
        lessons_in_progress=in_progress,
        percent=min(100, max(0, percent)),
    )


def record_slide_seen(
    previous: LessonProgressRecord | None,
    *,
    lesson_id: str,
    slide_index: int,
    slide_count: int,
    exercise_count: int,
    now: datetime,
) -> LessonProgressRecord:
    """Return an updated progress record after the learner views ``slide_index``."""
    if not 0 <= slide_index < slide_count:
        raise ValueError(f"slide_index {slide_index} is out of range for {slide_count} slides")
    prev_max = None if previous is None else previous.max_slide_seen
    next_max = slide_index if prev_max is None else max(prev_max, slide_index)
    attempted = 0 if previous is None else previous.exercises_attempted
    correct_first = 0 if previous is None else previous.exercises_correct_first_try
    correct_total = 0 if previous is None else previous.exercises_correct
    seen = count_slides_seen(next_max, slide_count)
    status = compute_lesson_status(seen, slide_count, attempted, exercise_count)
    prev_completed = None if previous is None else previous.completed_at
    completed_at = prev_completed or (now if status == "done" else None)
    return LessonProgressRecord(
        lesson_id=lesson_id,
        max_slide_seen=next_max,
        exercises_attempted=attempted,
        exercises_correct_first_try=correct_first,
        exercises_correct=correct_total,
        completed_at=completed_at,
        updated_at=now,
    )


def apply_exercise_attempt(
    previous: ExerciseResult | None,
    *,
    exercise_id: str,
    lesson_id: str,
    answer: str,
    correct: bool,
    now: datetime,
) -> ExerciseResult:
    """Update a single exercise's stored result; retries never flip ``first_try_correct``."""
    if previous is None:
        return ExerciseResult(
            exercise_id=exercise_id,
            lesson_id=lesson_id,
            first_try_correct=correct,
            latest_correct=correct,
            latest_answer=answer,
            last_wrong_answer=None if correct else answer,
            attempts=1,
            updated_at=now,
        )
    return ExerciseResult(
        exercise_id=exercise_id,
        lesson_id=lesson_id,
        first_try_correct=previous.first_try_correct,
        latest_correct=correct,
        latest_answer=answer,
        last_wrong_answer=previous.last_wrong_answer if correct else answer,
        attempts=previous.attempts + 1,
        updated_at=now,
    )


def recompute_lesson_progress(
    previous: LessonProgressRecord | None,
    results: Sequence[ExerciseResult],
    *,
    lesson_id: str,
    slide_count: int,
    exercise_count: int,
    now: datetime,
) -> LessonProgressRecord:
    """Recompute lesson aggregate counters from all per-exercise results in that lesson."""
    max_slide = None if previous is None else previous.max_slide_seen
    attempted = len(results)
    correct_first = sum(1 for r in results if r.first_try_correct)
    correct_total = sum(1 for r in results if r.latest_correct)
    seen = count_slides_seen(max_slide, slide_count)
    status = compute_lesson_status(seen, slide_count, attempted, exercise_count)
    prev_completed = None if previous is None else previous.completed_at
    completed_at = prev_completed or (now if status == "done" else None)
    return LessonProgressRecord(
        lesson_id=lesson_id,
        max_slide_seen=max_slide,
        exercises_attempted=attempted,
        exercises_correct_first_try=correct_first,
        exercises_correct=correct_total,
        completed_at=completed_at,
        updated_at=now,
    )


def build_lesson_progress_detail(
    lesson_id: str,
    *,
    slide_count: int,
    exercises: Sequence[Exercise],
    record: LessonProgressRecord | None,
    results: Sequence[ExerciseResult],
) -> LessonProgressDetail:
    """Build the full summary payload including mistakes ordered in exercise order."""
    exercise_count = len(exercises)
    results_by_id = {r.exercise_id: r for r in results}
    # Only count results whose exercises still belong to the lesson (guards against content edits).
    active_results = [
        results_by_id[e.exercise_id] for e in exercises if e.exercise_id in results_by_id
    ]
    max_slide = None if record is None else record.max_slide_seen
    seen = count_slides_seen(max_slide, slide_count)
    attempted = len(active_results)
    correct_first = sum(1 for r in active_results if r.first_try_correct)
    correct_total = sum(1 for r in active_results if r.latest_correct)
    percent = compute_lesson_percent(seen, slide_count, attempted, exercise_count)
    status = compute_lesson_status(seen, slide_count, attempted, exercise_count)

    mistakes: list[ExerciseMistake] = []
    for exercise in exercises:
        res = results_by_id.get(exercise.exercise_id)
        if res is None or (res.first_try_correct and res.latest_correct):
            continue
        mistakes.append(
            ExerciseMistake(
                exercise_id=exercise.exercise_id,
                prompt_en=exercise.prompt_en,
                prompt_de=exercise.prompt_de,
                learner_answer=res.last_wrong_answer or res.latest_answer,
                expected=exercise.expected,
                corrected_on_retry=res.latest_correct,
            )
        )

    return LessonProgressDetail(
        lesson_id=lesson_id,
        slide_count=slide_count,
        max_slide_seen=max_slide,
        slides_seen=seen,
        exercise_count=exercise_count,
        exercises_attempted=attempted,
        exercises_correct_first_try=correct_first,
        exercises_correct=correct_total,
        percent=percent,
        status=status,
        completed_at=None if record is None else record.completed_at,
        mistakes=tuple(mistakes),
    )
