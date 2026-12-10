"""Live conversational tutor endpoints (``/api/live/sessions``).

Thin FastAPI router: validates input, delegates orchestration to ``LiveSessionService``, and
streams turn replies as Server-Sent Events (SSE).
"""

import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.api.deps import LearnerIdDep, LiveLLMDep, SessionFactoryDep
from app.domain.schemas import ErrorSource, IdStr, SessionSummary
from app.ports.repositories import NotFoundError
from app.services.live_session import (
    LiveActionsEvent,
    LiveDeltaEvent,
    LiveDoneEvent,
    LiveReplaceEvent,
    LiveSentenceEvent,
    LiveSessionService,
    LiveSessionSnapshot,
    SessionCompletedError,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/live", tags=["live"])

MAX_LIVE_TURN_CHARS = 1000


class StartLiveSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lesson_id: IdStr


class LiveTurnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, StringConstraints(max_length=MAX_LIVE_TURN_CHARS)] = ""
    source: ErrorSource = "text"
    opening: bool = False


class EndLiveSessionResponse(BaseModel):
    session_id: str
    completed: bool
    summary: SessionSummary


def _sse(event: str, payload: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.post("/sessions", response_model=LiveSessionSnapshot, status_code=201)
async def start_live_session(
    body: StartLiveSessionRequest,
    session_factory: SessionFactoryDep,
    learner_id: LearnerIdDep,
    live_llm: LiveLLMDep,
) -> LiveSessionSnapshot:
    service = LiveSessionService(session_factory, live_llm)
    try:
        return await service.start_session(learner_id, body.lesson_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/sessions/{session_id}", response_model=LiveSessionSnapshot)
async def get_live_session(
    session_id: IdStr,
    session_factory: SessionFactoryDep,
    learner_id: LearnerIdDep,
    live_llm: LiveLLMDep,
) -> LiveSessionSnapshot:
    service = LiveSessionService(session_factory, live_llm)
    try:
        return await service.get_session(learner_id, session_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/turn")
async def live_session_turn(
    session_id: IdStr,
    body: LiveTurnRequest,
    session_factory: SessionFactoryDep,
    learner_id: LearnerIdDep,
    live_llm: LiveLLMDep,
) -> StreamingResponse:
    service = LiveSessionService(session_factory, live_llm)
    # Validate session existence and status before opening the SSE response stream.
    try:
        snapshot = await service.get_session(learner_id, session_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if snapshot.completed:
        raise HTTPException(status_code=409, detail="This live session is already completed.")

    async def event_stream() -> AsyncIterator[str]:
        try:
            async for event in service.stream_turn(
                learner_id,
                session_id,
                body.text,
                source=body.source,
                is_opening=body.opening,
            ):
                if isinstance(event, LiveDeltaEvent):
                    yield _sse("delta", {"text": event.text})
                elif isinstance(event, LiveSentenceEvent):
                    yield _sse("sentence", {"index": event.index, "markup": event.markup})
                elif isinstance(event, LiveReplaceEvent):
                    yield _sse("replace", {"say": event.say})
                elif isinstance(event, LiveActionsEvent):
                    yield _sse(
                        "actions",
                        {
                            "actions": [a.model_dump(mode="json") for a in event.actions],
                            "board": [b.model_dump(mode="json") for b in event.board],
                            "active_check": (
                                event.active_check.model_dump(mode="json")
                                if event.active_check is not None
                                else None
                            ),
                            "phase": event.phase,
                            "phases": [p.model_dump(mode="json") for p in event.phases],
                            "evaluation": (
                                event.evaluation.model_dump(mode="json")
                                if event.evaluation is not None
                                else None
                            ),
                        },
                    )
                elif isinstance(event, LiveDoneEvent):
                    yield _sse(
                        "done",
                        {
                            "session_id": event.session_id,
                            "phase": event.phase,
                            "completed": event.completed,
                            "say": event.say,
                            "summary": (
                                event.summary.model_dump(mode="json")
                                if event.summary is not None
                                else None
                            ),
                            "ttft_ms": event.ttft_ms,
                            "guard_rewrote": event.guard_rewrote,
                            "used_fallback": event.used_fallback,
                        },
                    )
        except SessionCompletedError as exc:
            yield _sse("error", {"detail": str(exc)})
        except Exception:
            logger.exception("Unhandled error streaming live turn session=%s", session_id)
            yield _sse("error", {"detail": "The live tutor could not finish this turn."})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/sessions/{session_id}/end", response_model=EndLiveSessionResponse)
async def end_live_session(
    session_id: IdStr,
    session_factory: SessionFactoryDep,
    learner_id: LearnerIdDep,
    live_llm: LiveLLMDep,
) -> EndLiveSessionResponse:
    service = LiveSessionService(session_factory, live_llm)
    try:
        summary = await service.end_session(learner_id, session_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return EndLiveSessionResponse(session_id=session_id, completed=True, summary=summary)
