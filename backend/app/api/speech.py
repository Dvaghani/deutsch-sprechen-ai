"""Speech synthesis endpoints (``POST /api/speech``, ``GET /api/say``, ``GET /api/speech/usage``)
and shared per-segment cached WAV response helper.

Plain ``def`` endpoints run in FastAPI's thread pool so blocking TTS synthesis and disk cache
writes never block the async event loop.
"""

import logging
import time
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.adapters.tts.audio_cache import AudioCache, normalize_segment_text
from app.adapters.tts.budget import TtsBudgetExhaustedError
from app.adapters.tts.usage_log import TtsUsageSummary
from app.api.deps import (
    AudioCacheDep,
    AudioRuntimeDep,
    SpeakerDep,
    TtsBudgetDep,
    TtsUsageLogDep,
)
from app.domain.audio_settings import DialogueRole, DialogueVariant
from app.domain.quota import DAILY_VOICE_BUDGET_MESSAGE
from app.domain.speech_markup import (
    SpeechLanguage,
    SpeechMarkupError,
    SpeechSegment,
    parse_speech_markup,
)
from app.domain.tutor import MAX_SPEECH_MARKUP_CHARS
from app.ports.speech import MultilingualSpeaker

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/speech", tags=["speech"])
say_router = APIRouter(prefix="/api/say", tags=["speech"])

# The same URL speaks with whatever voice is chosen at the time, so the browser must revalidate
# (the file's ETag differs per voice) instead of replaying a clip of the previous voice.
CACHE_CONTROL = "private, no-cache"
SAY_CACHE_CONTROL = "private, no-cache"
MAX_SAY_TEXT_CHARS = 300
SPEECH_UNAVAILABLE_DETAIL = (
    "Speech synthesis is not available: Google Cloud text-to-speech is not configured "
    "(set GOOGLE_APPLICATION_CREDENTIALS or TUTOR_GOOGLE_CREDENTIALS_FILE and restart)"
)


class SpeechRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    markup: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_SPEECH_MARKUP_CHARS),
    ]


def cached_segments_response(
    segments: list[SpeechSegment],
    cache: AudioCache,
    speaker: MultilingualSpeaker | None,
    *,
    kind: str,
    cache_control: str = CACHE_CONTROL,
) -> FileResponse:
    """Serve cached WAV for ``segments``, synthesising only uncached segments."""
    if speaker is None:
        raise HTTPException(status_code=503, detail=SPEECH_UNAVAILABLE_DETAIL)
    if not segments:
        raise HTTPException(status_code=422, detail="Speech request contains no spoken text")

    started = time.perf_counter()
    try:
        path, synthesized_count = cache.get_or_create_segments(segments, speaker)
    except TtsBudgetExhaustedError as exc:
        raise HTTPException(status_code=503, detail=DAILY_VOICE_BUDGET_MESSAGE) from exc
    except Exception as exc:  # outer boundary: any synthesis failure becomes 503
        logger.exception("%s synthesis failed", kind)
        raise HTTPException(status_code=503, detail="Speech synthesis failed") from exc
    if synthesized_count > 0:
        logger.info(
            "synthesised %s (%d/%d segments) in %.2f s",
            kind,
            synthesized_count,
            len(segments),
            time.perf_counter() - started,
        )
    return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": cache_control})


def cached_speech_response(
    markup: str,
    cache: AudioCache,
    speaker: MultilingualSpeaker | None,
    *,
    kind: str,
) -> FileResponse:
    """Parse ``markup``, synthesise uncached segments via ``speaker``, and serve the WAV."""
    try:
        segments = parse_speech_markup(markup)
    except SpeechMarkupError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid speech markup: {exc}") from exc
    if not segments:
        raise HTTPException(status_code=422, detail="Speech markup contains no spoken text")
    return cached_segments_response(segments, cache, speaker, kind=kind)


@router.post("", response_class=FileResponse)
def synthesize_speech(
    body: SpeechRequest,
    cache: AudioCacheDep,
    speaker: SpeakerDep,
) -> FileResponse:
    return cached_speech_response(body.markup, cache, speaker, kind="tutor_speech")


@router.get("/usage", response_model=TtsUsageSummary)
def get_speech_usage(usage_log: TtsUsageLogDep) -> TtsUsageSummary:
    return usage_log.summarize()


@say_router.get("", response_class=FileResponse)
def say_text(
    lang: Annotated[SpeechLanguage, Query(description="Language voice: de or en")],
    text: Annotated[str, Query(description="Plain text to speak (1 to 300 characters)")],
    runtime: AudioRuntimeDep,
    budget: TtsBudgetDep,
    voice: Annotated[
        DialogueRole, Query(description="narrator (default), or a female or male dialogue voice")
    ] = "narrator",
    variant: Annotated[
        DialogueVariant, Query(description="Which of two voices of that gender: 0 or 1")
    ] = 0,
) -> FileResponse:
    if len(text) > MAX_SAY_TEXT_CHARS:
        raise HTTPException(
            status_code=422,
            detail=f"Text must be at most {MAX_SAY_TEXT_CHARS} characters",
        )
    normalized = normalize_segment_text(text)
    if not normalized:
        raise HTTPException(status_code=422, detail="Text must not be empty")
    segment = SpeechSegment(language=lang, text=normalized)
    voice_speaker, cache = runtime.voice(voice, variant)
    speaker = budget.wrap(voice_speaker)
    return cached_segments_response(
        [segment],
        cache,
        speaker,
        kind=f"say_{lang}_{voice}",
        cache_control=SAY_CACHE_CONTROL,
    )
