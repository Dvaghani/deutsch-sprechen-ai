"""Speech-to-text endpoint (``POST /api/stt``).

Plain ``def`` handler runs in FastAPI's thread pool so CPU-bound transcription never blocks
the async event loop. The STT model itself is loaded once at startup in ``lifespan``.
"""

import logging
import time
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel

from app.api.audio_upload import (
    MAX_STT_DURATION_S,
    MAX_STT_UPLOAD_BYTES,
    read_wav_upload,
)
from app.api.deps import SttDep
from app.api.limits import SttLimit
from app.ports.speech import SpeechError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/stt", tags=["speech"])

STT_LANGUAGE = "de"


class SttResponse(BaseModel):
    text: str
    backend: str
    language: str
    duration_s: float
    latency_s: float


@router.post("", response_model=SttResponse, dependencies=[SttLimit])
def transcribe_speech(
    file: Annotated[
        UploadFile,
        File(
            description=f"PCM WAV audio (max {MAX_STT_UPLOAD_BYTES // 1_048_576} MB, "
            f"{MAX_STT_DURATION_S:.0f} s); resampled to 16 kHz"
        ),
    ],
    stt: SttDep,
) -> SttResponse:
    if stt is None:
        raise HTTPException(
            status_code=503,
            detail="Speech recognition is not available right now. Please type instead.",
        )

    clip = read_wav_upload(file)

    started = time.perf_counter()
    try:
        transcript = stt.transcribe(clip)
    except SpeechError as exc:
        logger.exception("STT transcription failed")
        raise HTTPException(
            status_code=503,
            detail="Speech recognition failed. Please try again or type instead.",
        ) from exc
    except Exception as exc:  # outer boundary: convert unexpected model failures to 503
        logger.exception("Unexpected STT error")
        raise HTTPException(
            status_code=503,
            detail="Speech recognition failed. Please try again or type instead.",
        ) from exc

    latency_s = time.perf_counter() - started
    logger.info(
        "transcribed audio via %s (audio=%.2f s, latency=%.2f s, chars=%d)",
        transcript.backend,
        clip.duration_s,
        latency_s,
        len(transcript.text),
    )
    # Keep the raw transcript verbatim (never clean up learner grammar).
    return SttResponse(
        text=transcript.text,
        backend=transcript.backend,
        language=STT_LANGUAGE,
        duration_s=round(clip.duration_s, 3),
        latency_s=round(latency_s, 3),
    )
