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


def join_segment_clips(
    segments: Sequence[SpeechSegment],
    clips: Sequence[AudioClip],
    *,
    pause_s: float = DEFAULT_LANGUAGE_PAUSE_S,
    output_sample_rate: int | None = None,
) -> AudioClip:
    """Concatenate per-segment clips, inserting ``pause_s`` whenever the language switches.

    Clips are resampled to the highest sample rate present (or ``output_sample_rate``) so nothing
    is downsampled.
    """
    if len(segments) != len(clips):
        raise ValueError(
            f"segments and clips must have the same length ({len(segments)} != {len(clips)})"
        )
    if not clips:
        rate = output_sample_rate or FALLBACK_SAMPLE_RATE
        return AudioClip(np.zeros(0, dtype=np.float32), rate)
    rate = output_sample_rate or max(clip.sample_rate for clip in clips)
    parts: list[np.ndarray] = []
    for index, clip in enumerate(clips):
        if index > 0 and segments[index - 1].language != segments[index].language:
            parts.append(np.zeros(round(pause_s * rate), dtype=np.float32))
        parts.append(resample_linear(clip, rate).samples)
    samples = np.concatenate(parts).astype(np.float32, copy=False)
    return AudioClip(samples, rate)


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
        clip = join_segment_clips(
            segments,
            [result.audio for result in results],
            pause_s=self._pause_s,
            output_sample_rate=self._output_sample_rate,
        )
        return SynthesizedSpeech(clip, inference_s)
