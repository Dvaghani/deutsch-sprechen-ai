import itertools
import math

import numpy as np
import pytest

from app.domain.ctc import ctc_log_likelihood, greedy_decode, log_softmax

BLANK = 0


def brute_force(log_probs: np.ndarray, targets: list[int]) -> float:
    """Sum the probability of every path over all frames that collapses to the target."""
    frames, vocab = log_probs.shape
    total = 0.0
    for path in itertools.product(range(vocab), repeat=frames):
        collapsed = [token for token, _ in itertools.groupby(path) if token != BLANK]
        if collapsed == targets:
            total += math.exp(sum(log_probs[t, token] for t, token in enumerate(path)))
    return math.log(total) if total > 0 else -math.inf


def random_log_probs(rng: np.random.Generator, frames: int, vocab: int) -> np.ndarray:
    return log_softmax(rng.normal(size=(frames, vocab)))


def test_single_frame_single_label_is_that_labels_probability() -> None:
    log_probs = np.log(np.array([[0.2, 0.5, 0.3]]))
    assert ctc_log_likelihood(log_probs, [1], BLANK) == pytest.approx(math.log(0.5))


def test_two_frames_one_label_sums_three_alignments() -> None:
    # Paths for target [1] over two frames: (1,1), (0,1), (1,0).
    probs = np.array([[0.3, 0.7], [0.4, 0.6]])
    expected = 0.7 * 0.6 + 0.3 * 0.6 + 0.7 * 0.4
    assert ctc_log_likelihood(np.log(probs), [1], BLANK) == pytest.approx(math.log(expected))


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("targets", [[1], [1, 2], [2, 1], [1, 1], [1, 2, 1], [2, 2, 2]])
def test_matches_brute_force_enumeration(seed: int, targets: list[int]) -> None:
    rng = np.random.default_rng(seed)
    log_probs = random_log_probs(rng, frames=6, vocab=3)
    assert ctc_log_likelihood(log_probs, targets, BLANK) == pytest.approx(
        brute_force(log_probs, targets)
    )


def test_repeated_label_needs_a_blank_between_the_copies() -> None:
    log_probs = np.log(np.full((2, 2), 0.5))
    assert ctc_log_likelihood(log_probs, [1, 1], BLANK) == -math.inf
    three_frames = np.log(np.full((3, 2), 0.5))
    # Only path: 1, blank, 1.
    assert ctc_log_likelihood(three_frames, [1, 1], BLANK) == pytest.approx(math.log(0.125))


def test_empty_target_is_the_probability_of_all_blanks() -> None:
    log_probs = np.log(np.array([[0.6, 0.4], [0.9, 0.1], [0.5, 0.5]]))
    assert ctc_log_likelihood(log_probs, [], BLANK) == pytest.approx(math.log(0.6 * 0.9 * 0.5))


def test_empty_target_with_no_frames_is_certain() -> None:
    assert ctc_log_likelihood(np.zeros((0, 3)), [], BLANK) == 0.0


def test_target_longer_than_frames_is_minus_infinity_without_warnings() -> None:
    log_probs = random_log_probs(np.random.default_rng(0), frames=2, vocab=4)
    with np.errstate(all="raise"):
        assert ctc_log_likelihood(log_probs, [1, 2, 3], BLANK) == -math.inf
        assert ctc_log_likelihood(np.zeros((0, 4)), [1], BLANK) == -math.inf


def test_blank_may_be_a_non_zero_id() -> None:
    probs = np.array([[0.3, 0.7], [0.4, 0.6]])[:, ::-1]  # blank now id 1
    expected = 0.7 * 0.6 + 0.3 * 0.6 + 0.7 * 0.4
    assert ctc_log_likelihood(np.log(probs), [0], blank_id=1) == pytest.approx(math.log(expected))


@pytest.mark.parametrize(("targets", "blank"), [([0], 0), ([3], 0), ([-1], 0), ([1], 5), ([1], -1)])
def test_rejects_blank_or_out_of_vocabulary_ids(targets: list[int], blank: int) -> None:
    with pytest.raises(ValueError, match=r"blank|vocabulary"):
        ctc_log_likelihood(np.zeros((4, 3)), targets, blank)


def test_rejects_non_matrix_input() -> None:
    with pytest.raises(ValueError, match="T, V"):
        ctc_log_likelihood(np.zeros(5), [1], BLANK)


def test_log_softmax_rows_sum_to_one_and_survive_large_logits() -> None:
    result = log_softmax(np.array([[1000.0, 1001.0, 999.0], [0.0, 0.0, 0.0]]))
    assert np.exp(result).sum(axis=1) == pytest.approx([1.0, 1.0])
    assert np.isfinite(result).all()


def test_greedy_decode_merges_repeats_and_drops_blanks() -> None:
    best = [1, 1, 0, 1, 2, 2, 0, 0, 3]
    log_probs = np.log(np.eye(4)[best] * 0.9 + 0.025)
    assert greedy_decode(log_probs, BLANK) == [1, 1, 2, 3]
