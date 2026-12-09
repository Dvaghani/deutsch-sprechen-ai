"""Learner progress endpoints: record slides seen and query overall level progress."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.adapters.db.repositories import SqlContentRepository, SqlProgressRepository
from app.api.deps import LearnerIdDep, SessionDep, ensure_learner
from app.domain.progress import (
    LessonProgressSummary,
    LevelProgressSummary,
    record_slide_seen,
    summarize_lesson_progress,
    summarize_level_progress,
)
from app.domain.schemas import CefrLevel
from app.ports.repositories import NotFoundError

router = APIRouter(tags=["progress"])


class SlideProgressRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slide_index: Annotated[int, Field(ge=0)]


@router.post("/api/progress/{lesson_id}/slide", response_model=LessonProgressSummary)
def post_slide_seen(
    lesson_id: str,
    body: SlideProgressRequest,
    session: SessionDep,
    learner_id: LearnerIdDep,
) -> LessonProgressSummary:
    content = SqlContentRepository(session)
    try:
        lesson = content.get_lesson(lesson_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    slide_count = len(lesson.slides)
    if body.slide_index >= slide_count:
        raise HTTPException(
            status_code=422,
            detail=(
                f"slide_index {body.slide_index} out of range for lesson with {slide_count} slides"
            ),
        )

    exercise_count = content.count_exercises().get(lesson_id, 0)
    now = datetime.now(UTC)
    ensure_learner(session, learner_id, now)

    progress_repo = SqlProgressRepository(session)
    previous = progress_repo.get_lesson_progress(learner_id, lesson_id)
    updated = record_slide_seen(
        previous,
        lesson_id=lesson_id,
        slide_index=body.slide_index,
        slide_count=slide_count,
        exercise_count=exercise_count,
        now=now,
    )
    progress_repo.save_lesson_progress(learner_id, updated)
    return summarize_lesson_progress(
        updated, slide_count=slide_count, exercise_count=exercise_count
    )


@router.get("/api/levels/{level}/progress", response_model=LevelProgressSummary)
def get_level_progress(
    level: CefrLevel, session: SessionDep, learner_id: LearnerIdDep
) -> LevelProgressSummary:
    content = SqlContentRepository(session)
    progress_repo = SqlProgressRepository(session)
    lessons = content.list_lessons(level)
    exercise_counts = content.count_exercises()
    progress_by_lesson = progress_repo.list_lesson_progress(learner_id)
    lesson_summaries = [
        summarize_lesson_progress(
            progress_by_lesson.get(lesson.lesson_id),
            slide_count=len(lesson.slides),
            exercise_count=exercise_counts.get(lesson.lesson_id, 0),
        )
        for lesson in lessons
    ]
    return summarize_level_progress(level, lesson_summaries)
