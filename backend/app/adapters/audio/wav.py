"""16-bit PCM mono WAV reading and writing with the standard library."""

import io
import wave
from pathlib import Path
from typing import BinaryIO

import numpy as np

from app.ports.speech import AudioClip, UnsupportedAudioError

PCM16_SCALE = 32768.0
SAMPLE_WIDTH_BYTES = 2


def _pcm16_bytes(clip: AudioClip) -> bytes:
    clipped = np.clip(clip.samples, -1.0, 1.0)
    pcm = np.round(clipped * (PCM16_SCALE - 1)).astype("<i2")
    return pcm.tobytes()


def write_wav(path: Path, clip: AudioClip) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(SAMPLE_WIDTH_BYTES)
        handle.setframerate(clip.sample_rate)
        handle.writeframes(_pcm16_bytes(clip))


def encode_wav_bytes(clip: AudioClip) -> bytes:
    """Encode a mono float32 AudioClip as 16-bit PCM WAV bytes."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(SAMPLE_WIDTH_BYTES)
        handle.setframerate(clip.sample_rate)
        handle.writeframes(_pcm16_bytes(clip))
    return buffer.getvalue()


def _read_wav_handle(source: str | BinaryIO, label: str) -> AudioClip:
    try:
        with wave.open(source, "rb") as handle:
            channels = handle.getnchannels()
            width = handle.getsampwidth()
            rate = handle.getframerate()
            frames = handle.readframes(handle.getnframes())
    except (wave.Error, EOFError) as exc:
        raise UnsupportedAudioError(f"{label}: not a readable PCM WAV file ({exc})") from exc
    if channels < 1:
        raise UnsupportedAudioError(f"{label}: WAV has no channels")
    if rate <= 0:
        raise UnsupportedAudioError(f"{label}: WAV sample rate must be positive, got {rate}")
    if width != SAMPLE_WIDTH_BYTES:
        raise UnsupportedAudioError(f"{label}: only 16-bit PCM is supported, got {width * 8}-bit")
    frame_bytes = channels * SAMPLE_WIDTH_BYTES
    usable = len(frames) - (len(frames) % frame_bytes)
    pcm = np.frombuffer(frames[:usable], dtype="<i2").astype(np.float32) / PCM16_SCALE
    if channels > 1:
        pcm = pcm.reshape(-1, channels).mean(axis=1, dtype=np.float32)
    return AudioClip(np.ascontiguousarray(pcm, dtype=np.float32), rate)


def read_wav(path: Path) -> AudioClip:
    """Read a 16-bit PCM WAV from disk; stereo is averaged to mono. Other formats raise."""
    return _read_wav_handle(str(path), path.name)


def read_wav_bytes(data: bytes, label: str = "upload.wav") -> AudioClip:
    """Read a 16-bit PCM WAV from raw bytes; stereo is averaged to mono. Other formats raise."""
    return _read_wav_handle(io.BytesIO(data), label)
