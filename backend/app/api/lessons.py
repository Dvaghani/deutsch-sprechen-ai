"""Lesson endpoints: the level's lesson list, one lesson with exercises, and lesson progress."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.adapters.db.repositories import SqlContentRepository, SqlProgressRepository
from app.api.deps import LearnerIdDep, SessionDep
from app.domain.content import LessonBundle
from app.domain.progress import (
    LessonProgressDetail,
    LessonProgressSummary,
    build_lesson_progress_detail,
    summarize_lesson_progress,
)
from app.domain.schemas import CefrLevel
from app.ports.repositories import NotFoundError

router = APIRouter(prefix="/api/lessons", tags=["lessons"])


class LessonSummary(BaseModel):
    lesson_id: str
    goal: str
    skill_ids: list[str]
    slide_count: int
    exercise_count: int
    picture: str | None = None
    progress: LessonProgressSummary


@router.get("", response_model=list[LessonSummary])
def list_lessons(
    level: CefrLevel, session: SessionDep, learner_id: LearnerIdDep
) -> list[LessonSummary]:
    content = SqlContentRepository(session)
    progress_repo = SqlProgressRepository(session)
    exercise_counts = content.count_exercises()
    progress_by_lesson = progress_repo.list_lesson_progress(learner_id)
    summaries: list[LessonSummary] = []
    for lesson in content.list_lessons(level):
        slide_count = len(lesson.slides)
        exercise_count = exercise_counts.get(lesson.lesson_id, 0)
        picture = next((v.picture for v in lesson.vocab if v.picture is not None), None)
        summaries.append(
            LessonSummary(
                lesson_id=lesson.lesson_id,
                goal=lesson.goal,
                skill_ids=list(lesson.skill_ids),
                slide_count=slide_count,
                exercise_count=exercise_count,
                picture=picture,
                progress=summarize_lesson_progress(
                    progress_by_lesson.get(lesson.lesson_id),
                    slide_count=slide_count,
                    exercise_count=exercise_count,
                ),
            )
        )
    return summaries


@router.get("/{lesson_id}/progress", response_model=LessonProgressDetail)
def get_lesson_progress(
    lesson_id: str, session: SessionDep, learner_id: LearnerIdDep
) -> LessonProgressDetail:
    content = SqlContentRepository(session)
    try:
        lesson = content.get_lesson(lesson_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    exercises = content.list_exercises(lesson_id)
    progress_repo = SqlProgressRepository(session)
    record = progress_repo.get_lesson_progress(learner_id, lesson_id)
    results = progress_repo.list_exercise_results(learner_id, lesson_id)
    return build_lesson_progress_detail(
        lesson_id,
        slide_count=len(lesson.slides),
        exercises=exercises,
        record=record,
        results=results,
    )


@router.get("/{lesson_id}", response_model=LessonBundle)
def get_lesson(lesson_id: str, session: SessionDep) -> LessonBundle:
    repository = SqlContentRepository(session)
    try:
        lesson = repository.get_lesson(lesson_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return LessonBundle(lesson=lesson, exercises=repository.list_exercises(lesson_id))
