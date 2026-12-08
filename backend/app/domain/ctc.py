"""CTC forward algorithm and greedy decoding. Pure numpy, no I/O.

``log_probs`` has shape ``[T, V]``: per-frame log-probabilities over the vocabulary, blank
included, each row already normalised (see ``log_softmax``). A target is a sequence of token ids
without blanks. The CTC likelihood sums the probability of every frame-by-frame path that
collapses to the target (merge repeated tokens, then drop blanks), so two equal labels in a row
need a blank frame between them.
"""

from collections.abc import Sequence

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.floating]
NEG_INF = float("-inf")


def log_softmax(logits: FloatArray) -> FloatArray:
    """Row-wise log-softmax over the last axis."""
    shifted = logits - logits.max(axis=-1, keepdims=True)
    return shifted - np.log(np.exp(shifted).sum(axis=-1, keepdims=True))


def _check_inputs(log_probs: FloatArray, targets: Sequence[int], blank_id: int) -> None:
    if log_probs.ndim != 2:
        raise ValueError(f"log_probs must be [T, V], got {log_probs.ndim}-D")
    vocab_size = log_probs.shape[1]
    if not 0 <= blank_id < vocab_size:
        raise ValueError(f"blank id {blank_id} is outside the vocabulary of {vocab_size}")
    for token in targets:
        if not 0 <= token < vocab_size or token == blank_id:
            raise ValueError(f"target token {token} is blank or outside the vocabulary")


def ctc_log_likelihood(log_probs: FloatArray, targets: Sequence[int], blank_id: int) -> float:
    """log P(targets | log_probs) by the CTC forward algorithm in log space.

    Returns ``-inf`` when no alignment exists (target longer than the frames allow). An empty
    target is the probability that every frame is blank.
    """
    _check_inputs(log_probs, targets, blank_id)
    frames = log_probs.shape[0]
    if not targets:
        return float(log_probs[:, blank_id].sum()) if frames else 0.0
    if frames == 0:
        return NEG_INF
    # Extended sequence: blank, y1, blank, y2, ..., yU, blank.
    extended = np.full(2 * len(targets) + 1, blank_id, dtype=np.int64)
    extended[1::2] = targets
    # Skipping the blank between s-2 and s is allowed unless both labels are equal.
    can_skip = np.zeros(len(extended), dtype=bool)
    can_skip[2:] = (extended[2:] != blank_id) & (extended[2:] != extended[:-2])

    emit = log_probs[:, extended]  # [T, S]
    alpha = np.full(len(extended), NEG_INF)
    alpha[0] = emit[0, 0]
    alpha[1] = emit[0, 1]
    for t in range(1, frames):
        stay = alpha
        step = np.concatenate(([NEG_INF], alpha[:-1]))
        skip = np.concatenate(([NEG_INF, NEG_INF], alpha[:-2]))
        skip = np.where(can_skip, skip, NEG_INF)
        alpha = np.logaddexp(np.logaddexp(stay, step), skip) + emit[t]
    return float(np.logaddexp(alpha[-1], alpha[-2]))


def greedy_decode(log_probs: FloatArray, blank_id: int) -> list[int]:
    """Best path: argmax per frame, merge repeats, drop blanks."""
    if log_probs.ndim != 2:
        raise ValueError(f"log_probs must be [T, V], got {log_probs.ndim}-D")
    best = log_probs.argmax(axis=-1)
    decoded: list[int] = []
    previous = -1
    for token in best.tolist():
        if token != previous and token != blank_id:
            decoded.append(token)
        previous = token
    return decoded
