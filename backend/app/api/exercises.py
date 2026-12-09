"""Exercise answer checking and automatic progress recording."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.adapters.db.repositories import SqlContentRepository, SqlProgressRepository
from app.api.deps import LearnerIdDep, SessionDep, ensure_learner
from app.domain.answer_check import check_exact_answer
from app.domain.progress import apply_exercise_attempt, recompute_lesson_progress
from app.ports.repositories import NotFoundError

router = APIRouter(prefix="/api/exercises", tags=["exercises"])

MAX_ANSWER_LENGTH = 500


class CheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_ANSWER_LENGTH)
    ]
    source: Literal["typed"]


class CheckResponse(BaseModel):
    correct: bool
    matched: str | None
    expected: list[str]


@router.post("/{exercise_id}/check", response_model=CheckResponse)
def check_exercise(
    exercise_id: str,
    body: CheckRequest,
    session: SessionDep,
    learner_id: LearnerIdDep,
) -> CheckResponse:
    content = SqlContentRepository(session)
    try:
        exercise = content.get_exercise(exercise_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    result = check_exact_answer(body.answer, exercise.expected)

    now = datetime.now(UTC)
    ensure_learner(session, learner_id, now)
    progress_repo = SqlProgressRepository(session)
    previous_result = progress_repo.get_exercise_result(learner_id, exercise_id)
    updated_result = apply_exercise_attempt(
        previous_result,
        exercise_id=exercise.exercise_id,
        lesson_id=exercise.lesson_id,
        answer=body.answer,
        correct=result.correct,
        now=now,
    )
    progress_repo.save_exercise_result(learner_id, updated_result)

    lesson = content.get_lesson(exercise.lesson_id)
    all_exercises = content.list_exercises(exercise.lesson_id)
    all_results = progress_repo.list_exercise_results(learner_id, exercise.lesson_id)
    active_ids = {e.exercise_id for e in all_exercises}
    active_results = [r for r in all_results if r.exercise_id in active_ids]
    previous_progress = progress_repo.get_lesson_progress(learner_id, exercise.lesson_id)
    updated_progress = recompute_lesson_progress(
        previous_progress,
        active_results,
        lesson_id=exercise.lesson_id,
        slide_count=len(lesson.slides),
        exercise_count=len(all_exercises),
        now=now,
    )
    progress_repo.save_lesson_progress(learner_id, updated_progress)

    return CheckResponse(
        correct=result.correct, matched=result.matched, expected=list(result.expected)
    )
