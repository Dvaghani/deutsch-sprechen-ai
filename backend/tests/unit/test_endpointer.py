import numpy as np
import pytest

from app.adapters.audio.endpointer import Endpointer, EndpointerConfig, EndReason, rms

CONFIG = EndpointerConfig(
    frame_s=0.1,
    calibration_s=0.3,
    silence_s=1.2,
    max_s=10.0,
    no_speech_timeout_s=3.0,
    onset_frames=2,
)
FRAME = CONFIG.frame_samples


def frame(level: float) -> np.ndarray:
    return np.full(FRAME, level, dtype=np.float32)


def feed(endpointer: Endpointer, level: float, count: int) -> bool:
    done = False
    for _ in range(count):
        done = endpointer.process(frame(level))
        if done:
            break
    return done


def test_rms_of_constant_signal_is_its_magnitude() -> None:
    assert rms(frame(0.5)) == pytest.approx(0.5)
    assert rms(np.zeros(0, dtype=np.float32)) == 0.0


def test_stops_after_silence_following_speech() -> None:
    endpointer = Endpointer(CONFIG)
    assert not feed(endpointer, 0.001, 3)  # calibration
    assert not feed(endpointer, 0.3, 5)  # speech
    assert endpointer.speech_started
    assert not feed(endpointer, 0.001, 11)  # 1.1 s quiet: still waiting
    assert feed(endpointer, 0.001, 1)  # 1.2 s quiet: done
    assert endpointer.reason is EndReason.SILENCE


def test_short_pause_inside_speech_does_not_end_the_turn() -> None:
    endpointer = Endpointer(CONFIG)
    feed(endpointer, 0.001, 3)
    feed(endpointer, 0.3, 4)
    assert not feed(endpointer, 0.001, 8)  # 0.8 s pause
    assert not feed(endpointer, 0.3, 4)  # speech resumes, silence counter resets
    assert not feed(endpointer, 0.001, 11)
    assert endpointer.reason is None


def test_no_speech_timeout() -> None:
    endpointer = Endpointer(CONFIG)
    assert feed(endpointer, 0.001, 30)
    assert endpointer.reason is EndReason.NO_SPEECH
    assert not endpointer.speech_started


def test_max_duration_caps_continuous_speech() -> None:
    endpointer = Endpointer(CONFIG)
    feed(endpointer, 0.001, 3)
    assert feed(endpointer, 0.3, 200)
    assert endpointer.reason is EndReason.MAX_DURATION
    assert endpointer.elapsed_s == pytest.approx(10.0)


def test_calibration_frames_are_never_treated_as_speech() -> None:
    endpointer = Endpointer(CONFIG)
    feed(endpointer, 0.3, 3)  # loud from the start: becomes the noise floor
    assert not endpointer.speech_started
    assert endpointer.threshold == pytest.approx(0.9)


def test_single_loud_blip_below_onset_count_is_not_speech() -> None:
    endpointer = Endpointer(CONFIG)
    feed(endpointer, 0.001, 3)
    feed(endpointer, 0.3, 1)
    feed(endpointer, 0.001, 1)
    feed(endpointer, 0.3, 1)
    assert not endpointer.speech_started


def test_quiet_room_uses_the_absolute_minimum_threshold() -> None:
    endpointer = Endpointer(CONFIG)
    feed(endpointer, 0.0, 3)
    assert endpointer.threshold == pytest.approx(CONFIG.min_speech_rms)


def test_process_after_finish_keeps_reporting_done() -> None:
    endpointer = Endpointer(CONFIG)
    feed(endpointer, 0.001, 30)
    assert endpointer.process(frame(0.3))
    assert endpointer.reason is EndReason.NO_SPEECH


@pytest.mark.parametrize(
    "overrides",
    [{"silence_s": 0.0}, {"max_s": -1.0}, {"sample_rate": 0}, {"onset_frames": 0}],
)
def test_invalid_config_is_rejected(overrides: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        EndpointerConfig(**overrides)  # type: ignore[arg-type]
