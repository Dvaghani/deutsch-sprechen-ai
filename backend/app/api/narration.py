"""Narration audio: one WAV per narration step and per quick-check question.

Endpoints are plain ``def``, so FastAPI runs them (and the blocking synthesis in them) in its
thread pool, never on the event loop. The audio is synthesised on first request with the speaker
built at startup and cached on disk; later requests are served from the cache.
"""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.adapters.db.repositories import SqlContentRepository
from app.api.deps import AudioCacheDep, SessionDep, SpeakerDep
from app.api.speech import cached_speech_response
from app.domain.narration import NarrationNotFoundError, check_markup, step_markup
from app.domain.schemas import Lesson
from app.ports.repositories import NotFoundError

router = APIRouter(prefix="/api/narration", tags=["narration"])


def _index(raw: str, what: str) -> int:
    if not (raw.isascii() and raw.isdigit()):
        raise HTTPException(status_code=404, detail=f"{what} {raw!r} does not exist")
    return int(raw)


def _load_lesson(session: SessionDep, lesson_id: str) -> Lesson:
    try:
        return SqlContentRepository(session).get_lesson(lesson_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{lesson_id}/{slide_index}/check/{check_index}.wav")
def quick_check_audio(
    lesson_id: str,
    slide_index: str,
    check_index: str,
    session: SessionDep,
    cache: AudioCacheDep,
    speaker: SpeakerDep,
) -> FileResponse:
    lesson = _load_lesson(session, lesson_id)
    try:
        markup = check_markup(
            lesson, _index(slide_index, "slide"), _index(check_index, "quick check")
        )
    except NarrationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return cached_speech_response(markup, cache, speaker, kind="narration")


@router.get("/{lesson_id}/{slide_index}/{step_index}.wav")
def step_audio(
    lesson_id: str,
    slide_index: str,
    step_index: str,
    session: SessionDep,
    cache: AudioCacheDep,
    speaker: SpeakerDep,
) -> FileResponse:
    lesson = _load_lesson(session, lesson_id)
    try:
        markup = step_markup(lesson, _index(slide_index, "slide"), _index(step_index, "step"))
    except NarrationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return cached_speech_response(markup, cache, speaker, kind="narration")
