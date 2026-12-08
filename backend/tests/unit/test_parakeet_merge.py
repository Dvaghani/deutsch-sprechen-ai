import pytest

from app.adapters.stt.parakeet import merge_tokens_to_words
from app.ports.speech import WordTiming


def test_subword_tokens_merge_into_words_with_timings() -> None:
    tokens = [" Ich", " habe", " einen", " H", "und", "."]
    stamps = [0.0, 0.24, 0.48, 0.64, 0.8, 0.96]
    words = merge_tokens_to_words(tokens, stamps)
    assert words == (
        WordTiming("Ich", 0.0, 0.24),
        WordTiming("habe", 0.24, 0.48),
        WordTiming("einen", 0.48, 0.64),
        WordTiming("Hund.", 0.64, pytest.approx(1.04)),  # type: ignore[arg-type]
    )


def test_sentencepiece_marker_is_accepted_as_word_start() -> None:
    words = merge_tokens_to_words(["▁ge", "he", "▁ich"], [0.0, 0.1, 0.4])
    assert [w.word for w in words] == ["gehe", "ich"]
    assert words[0].end_s == 0.4


def test_first_token_without_marker_starts_a_word() -> None:
    words = merge_tokens_to_words(["ab", "c"], [0.1, 0.2])
    assert [w.word for w in words] == ["abc"]


def test_empty_input_gives_no_words() -> None:
    assert merge_tokens_to_words([], []) == ()


def test_marker_only_tokens_are_skipped() -> None:
    assert [w.word for w in merge_tokens_to_words([" ", " ja"], [0.0, 0.1])] == ["ja"]


def test_mismatched_lengths_are_rejected() -> None:
    with pytest.raises(ValueError, match="timestamps"):
        merge_tokens_to_words([" a"], [])
