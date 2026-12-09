"""Speak mixed-language text by routing each segment to its language's voice."""

import logging
from collections.abc import Mapping, Sequence

import numpy as np

from app.adapters.audio.resample import resample_linear
from app.domain.speech_markup import SPEECH_LANGUAGES, SpeechLanguage, SpeechSegment
from app.ports.speech import (
    AudioClip,
    MissingVoiceError,
    SynthesizedSpeech,
    TextToSpeech,
)

logger = logging.getLogger(__name__)

DEFAULT_LANGUAGE_PAUSE_S = 0.45  # voices hand over at sentence boundaries
FALLBACK_SAMPLE_RATE = 22_050  # only for an empty result, when no voice ran to give a rate


class RoutedSpeaker:
    """Implements ``MultilingualSpeaker`` over one ``TextToSpeech`` voice per language.

    The output rate is the highest rate any segment came out at (so nothing is downsampled),
    or ``output_sample_rate`` when given. A short pause is inserted where the language changes.
    """

    def __init__(
        self,
        voices: Mapping[SpeechLanguage, TextToSpeech],
        pause_s: float = DEFAULT_LANGUAGE_PAUSE_S,
        output_sample_rate: int | None = None,
    ) -> None:
        missing = [language for language in SPEECH_LANGUAGES if language not in voices]
        if missing:
            raise MissingVoiceError(f"No voice configured for language(s): {', '.join(missing)}")
        if pause_s < 0:
            raise ValueError(f"Pause must not be negative, got {pause_s}")
        if output_sample_rate is not None and output_sample_rate <= 0:
            raise ValueError(f"Output sample rate must be positive, got {output_sample_rate}")
        self._voices = dict(voices)
        self._pause_s = pause_s
        self._output_sample_rate = output_sample_rate

    def speak(self, segments: Sequence[SpeechSegment]) -> SynthesizedSpeech:
        results = [self._voices[segment.language].synthesize(segment.text) for segment in segments]
        inference_s = sum(result.inference_s for result in results)
        if not results:
            rate = self._output_sample_rate or FALLBACK_SAMPLE_RATE
            return SynthesizedSpeech(AudioClip(np.zeros(0, dtype=np.float32), rate), inference_s)
        rate = self._output_sample_rate or max(r.audio.sample_rate for r in results)
        parts: list[np.ndarray] = []
        for index, result in enumerate(results):
            if index > 0 and segments[index - 1].language != segments[index].language:
                parts.append(np.zeros(round(self._pause_s * rate), dtype=np.float32))
            parts.append(resample_linear(result.audio, rate).samples)
        samples = np.concatenate(parts).astype(np.float32, copy=False)
        return SynthesizedSpeech(AudioClip(samples, rate), inference_s)
