"""Validation of a WAV upload from the browser, shared by the speech endpoints.

Every check fails with HTTP 422 and a message the learner or developer can act on. The returned
clip is 16 kHz mono float audio, ready for the speech models.
"""

from fastapi import HTTPException, UploadFile

from app.adapters.audio.resample import resample_linear
from app.adapters.audio.wav import read_wav_bytes
from app.ports.speech import STT_SAMPLE_RATE, AudioClip, UnsupportedAudioError

MAX_STT_UPLOAD_BYTES = 1_048_576  # 1 MiB
MAX_STT_DURATION_S = 20.0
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


def _normalized_content_type(content_type: str | None) -> str:
    if not content_type:
        return ""
    return content_type.split(";", 1)[0].strip().lower()


def _read_bounded(file: UploadFile) -> bytes:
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
    return raw


def read_wav_upload(file: UploadFile) -> AudioClip:
    """Validate an uploaded WAV (type, size, magic bytes, duration) and return it at 16 kHz."""
    try:
        clip = read_wav_bytes(_read_bounded(file))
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
    return clip
