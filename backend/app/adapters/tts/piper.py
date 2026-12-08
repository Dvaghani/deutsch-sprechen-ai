"""Piper text-to-speech with the Thorsten (medium) German voice."""

import logging
import time
from pathlib import Path

import numpy as np
from piper_tts import PiperVoice

from app.ports.speech import AudioClip, ModelNotFoundError, SynthesizedSpeech

logger = logging.getLogger(__name__)


class PiperTextToSpeech:
    """Loads the voice once in the constructor; ``synthesize`` is blocking."""

    def __init__(self, model_path: Path) -> None:
        config_path = model_path.with_suffix(".onnx.json")
        for path in (model_path, config_path):
            if not path.is_file():
                raise ModelNotFoundError(path)
        started = time.perf_counter()
        self._voice = PiperVoice.load(model_path, config_path=config_path)
        logger.info("Loaded Piper voice in %.2f s", time.perf_counter() - started)

    def synthesize(self, text: str) -> SynthesizedSpeech:
        started = time.perf_counter()
        chunks = list(self._voice.synthesize(text))
        inference_s = time.perf_counter() - started
        rate = self._voice.config.sample_rate
        if chunks:
            samples = np.concatenate([chunk.audio_float_array for chunk in chunks])
        else:
            samples = np.zeros(0, dtype=np.float32)
        return SynthesizedSpeech(
            audio=AudioClip(samples.astype(np.float32, copy=False).reshape(-1), rate),
            inference_s=inference_s,
        )
