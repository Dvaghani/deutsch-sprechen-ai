"""Energy (RMS) end-of-speech detection. Pure logic: it sees frames, never devices."""

import math
from dataclasses import dataclass
from enum import StrEnum

import numpy as np
import numpy.typing as npt

SAMPLE_RATE = 16_000
FRAME_S = 0.03
CALIBRATION_S = 0.3
SPEECH_FACTOR = 3.0  # speech = RMS above this multiple of the noise floor
MIN_SPEECH_RMS = 0.01  # absolute lower bound for the threshold (a silent room has floor ~0)
ONSET_FRAMES = 3  # consecutive loud frames that count as speech starting
SILENCE_S = 1.2  # learners pause mid-sentence, so wait longer than for native speakers
MAX_S = 15.0
NO_SPEECH_TIMEOUT_S = 8.0


class EndReason(StrEnum):
    SILENCE = "silence"
    MAX_DURATION = "max_duration"
    NO_SPEECH = "no_speech"


@dataclass(frozen=True)
class EndpointerConfig:
    sample_rate: int = SAMPLE_RATE
    frame_s: float = FRAME_S
    calibration_s: float = CALIBRATION_S
    speech_factor: float = SPEECH_FACTOR
    min_speech_rms: float = MIN_SPEECH_RMS
    onset_frames: int = ONSET_FRAMES
    silence_s: float = SILENCE_S
    max_s: float = MAX_S
    no_speech_timeout_s: float = NO_SPEECH_TIMEOUT_S

    def __post_init__(self) -> None:
        positive = {
            "sample_rate": self.sample_rate,
            "frame_s": self.frame_s,
            "calibration_s": self.calibration_s,
            "speech_factor": self.speech_factor,
            "silence_s": self.silence_s,
            "max_s": self.max_s,
            "no_speech_timeout_s": self.no_speech_timeout_s,
        }
        for name, value in positive.items():
            if value <= 0:
                raise ValueError(f"{name} must be positive, got {value}")
        if self.onset_frames < 1:
            raise ValueError("onset_frames must be at least 1")
        if self.min_speech_rms < 0:
            raise ValueError("min_speech_rms must not be negative")

    @property
    def frame_samples(self) -> int:
        return round(self.sample_rate * self.frame_s)


def rms(frame: npt.NDArray[np.float32]) -> float:
    if frame.size == 0:
        return 0.0
    return float(math.sqrt(float(np.mean(np.square(frame, dtype=np.float64)))))


class Endpointer:
    """Feed fixed-size frames to ``process``; it returns True once the recording should stop.

    The first ``calibration_s`` seconds set the noise floor (median frame RMS) and are never
    treated as speech, so the learner should not start talking in that window.
    """

    def __init__(self, config: EndpointerConfig | None = None) -> None:
        self._config = config or EndpointerConfig()
        self._calibration_frames = max(1, round(self._config.calibration_s / self._config.frame_s))
        self._calibration_rms: list[float] = []
        self._threshold: float | None = None
        self._frames_seen = 0
        self._loud_run = 0
        self._speech_started = False
        self._quiet_frames = 0
        self._reason: EndReason | None = None

    @property
    def reason(self) -> EndReason | None:
        return self._reason

    @property
    def speech_started(self) -> bool:
        return self._speech_started

    @property
    def threshold(self) -> float | None:
        """The speech threshold once calibrated, else None."""
        return self._threshold

    @property
    def elapsed_s(self) -> float:
        return self._frames_seen * self._config.frame_s

    def process(self, frame: npt.NDArray[np.float32]) -> bool:
        if self._reason is not None:
            return True
        self._frames_seen += 1
        energy = rms(frame)
        if self._threshold is None:
            self._calibrate(energy)
        else:
            self._track_speech(energy, self._threshold)
        self._check_limits()
        return self._reason is not None

    def _calibrate(self, energy: float) -> None:
        self._calibration_rms.append(energy)
        if len(self._calibration_rms) >= self._calibration_frames:
            floor = float(np.median(self._calibration_rms))
            self._threshold = max(floor * self._config.speech_factor, self._config.min_speech_rms)

    def _track_speech(self, energy: float, threshold: float) -> None:
        loud = energy > threshold
        if not self._speech_started:
            self._loud_run = self._loud_run + 1 if loud else 0
            if self._loud_run >= self._config.onset_frames:
                self._speech_started = True
                self._quiet_frames = 0
            return
        self._quiet_frames = 0 if loud else self._quiet_frames + 1
        if self._quiet_frames * self._config.frame_s >= self._config.silence_s:
            self._reason = EndReason.SILENCE

    def _check_limits(self) -> None:
        if self._reason is not None:
            return
        if self.elapsed_s >= self._config.max_s:
            self._reason = EndReason.MAX_DURATION
        elif not self._speech_started and self.elapsed_s >= self._config.no_speech_timeout_s:
            self._reason = EndReason.NO_SPEECH
