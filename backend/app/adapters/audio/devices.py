"""Microphone recording and speaker playback through ``sounddevice``."""

import logging
import queue

import numpy as np
import numpy.typing as npt
import sounddevice as sd

from app.adapters.audio.endpointer import Endpointer, EndpointerConfig, EndReason
from app.ports.speech import AudioClip, SpeechError

logger = logging.getLogger(__name__)

FRAME_QUEUE_TIMEOUT_S = 2.0


class AudioDeviceError(SpeechError):
    """The microphone or speaker could not be used."""


def record_until_silence(
    config: EndpointerConfig | None = None,
) -> tuple[AudioClip, EndReason]:
    """Record from the default microphone until the endpointer says stop (blocking)."""
    config = config or EndpointerConfig()
    endpointer = Endpointer(config)
    frames: list[npt.NDArray[np.float32]] = []
    pending: queue.Queue[npt.NDArray[np.float32]] = queue.Queue()

    def on_audio(
        indata: npt.NDArray[np.float32], _frames: int, _time: object, status: object
    ) -> None:
        if status:
            logger.warning("Audio input status: %s", status)
        pending.put(indata[:, 0].copy())

    try:
        with sd.InputStream(
            samplerate=config.sample_rate,
            channels=1,
            dtype="float32",
            blocksize=config.frame_samples,
            callback=on_audio,
        ):
            while True:
                try:
                    frame = pending.get(timeout=FRAME_QUEUE_TIMEOUT_S)
                except queue.Empty as exc:
                    raise AudioDeviceError("No audio arrived from the microphone") from exc
                frames.append(frame)
                if endpointer.process(frame):
                    break
    except sd.PortAudioError as exc:
        raise AudioDeviceError(f"Microphone error: {exc}") from exc
    reason = endpointer.reason
    if reason is None:
        raise AudioDeviceError("Recording stopped without an end reason")
    return AudioClip(np.concatenate(frames).astype(np.float32), config.sample_rate), reason


def play(clip: AudioClip) -> None:
    """Play a clip on the default output device and wait until it finishes (blocking)."""
    try:
        sd.play(clip.samples, clip.sample_rate)
        sd.wait()
    except sd.PortAudioError as exc:
        raise AudioDeviceError(f"Speaker error: {exc}") from exc
