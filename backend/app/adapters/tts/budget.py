"""A daily cap on the characters sent to the billed text-to-speech service (public mode)."""

import logging
from collections.abc import Sequence

from app.domain.quota import DailyQuota
from app.domain.speech_markup import SpeechSegment
from app.ports.speech import MultilingualSpeaker, SynthesizedSpeech

logger = logging.getLogger(__name__)

TTS_QUOTA_KEY = "tts_chars"


class TtsBudgetExhaustedError(Exception):
    """Today's global text-to-speech character budget is used up."""


class _BudgetedSpeaker:
    """Refuses to synthesise once the day's characters are spent. Cache hits never reach it, so
    only real (billed) synthesis counts."""

    def __init__(self, inner: MultilingualSpeaker, quota: DailyQuota, limit: int) -> None:
        self._inner = inner
        self._quota = quota
        self._limit = limit

    def speak(self, segments: Sequence[SpeechSegment]) -> SynthesizedSpeech:
        if self._quota.used(TTS_QUOTA_KEY) >= self._limit:
            logger.warning("daily TTS character budget (%d) is used up", self._limit)
            raise TtsBudgetExhaustedError
        speech = self._inner.speak(segments)
        self._quota.add(TTS_QUOTA_KEY, sum(len(segment.text) for segment in segments))
        return speech


class TtsBudget:
    """Wraps speakers with the daily cap when enabled (public mode); passes them through if not."""

    def __init__(self, quota: DailyQuota, limit: int, *, enabled: bool) -> None:
        self._quota = quota
        self._limit = limit
        self._enabled = enabled

    def wrap(self, speaker: MultilingualSpeaker | None) -> MultilingualSpeaker | None:
        if speaker is None or not self._enabled:
            return speaker
        return _BudgetedSpeaker(speaker, self._quota, self._limit)
