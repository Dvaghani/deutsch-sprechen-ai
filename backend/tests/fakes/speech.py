"""Fake speech adapters for fast, offline unit tests."""

import threading
import time
from collections.abc import Sequence

import numpy as np

from app.domain.speech_markup import SpeechSegment
from app.ports.speech import (
    AudioClip,
    SynthesizedSpeech,
    Transcript,
    require_stt_sample_rate,
)

TONE_RATE = 8_000


class FakeSpeaker:
    def __init__(self, delay_s: float = 0.0, error: Exception | None = None) -> None:
        self.calls: list[tuple[tuple[str, str], ...]] = []
        self._delay_s = delay_s
        self._error = error
        self._lock = threading.Lock()

    def speak(self, segments: Sequence[SpeechSegment]) -> SynthesizedSpeech:
        with self._lock:
            self.calls.append(tuple((s.language, s.text) for s in segments))
        if self._delay_s:
            time.sleep(self._delay_s)
        if self._error is not None:
            raise self._error
        t = np.arange(TONE_RATE // 10) / TONE_RATE
        tone = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
        return SynthesizedSpeech(AudioClip(tone, TONE_RATE), 0.0)


class FakeSpeechToText:
    """In-memory STT fake returning a fixed transcript (or raising an error)."""

    def __init__(
        self,
        text: str = "Ich sehe den Hund.",
        *,
        backend: str = "fake",
        error: Exception | None = None,
    ) -> None:
        self.calls: list[AudioClip] = []
        self._text = text
        self._backend = backend
        self._error = error

    def transcribe(self, clip: AudioClip) -> Transcript:
        require_stt_sample_rate(clip)
        self.calls.append(clip)
        if self._error is not None:
            raise self._error
        return Transcript(
            text=self._text,
            words=(),
            backend=self._backend,
            inference_s=0.01,
            audio_s=clip.duration_s,
        )
