"""Speech ports: speech-to-text and text-to-speech interfaces plus their value types.

Both ports are synchronous and blocking. Async callers run them in a worker thread.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np
import numpy.typing as npt

from app.domain.speech_markup import SpeechSegment

STT_SAMPLE_RATE = 16_000


class SpeechError(Exception):
    """Base class for speech adapter errors."""


class ModelNotFoundError(SpeechError):
    """A model file the adapter needs is missing on disk."""

    def __init__(self, path: object) -> None:
        super().__init__(f"Model file not found: {path}. Run `make models` to download it.")
        self.path = path


class UnknownBackendError(SpeechError):
    """The settings name a speech backend that has no adapter."""


class InvalidVoiceNameError(SpeechError):
    """A voice name is not a plain model name (it could point outside the models folder)."""


class MissingVoiceError(SpeechError):
    """A multilingual speaker was built without a voice for one of the languages."""


class UnsupportedAudioError(SpeechError):
    """The audio given to an adapter has a format the adapter does not accept."""


class SpeechCredentialsError(SpeechError):
    """A cloud speech backend has no usable credentials (missing, unreadable or malformed)."""


class SpeechAuthError(SpeechError):
    """A cloud speech service rejected the credentials or the account may not use the API."""


class SpeechQuotaError(SpeechError):
    """A cloud speech service refused the request because a quota or rate limit is used up."""


class SpeechNetworkError(SpeechError):
    """A cloud speech service could not be reached or did not answer in time."""


class CandidateTokenizationError(SpeechError):
    """A candidate sentence has nothing the model vocabulary can represent."""


@dataclass(frozen=True)
class AudioClip:
    """Mono float32 audio in [-1, 1] with its sample rate."""

    samples: npt.NDArray[np.float32]
    sample_rate: int

    def __post_init__(self) -> None:
        if self.samples.ndim != 1:
            raise ValueError(f"AudioClip needs 1-D mono samples, got {self.samples.ndim}-D")
        if self.samples.dtype != np.float32:
            raise ValueError(f"AudioClip needs float32 samples, got {self.samples.dtype}")
        if self.sample_rate <= 0:
            raise ValueError(f"Sample rate must be positive, got {self.sample_rate}")

    @property
    def duration_s(self) -> float:
        return len(self.samples) / self.sample_rate


@dataclass(frozen=True)
class WordTiming:
    word: str
    start_s: float
    end_s: float


@dataclass(frozen=True)
class Transcript:
    """Raw recognised text. ``words`` is empty when the model gives no timestamps."""

    text: str
    words: tuple[WordTiming, ...]
    backend: str
    inference_s: float
    audio_s: float

    @property
    def real_time_factor(self) -> float:
        """Inference seconds per audio second (below 1.0 is faster than real time)."""
        return self.inference_s / self.audio_s if self.audio_s > 0 else float("inf")


@dataclass(frozen=True)
class SynthesizedSpeech:
    audio: AudioClip
    inference_s: float


@dataclass(frozen=True)
class CandidateScores:
    """Log-likelihood log P(candidate | audio) for each candidate, in the order given.

    ``encoder_s`` is the share of ``inference_s`` spent on the audio encoder, which runs once per
    clip however many candidates there are.
    """

    log_likelihoods: tuple[float, ...]
    inference_s: float
    encoder_s: float

    def __post_init__(self) -> None:
        if not self.log_likelihoods:
            raise ValueError("CandidateScores needs at least one candidate")

    @property
    def best_index(self) -> int:
        """Index of the most likely candidate (the first one wins an exact tie)."""
        return max(range(len(self.log_likelihoods)), key=self.log_likelihoods.__getitem__)

    @property
    def margin(self) -> float:
        """Best minus second-best log-likelihood in nats; infinite with a single candidate."""
        if len(self.log_likelihoods) == 1:
            return float("inf")
        best, second = sorted(self.log_likelihoods, reverse=True)[:2]
        return best - second


class SpeechToText(Protocol):
    def transcribe(self, clip: AudioClip) -> Transcript:
        """Transcribe 16 kHz mono audio; raise ``UnsupportedAudioError`` for other rates."""
        ...


class CandidateScorer(Protocol):
    def score(self, clip: AudioClip, candidates: Sequence[str]) -> CandidateScores:
        """Score each candidate sentence against 16 kHz mono audio.

        Raise ``UnsupportedAudioError`` for other rates and ``SpeechError`` for a candidate the
        model cannot represent.
        """
        ...


class TextToSpeech(Protocol):
    def synthesize(self, text: str) -> SynthesizedSpeech:
        """Synthesise speech at the voice's native sample rate."""
        ...


class MultilingualSpeaker(Protocol):
    def speak(self, segments: Sequence[SpeechSegment]) -> SynthesizedSpeech:
        """Read the segments in order, each in its language's voice, as one clip."""
        ...


def require_stt_sample_rate(clip: AudioClip) -> None:
    """Raise ``UnsupportedAudioError`` unless the clip is at the STT sample rate."""
    if clip.sample_rate != STT_SAMPLE_RATE:
        raise UnsupportedAudioError(
            f"Speech-to-text needs {STT_SAMPLE_RATE} Hz audio, got {clip.sample_rate} Hz"
        )
