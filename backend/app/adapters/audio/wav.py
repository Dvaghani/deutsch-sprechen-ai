"""16-bit PCM mono WAV reading and writing with the standard library."""

import wave
from pathlib import Path

import numpy as np

from app.ports.speech import AudioClip, UnsupportedAudioError

PCM16_SCALE = 32768.0
SAMPLE_WIDTH_BYTES = 2


def write_wav(path: Path, clip: AudioClip) -> None:
    clipped = np.clip(clip.samples, -1.0, 1.0)
    pcm = np.round(clipped * (PCM16_SCALE - 1)).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(SAMPLE_WIDTH_BYTES)
        handle.setframerate(clip.sample_rate)
        handle.writeframes(pcm.tobytes())


def read_wav(path: Path) -> AudioClip:
    """Read a 16-bit PCM WAV; stereo is averaged to mono. Other formats raise."""
    try:
        with wave.open(str(path), "rb") as handle:
            channels = handle.getnchannels()
            width = handle.getsampwidth()
            rate = handle.getframerate()
            frames = handle.readframes(handle.getnframes())
    except wave.Error as exc:
        raise UnsupportedAudioError(f"{path.name}: not a readable PCM WAV file ({exc})") from exc
    if width != SAMPLE_WIDTH_BYTES:
        raise UnsupportedAudioError(
            f"{path.name}: only 16-bit PCM is supported, got {width * 8}-bit"
        )
    pcm = np.frombuffer(frames, dtype="<i2").astype(np.float32) / PCM16_SCALE
    if channels > 1:
        pcm = pcm.reshape(-1, channels).mean(axis=1, dtype=np.float32)
    return AudioClip(np.ascontiguousarray(pcm, dtype=np.float32), rate)
