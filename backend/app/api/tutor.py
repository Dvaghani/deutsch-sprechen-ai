"""AI tutor Q&A endpoint (``POST /api/tutor/ask``).

Runs asynchronously so LLM subprocess / API calls never block the event loop. Database reads are
dispatched to a worker thread via ``run_in_threadpool``.
"""

import logging
from typing import Annotated, Self

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.adapters.db.engine import SessionFactory, session_scope
from app.adapters.db.repositories import SqlContentRepository
from app.api.deps import LLMDep, SessionFactoryDep
from app.api.limits import TutorAskLimit
from app.domain.quota import DAILY_AI_QUOTA_MESSAGE
from app.domain.schemas import IdStr
from app.domain.speech_markup import narration_style_issues
from app.domain.tutor import (
    MAX_TUTOR_HISTORY_TURNS,
    MAX_TUTOR_QUESTION_CHARS,
    TUTOR_ASK_PROMPT_ID,
    TutorReply,
    TutorTurn,
    build_exercise_context,
    build_lesson_overview_context,
    build_slide_context,
    format_conversation_history,
)
from app.ports.llm import LLMError, LLMRateLimitError, LLMTimeoutError
from app.ports.repositories import NotFoundError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/tutor", tags=["tutor"])


class TutorAskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lesson_id: IdStr
    slide_index: Annotated[int, Field(ge=0)] | None = None
    exercise_id: IdStr | None = None
    question: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TUTOR_QUESTION_CHARS),
    ]
    history: Annotated[list[TutorTurn], Field(max_length=MAX_TUTOR_HISTORY_TURNS)] = Field(
        default_factory=list
    )

    @model_validator(mode="after")
    def _at_most_one_focus(self) -> Self:
        if self.slide_index is not None and self.exercise_id is not None:
            raise ValueError("provide either slide_index or exercise_id, not both")
        return self


class TutorAskResponse(BaseModel):
    reply: str


def _load_context(
    factory: SessionFactory,
    lesson_id: str,
    slide_index: int | None,
    exercise_id: str | None,
) -> str:
    """Read lesson/exercise from the database (runs in a worker thread) and build prompt context."""
    with session_scope(factory) as session:
        content = SqlContentRepository(session)
        try:
            lesson = content.get_lesson(lesson_id)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        if slide_index is not None:
            if slide_index >= len(lesson.slides):
                raise HTTPException(
                    status_code=404,
                    detail=f"slide {slide_index} does not exist in lesson {lesson_id!r}",
                )
            return build_slide_context(lesson, slide_index)

        if exercise_id is not None:
            try:
                exercise = content.get_exercise(exercise_id)
            except NotFoundError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            if exercise.lesson_id != lesson_id:
                raise HTTPException(
                    status_code=404,
                    detail=f"exercise {exercise_id!r} does not belong to lesson {lesson_id!r}",
                )
            return build_exercise_context(lesson, exercise)

        return build_lesson_overview_context(lesson)


@router.post("/ask", response_model=TutorAskResponse, dependencies=[TutorAskLimit])
async def ask_tutor(
    body: TutorAskRequest,
    session_factory: SessionFactoryDep,
    llm: LLMDep,
) -> TutorAskResponse:
    context = await run_in_threadpool(
        _load_context, session_factory, body.lesson_id, body.slide_index, body.exercise_id
    )

    if llm is None:
        raise HTTPException(
            status_code=503,
            detail="The AI tutor is not available right now. Please try again later.",
        )

    history_text = format_conversation_history(body.history)
    try:
        result = await llm.generate(
            TUTOR_ASK_PROMPT_ID,
            {
                "context": context,
                "history": history_text,
                "question": body.question,
            },
            TutorReply,
        )
    except LLMTimeoutError as exc:
        logger.warning("tutor_ask timed out for lesson=%s", body.lesson_id)
        raise HTTPException(
            status_code=503,
            detail="The tutor took too long to answer. Please try again.",
        ) from exc
    except LLMError as exc:
        if isinstance(exc, LLMRateLimitError) and exc.quota_exhausted:
            logger.warning("tutor_ask: the LLM's daily quota is used up: %s", exc)
            raise HTTPException(status_code=429, detail=DAILY_AI_QUOTA_MESSAGE) from exc
        logger.error("tutor_ask failed for lesson=%s: %s", body.lesson_id, exc)
        raise HTTPException(
            status_code=503,
            detail="The tutor could not answer right now. Please try again.",
        ) from exc

    style_issues = narration_style_issues(result.reply)
    if style_issues:
        logger.debug(
            "tutor_ask narration style notes for lesson=%s: %s", body.lesson_id, style_issues
        )

    return TutorAskResponse(reply=result.reply)
