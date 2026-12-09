"""English read by a German Piper voice: English phonemes, mapped, spoken with a German accent."""

import logging
import time
from pathlib import Path

import numpy as np
from piper_tts import PiperVoice, SynthesisConfig

from app.domain.phoneme_mapping import map_phonemes
from app.ports.speech import AudioClip, ModelNotFoundError, SynthesizedSpeech

logger = logging.getLogger(__name__)


def _load(model_path: Path) -> PiperVoice:
    config_path = model_path.with_suffix(".onnx.json")
    for path in (model_path, config_path):
        if not path.is_file():
            raise ModelNotFoundError(path)
    return PiperVoice.load(model_path, config_path=config_path)


class AccentedPiperTextToSpeech:
    """Implements ``TextToSpeech``. Style option: less intelligible than a native English voice.

    The English voice only phonemizes (espeak English); the German voice synthesizes the mapped
    phonemes. Both load once in the constructor; ``synthesize`` is blocking.
    """

    def __init__(
        self, german_model_path: Path, phonemizer_model_path: Path, deterministic: bool = False
    ) -> None:
        started = time.perf_counter()
        self._german = _load(german_model_path)
        self._phonemizer = _load(phonemizer_model_path)
        self._synthesis_config = (
            SynthesisConfig(noise_scale=0.0, noise_w_scale=0.0) if deterministic else None
        )
        self._voice_phonemes = frozenset(self._german.config.phoneme_id_map)
        logger.info("Loaded accented Piper voice in %.2f s", time.perf_counter() - started)

    def synthesize(self, text: str) -> SynthesizedSpeech:
        started = time.perf_counter()
        chunks: list[np.ndarray] = []
        for sentence in self._phonemizer.phonemize(text):
            mapped = map_phonemes(sentence, self._voice_phonemes)
            if mapped.unmapped:
                logger.debug("Dropped unmapped phonemes: %s", "".join(sorted(set(mapped.unmapped))))
            if not mapped.phonemes:
                continue
            ids = self._german.phonemes_to_ids(list(mapped.phonemes))
            audio = self._german.phoneme_ids_to_audio(ids, self._synthesis_config)
            chunks.append(np.asarray(audio, dtype=np.float32).reshape(-1))
        inference_s = time.perf_counter() - started
        samples = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
        return SynthesizedSpeech(
            audio=AudioClip(
                samples.astype(np.float32, copy=False), self._german.config.sample_rate
            ),
            inference_s=inference_s,
        )
