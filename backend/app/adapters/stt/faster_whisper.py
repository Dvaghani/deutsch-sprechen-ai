"""faster-whisper (int8, CPU) speech-to-text, kept as a comparison backend.

One adapter serves every model size: the caller says which model folder to load and which backend
name to report.
"""

import logging
import time
from pathlib import Path

from faster_whisper import WhisperModel

from app.ports.speech import (
    AudioClip,
    ModelNotFoundError,
    Transcript,
    WordTiming,
    require_stt_sample_rate,
)

logger = logging.getLogger(__name__)

REQUIRED_FILES = ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt")
LANGUAGE = "de"


class FasterWhisperSpeechToText:
    """Loads the model once in the constructor; ``transcribe`` is blocking.

    ``backend_name`` is reported in each transcript (for example ``whisper``).
    Decoding is configured for the least "correction" of learner errors: greedy (temperature 0),
    no initial prompt and no conditioning on previous text.
    """

    def __init__(self, backend_name: str, model_dir: Path, threads: int) -> None:
        self._backend_name = backend_name
        for name in REQUIRED_FILES:
            if not (model_dir / name).is_file():
                raise ModelNotFoundError(model_dir / name)
        started = time.perf_counter()
        self._model = WhisperModel(
            str(model_dir), device="cpu", compute_type="int8", cpu_threads=threads
        )
        logger.info("Loaded %s in %.2f s", backend_name, time.perf_counter() - started)

    def transcribe(self, clip: AudioClip) -> Transcript:
        require_stt_sample_rate(clip)
        started = time.perf_counter()
        # ``segments`` is a lazy generator: the decoding happens while it is consumed.
        segments, _info = self._model.transcribe(
            clip.samples,
            language=LANGUAGE,
            word_timestamps=True,
            condition_on_previous_text=False,
            temperature=0.0,
            initial_prompt=None,
        )
        segment_list = list(segments)
        inference_s = time.perf_counter() - started
        words = tuple(
            WordTiming(word.word.strip(), word.start, word.end)
            for segment in segment_list
            for word in (segment.words or [])
            if word.word.strip()
        )
        text = " ".join(segment.text.strip() for segment in segment_list).strip()
        return Transcript(
            text=text,
            words=words,
            backend=self._backend_name,
            inference_s=inference_s,
            audio_s=clip.duration_s,
        )
