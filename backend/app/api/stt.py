"""Speech-to-text endpoint (``POST /api/stt``).

Plain ``def`` handler runs in FastAPI's thread pool so CPU-bound transcription never blocks
the async event loop. The STT model itself is loaded once at startup in ``lifespan``.
"""

import logging
import time
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel

from app.adapters.audio.resample import resample_linear
from app.adapters.audio.wav import read_wav_bytes
from app.api.deps import SttDep
from app.ports.speech import STT_SAMPLE_RATE, SpeechError, UnsupportedAudioError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/stt", tags=["speech"])

MAX_STT_UPLOAD_BYTES = 1_048_576  # 1 MiB
MAX_STT_DURATION_S = 20.0
STT_LANGUAGE = "de"
WAV_RIFF_MAGIC = b"RIFF"
WAV_WAVE_MAGIC = b"WAVE"
ALLOWED_WAV_CONTENT_TYPES = frozenset(
    {
        "",
        "audio/wav",
        "audio/x-wav",
        "audio/wave",
        "audio/vnd.wave",
        "application/octet-stream",
    }
)


class SttResponse(BaseModel):
    text: str
    backend: str
    language: str
    duration_s: float
    latency_s: float


def _normalized_content_type(content_type: str | None) -> str:
    if not content_type:
        return ""
    return content_type.split(";", 1)[0].strip().lower()


@router.post("", response_model=SttResponse)
def transcribe_speech(
    file: Annotated[UploadFile, File(description="16 kHz mono PCM WAV audio (max 1 MB, 20 s)")],
    stt: SttDep,
) -> SttResponse:
    if stt is None:
        raise HTTPException(
            status_code=503,
            detail="Speech recognition is not available right now. Please type instead.",
        )

    content_type = _normalized_content_type(file.content_type)
    if content_type not in ALLOWED_WAV_CONTENT_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported audio type '{content_type}'. Upload a WAV audio file.",
        )

    # Read at most MAX_STT_UPLOAD_BYTES + 1 bytes so oversized uploads fail without buffering.
    raw = file.file.read(MAX_STT_UPLOAD_BYTES + 1)
    if not raw:
        raise HTTPException(status_code=422, detail="Uploaded audio file is empty.")
    if len(raw) > MAX_STT_UPLOAD_BYTES:
        raise HTTPException(
            status_code=422,
            detail=f"Audio upload exceeds the {MAX_STT_UPLOAD_BYTES // 1024} KB limit.",
        )
    if len(raw) < 12 or raw[:4] != WAV_RIFF_MAGIC or raw[8:12] != WAV_WAVE_MAGIC:
        raise HTTPException(status_code=422, detail="Uploaded file is not a valid WAV file.")

    try:
        clip = read_wav_bytes(raw)
    except UnsupportedAudioError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if clip.duration_s <= 0:
        raise HTTPException(status_code=422, detail="Uploaded WAV contains no audio.")
    if clip.duration_s > MAX_STT_DURATION_S:
        max_s = int(MAX_STT_DURATION_S)
        raise HTTPException(
            status_code=422,
            detail=f"Audio duration ({clip.duration_s:.1f} s) exceeds the {max_s} s limit.",
        )

    if clip.sample_rate != STT_SAMPLE_RATE:
        clip = resample_linear(clip, STT_SAMPLE_RATE)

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
