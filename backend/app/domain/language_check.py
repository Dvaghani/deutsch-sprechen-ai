"""Detect a transcript that is probably not German (the model drifted into another language)."""

MAX_EDIT_DISTANCE = 2
CHARS_PER_ALLOWED_EDIT = 3  # a word may differ by one edit per 3 characters, up to the maximum
MIN_GERMAN_SHARE = 0.3


def edit_distance(a: str, b: str) -> int:
    """Levenshtein distance between two words."""
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, start=1):
        current = [i]
        for j, char_b in enumerate(b, start=1):
            current.append(
                min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (char_a != char_b))
            )
        previous = current
    return previous[-1]


def is_near(heard: str, expected: str) -> bool:
    """Equal, or within the allowed edits.

    The allowance grows with word length (one edit per 3 characters, at most
    ``MAX_EDIT_DISTANCE``), so short words such as "i" or "a" do not match "ich" or "ein".
    """
    allowed = min(MAX_EDIT_DISTANCE, max(len(heard), len(expected)) // CHARS_PER_ALLOWED_EDIT)
    return edit_distance(heard, expected) <= allowed


def reference_share(reference_words: list[str], hypothesis_words: list[str]) -> float:
    """Fraction of hypothesis words equal or near-equal to some reference word.

    "Near" is defined by ``is_near`` (edit distance scaled by word length, at most 2).
    Returns 1.0 for an empty hypothesis (nothing was said in another language).
    """
    if not hypothesis_words:
        return 1.0
    close = sum(any(is_near(heard, word) for word in reference_words) for heard in hypothesis_words)
    return close / len(hypothesis_words)


def is_non_german(reference_words: list[str], hypothesis_words: list[str]) -> bool:
    """True when fewer than ``MIN_GERMAN_SHARE`` of the heard words resemble the expected sentence.

    A heuristic for eval reports only. The expected sentence is German, so a transcript whose
    words mostly look nothing like it is either another language (the model drifted) or garbage.
    Ordinary learner-error and small recognition slips stay far above the threshold, because
    most words of the sentence are still heard correctly.
    """
    return reference_share(reference_words, hypothesis_words) < MIN_GERMAN_SHARE
