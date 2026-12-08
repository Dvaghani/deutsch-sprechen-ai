"""Parakeet TDT 0.6B v3 (int8 ONNX) speech-to-text through ``onnx-asr``."""

import logging
import time
from collections.abc import Sequence
from pathlib import Path

import onnx_asr
import onnxruntime as ort

from app.ports.speech import (
    AudioClip,
    ModelNotFoundError,
    Transcript,
    WordTiming,
    require_stt_sample_rate,
)

logger = logging.getLogger(__name__)

BACKEND_NAME = "parakeet"
MODEL_NAME = "nemo-parakeet-tdt-0.6b-v3"
REQUIRED_FILES = (
    "encoder-model.int8.onnx",
    "decoder_joint-model.int8.onnx",
    "nemo128.onnx",
    "vocab.txt",
    "config.json",
)
# SentencePiece marks a word start with U+2581; onnx-asr turns it into a plain space.
WORD_START_MARKERS = (" ", "▁")
# Encoder frames are 80 ms (10 ms window step x subsampling 8). Used to end the last word.
FRAME_DURATION_S = 0.08


def merge_tokens_to_words(
    tokens: Sequence[str],
    timestamps: Sequence[float],
    last_token_duration_s: float = FRAME_DURATION_S,
) -> tuple[WordTiming, ...]:
    """Merge sub-word tokens into words.

    A token starting with a word-start marker opens a new word; other tokens extend the current
    one. A word starts at its first token's timestamp and ends where the next word starts (the
    last word ends one frame after its last token).
    """
    if len(tokens) != len(timestamps):
        raise ValueError(f"{len(tokens)} tokens but {len(timestamps)} timestamps")
    pieces: list[tuple[str, float, float]] = []  # text, start, start of last token
    for token, stamp in zip(tokens, timestamps, strict=True):
        starts_word = token.startswith(WORD_START_MARKERS)
        text = token.lstrip("".join(WORD_START_MARKERS))
        if not text:
            continue
        if starts_word or not pieces:
            pieces.append((text, stamp, stamp))
        else:
            word, start, _ = pieces[-1]
            pieces[-1] = (word + text, start, stamp)
    words: list[WordTiming] = []
    for index, (text, start, last_stamp) in enumerate(pieces):
        if index + 1 < len(pieces):
            end = max(pieces[index + 1][1], last_stamp)
        else:
            end = last_stamp + last_token_duration_s
        words.append(WordTiming(text, start, end))
    return tuple(words)


class ParakeetSpeechToText:
    """Loads the model once in the constructor; ``transcribe`` is blocking."""

    def __init__(self, model_dir: Path, threads: int) -> None:
        for name in REQUIRED_FILES:
            if not (model_dir / name).is_file():
                raise ModelNotFoundError(model_dir / name)
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        started = time.perf_counter()
        self._model = onnx_asr.load_model(
            MODEL_NAME,
            model_dir,
            quantization="int8",
            sess_options=options,
            providers=["CPUExecutionProvider"],
        ).with_timestamps()
        logger.info("Loaded Parakeet in %.2f s", time.perf_counter() - started)

    def transcribe(self, clip: AudioClip) -> Transcript:
        require_stt_sample_rate(clip)
        started = time.perf_counter()
        result = self._model.recognize(clip.samples, sample_rate=16_000)
        inference_s = time.perf_counter() - started
        words: tuple[WordTiming, ...] = ()
        if result.tokens is not None and result.timestamps is not None:
            words = merge_tokens_to_words(result.tokens, result.timestamps)
        return Transcript(
            text=result.text.strip(),
            words=words,
            backend=BACKEND_NAME,
            inference_s=inference_s,
            audio_s=clip.duration_s,
        )
