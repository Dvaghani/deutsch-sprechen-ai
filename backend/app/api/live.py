"""Live conversational tutor endpoints (``/api/live/sessions``).

Thin FastAPI router: validates input, delegates orchestration to ``LiveSessionService``, and
streams turn replies as Server-Sent Events (SSE).
"""

import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.api.audio_upload import read_wav_upload
from app.api.deps import (
    DrillScorerDep,
    DrillUnsureMarginDep,
    LearnerIdDep,
    LiveLlmChoicesDep,
    LiveLLMDep,
    SessionFactoryDep,
    SttDep,
)
from app.api.limits import LiveSessionLimit, LiveTurnLimit
from app.domain.schemas import ErrorSource, IdStr, SessionSummary
from app.ports.repositories import NotFoundError
from app.services.live_session import (
    LiveActionsEvent,
    LiveDeltaEvent,
    LiveNoSpeechEvent,
    LiveReplaceEvent,
    LiveSentenceEvent,
    LiveSessionService,
    LiveSessionSnapshot,
    LiveStreamEvent,
    LiveTranscriptEvent,
    SessionCompletedError,
    SpeechRecognitionFailedError,
    TutorQuotaExhaustedError,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/live", tags=["live"])

MAX_LIVE_TURN_CHARS = 1000
STT_UNAVAILABLE_MESSAGE = "Speech recognition is not available right now. Please type instead."
SPEECH_FAILED_MESSAGE = "Speech recognition failed. Please try again or type instead."


class StartLiveSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lesson_id: IdStr
    # The tutor model the learner picked in settings; None means the server default.
    llm_model: Annotated[str, StringConstraints(min_length=1, max_length=100)] | None = None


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


def _event_to_sse(event: LiveStreamEvent) -> str:
    """The SSE frame for one service event (one place for both turn endpoints)."""
    if isinstance(event, LiveTranscriptEvent):
        return _sse(
            "transcript",
            {"text": event.text, "stt_ms": event.stt_ms, "check_ms": event.check_ms},
        )
    if isinstance(event, LiveNoSpeechEvent):
        return _sse("no_speech", {})
    if isinstance(event, LiveDeltaEvent):
        return _sse("delta", {"text": event.text})
    if isinstance(event, LiveSentenceEvent):
        return _sse("sentence", {"index": event.index, "markup": event.markup})
    if isinstance(event, LiveReplaceEvent):
        return _sse("replace", {"say": event.say})
    if isinstance(event, LiveActionsEvent):
        return _sse(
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
    return _sse(
        "done",
        {
            "session_id": event.session_id,
            "phase": event.phase,
            "completed": event.completed,
            "say": event.say,
            "summary": (
                event.summary.model_dump(mode="json") if event.summary is not None else None
            ),
            "ttft_ms": event.ttft_ms,
            "guard_rewrote": event.guard_rewrote,
            "used_fallback": event.used_fallback,
            "timings_ms": event.timings_ms,
        },
    )


async def _sse_stream(
    events: AsyncIterator[LiveStreamEvent], session_id: str
) -> AsyncIterator[str]:
    """Serialise a turn's events; a failure ends the stream with one ``error`` event."""
    try:
        async for event in events:
            yield _event_to_sse(event)
    except SessionCompletedError as exc:
        yield _sse("error", {"detail": str(exc)})
    except TutorQuotaExhaustedError as exc:
        yield _sse("error", {"detail": str(exc)})
    except SpeechRecognitionFailedError:
        yield _sse("error", {"detail": SPEECH_FAILED_MESSAGE})
    except Exception:
        logger.exception("Unhandled error streaming live turn session=%s", session_id)
        yield _sse("error", {"detail": "The live tutor could not finish this turn."})


def _sse_response(stream: AsyncIterator[str]) -> StreamingResponse:
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _require_open_session(
    service: LiveSessionService, learner_id: str, session_id: str
) -> None:
    """404 for an unknown session and 409 for a finished one, before any stream is opened."""
    try:
        snapshot = await service.get_session(learner_id, session_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if snapshot.completed:
        raise HTTPException(status_code=409, detail="This live session is already completed.")


@router.post(
    "/sessions",
    response_model=LiveSessionSnapshot,
    status_code=201,
    dependencies=[LiveSessionLimit],
)
async def start_live_session(
    body: StartLiveSessionRequest,
    session_factory: SessionFactoryDep,
    learner_id: LearnerIdDep,
    live_llm: LiveLLMDep,
    llm_choices: LiveLlmChoicesDep,
) -> LiveSessionSnapshot:
    if body.llm_model is not None and llm_choices is not None and body.llm_model not in llm_choices:
        allowed = ", ".join(option.value for option in llm_choices.options())
        raise HTTPException(
            status_code=422,
            detail=f"Unknown tutor model {body.llm_model!r}. Choose one of: {allowed}.",
        )
    service = LiveSessionService(session_factory, live_llm, llm_choices=llm_choices)
    try:
        return await service.start_session(learner_id, body.lesson_id, llm_model=body.llm_model)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/sessions/{session_id}", response_model=LiveSessionSnapshot)
async def get_live_session(
    session_id: IdStr,
    session_factory: SessionFactoryDep,
    learner_id: LearnerIdDep,
    live_llm: LiveLLMDep,
    llm_choices: LiveLlmChoicesDep,
) -> LiveSessionSnapshot:
    service = LiveSessionService(session_factory, live_llm, llm_choices=llm_choices)
    try:
        return await service.get_session(learner_id, session_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/turn", dependencies=[LiveTurnLimit])
async def live_session_turn(
    session_id: IdStr,
    body: LiveTurnRequest,
    session_factory: SessionFactoryDep,
    learner_id: LearnerIdDep,
    live_llm: LiveLLMDep,
    llm_choices: LiveLlmChoicesDep,
) -> StreamingResponse:
    service = LiveSessionService(session_factory, live_llm, llm_choices=llm_choices)
    await _require_open_session(service, learner_id, session_id)
    events = service.stream_turn(
        learner_id, session_id, body.text, source=body.source, is_opening=body.opening
    )
    return _sse_response(_sse_stream(events, session_id))


@router.post("/sessions/{session_id}/turn-audio", dependencies=[LiveTurnLimit])
async def live_session_turn_audio(
    session_id: IdStr,
    file: Annotated[
        UploadFile,
        File(description="PCM WAV recording of the learner's answer (max 1 MB, 20 s)"),
    ],
    session_factory: SessionFactoryDep,
    learner_id: LearnerIdDep,
    live_llm: LiveLLMDep,
    llm_choices: LiveLlmChoicesDep,
    stt: SttDep,
    scorer: DrillScorerDep,
    unsure_margin: DrillUnsureMarginDep,
) -> StreamingResponse:
    """A spoken answer: transcribed and phoneme-checked on the server, then the tutor replies."""
    if stt is None:
        raise HTTPException(status_code=503, detail=STT_UNAVAILABLE_MESSAGE)
    clip = await run_in_threadpool(read_wav_upload, file)
    service = LiveSessionService(session_factory, live_llm, llm_choices=llm_choices)
    await _require_open_session(service, learner_id, session_id)
    events = service.stream_audio_turn(
        learner_id, session_id, clip, stt=stt, scorer=scorer, unsure_margin=unsure_margin
    )
    return _sse_response(_sse_stream(events, session_id))


@router.post("/sessions/{session_id}/end", response_model=EndLiveSessionResponse)
async def end_live_session(
    session_id: IdStr,
    session_factory: SessionFactoryDep,
    learner_id: LearnerIdDep,
    live_llm: LiveLLMDep,
    llm_choices: LiveLlmChoicesDep,
) -> EndLiveSessionResponse:
    service = LiveSessionService(session_factory, live_llm, llm_choices=llm_choices)
    try:
        summary = await service.end_session(learner_id, session_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return EndLiveSessionResponse(session_id=session_id, completed=True, summary=summary)
