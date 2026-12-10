"""Candidate scoring with a CTC acoustic model that has no language model (ONNX Runtime).

Where an ASR decoder's internal language model drags a learner's wrong grammar toward correct
German, a plain CTC model reports what the audio contains. The scorer is configured with the
model file, the vocabulary, whether to normalise the waveform and a function that turns a
candidate sentence into token ids. The model runs once per clip; every candidate is then scored
with the CTC forward algorithm on the same log-probabilities. The model is loaded once in the
constructor; ``score`` is blocking.
"""

import logging
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np
import numpy.typing as npt
import onnxruntime as ort

from app.domain.ctc import ctc_log_likelihood, greedy_decode, log_softmax
from app.domain.ctc_targets import CtcTargets
from app.ports.speech import (
    AudioClip,
    CandidateScores,
    CandidateTokenizationError,
    ModelNotFoundError,
    require_stt_sample_rate,
)

logger = logging.getLogger(__name__)

NORMALIZATION_EPSILON = 1e-7  # same as the Hugging Face Wav2Vec2 feature extractor
ORT_ALLOW_SPINNING = "session.intra_op.allow_spinning"

FloatArray = npt.NDArray[np.float32]
TextToTargets = Callable[[str], CtcTargets]


@dataclass(frozen=True)
class CtcModelConfig:
    name: str
    model_path: Path
    vocab: Mapping[str, int]
    blank_id: int
    normalize_waveform: bool
    text_to_targets: TextToTargets


class LogitsSession(Protocol):
    """The slice of an ONNX Runtime session the scorer uses (lets tests supply a fake)."""

    def get_inputs(self) -> Sequence[Any]: ...

    def run(self, output_names: None, input_feed: dict[str, FloatArray]) -> Sequence[Any]: ...


class CtcCandidateScorer:
    def __init__(self, config: CtcModelConfig, session: LogitsSession) -> None:
        self._session = session
        self._input_name: str = session.get_inputs()[0].name
        self._config = config
        self._pieces = {index: piece for piece, index in config.vocab.items()}

    @classmethod
    def load(cls, config: CtcModelConfig, threads: int) -> "CtcCandidateScorer":
        """Open the ONNX model of ``config`` once (CPU) and wrap it."""
        if not config.model_path.is_file():
            raise ModelNotFoundError(config.model_path)
        started = time.perf_counter()
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        # Idle worker threads sleep instead of spinning, so a finished scoring run does not keep
        # CPU cores busy while the next step (the tutor LLM subprocess) starts.
        options.add_session_config_entry(ORT_ALLOW_SPINNING, "0")
        session = ort.InferenceSession(
            str(config.model_path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        logger.info("Loaded CTC scorer %s in %.2f s", config.name, time.perf_counter() - started)
        return cls(config, session)

    @property
    def name(self) -> str:
        return self._config.name

    def targets(self, text: str) -> CtcTargets:
        """The token ids (and dropped symbols) a candidate sentence is scored as."""
        return self._config.text_to_targets(text)

    def pieces(self, ids: Sequence[int]) -> list[str]:
        """Vocabulary pieces for token ids (for showing targets and decodings)."""
        return [self._pieces[index] for index in ids]

    def log_probs(self, clip: AudioClip) -> FloatArray:
        """Per-frame log-probabilities ``[T, V]`` for one clip."""
        require_stt_sample_rate(clip)
        waveform = clip.samples.astype(np.float32, copy=False)
        if self._config.normalize_waveform:
            waveform = (waveform - waveform.mean()) / np.sqrt(
                waveform.var() + NORMALIZATION_EPSILON
            )
        logits = self._session.run(None, {self._input_name: waveform[None, :]})[0]
        return np.asarray(log_softmax(np.asarray(logits[0], dtype=np.float32)), dtype=np.float32)

    def decode(self, clip: AudioClip) -> list[str]:
        """Free greedy decoding: the vocabulary pieces the model hears, without any candidate."""
        return self.pieces(greedy_decode(self.log_probs(clip), self._config.blank_id))

    def score(self, clip: AudioClip, candidates: Sequence[str]) -> CandidateScores:
        if not candidates:
            raise ValueError("score needs at least one candidate")
        all_targets = [self.targets(candidate) for candidate in candidates]
        for position, targets in enumerate(all_targets):
            if not targets.ids:
                raise CandidateTokenizationError(
                    f"candidate {position} has no tokens the {self.name} model can represent"
                )
            if targets.oov:
                logger.warning(
                    "%s: candidate %d dropped %d unrepresentable symbols",
                    self.name,
                    position,
                    len(targets.oov),
                )
        started = time.perf_counter()
        log_probs = self.log_probs(clip)
        encoder_s = time.perf_counter() - started
        likelihoods = tuple(
            ctc_log_likelihood(log_probs, targets.ids, self._config.blank_id)
            for targets in all_targets
        )
        return CandidateScores(likelihoods, time.perf_counter() - started, encoder_s)
