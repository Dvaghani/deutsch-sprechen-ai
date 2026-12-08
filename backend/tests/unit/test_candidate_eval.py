import pytest

from app.domain.candidate_eval import (
    CORRECTED_INDEX,
    SPOKEN_INDEX,
    ScoredClip,
    balanced_accuracy,
    corrected_sentence,
    margin_row,
    margin_table,
    summarize,
)
from app.domain.stt_eval import ClipSpec, Mistake
from app.ports.speech import CandidateScores


def spec(text: str, index: int, wrong: str, right: str) -> ClipSpec:
    return ClipSpec(text=text, mistakes=(Mistake(index=index, wrong=wrong, right=right),))


@pytest.mark.parametrize(
    ("text", "index", "wrong", "right", "expected"),
    [
        ("Ich habe ein Hund zu Hause.", 2, "ein", "einen", "Ich habe einen Hund zu Hause."),
        ("Ein Hund schläft.", 0, "ein", "einen", "Einen Hund schläft."),
        ("Ich habe ein Hund.", 3, "hund", "Hund", "Ich habe ein Hund."),
        ("Wo sind mein Schlüssel?", 2, "mein", "meine", "Wo sind meine Schlüssel?"),
        (
            'Er sagt: "Ich bin müde", aber nein.',
            4,
            "müde",
            "müder",
            'Er sagt: "Ich bin müder", aber nein.',
        ),
        ("ICH HABE EIN HUND", 2, "ein", "einen", "ICH HABE EINEN HUND"),
        ("Wir spielen im Café.", 3, "café", "Cafe", "Wir spielen im Cafe."),
    ],
)
def test_corrected_sentence_replaces_the_wrong_word_only(
    text: str, index: int, wrong: str, right: str, expected: str
) -> None:
    assert corrected_sentence(spec(text, index, wrong, right)) == expected


def test_corrected_sentence_counts_words_like_normalize_words() -> None:
    # "geht's" is one word for normalize_words; hyphen and comma split words.
    clip = spec("Wie geht's, mein-Freund ein Hund", 4, "ein", "einen")
    assert corrected_sentence(clip) == "Wie geht's, mein-Freund einen Hund"


def test_corrected_sentence_fails_loudly_when_the_index_points_elsewhere() -> None:
    clip = spec("Ich habe ein Hund.", 2, "ein", "einen")
    broken = ClipSpec.model_construct(
        text="Ich habe ein Hund.", mistakes=(Mistake(index=1, wrong="ein", right="einen"),)
    )
    assert corrected_sentence(clip).endswith("Hund.")
    with pytest.raises(ValueError, match="is not 'ein'"):
        corrected_sentence(broken)


def scored(
    name: str, expected: int, spoken: float, corrected: float, seconds: float = 1.0
) -> ScoredClip:
    return ScoredClip(name, expected, (spoken, corrected), seconds, seconds / 2)


def test_scored_clip_pick_margin_and_correctness() -> None:
    clip = scored("01", SPOKEN_INDEX, -3.0, -5.5)
    assert clip.picked == SPOKEN_INDEX
    assert clip.margin == pytest.approx(2.5)
    assert clip.correct
    assert not scored("02", CORRECTED_INDEX, -3.0, -5.5).correct


def test_summarize_reports_accuracy_margin_and_timing() -> None:
    clips = [
        scored("01", SPOKEN_INDEX, -1.0, -4.0, seconds=1.0),
        scored("02", SPOKEN_INDEX, -6.0, -2.0, seconds=3.0),
    ]
    summary = summarize(clips)
    assert summary.clips == 2
    assert summary.accuracy == 0.5
    assert summary.mean_margin == pytest.approx(3.5)
    assert summary.mean_inference_s == pytest.approx(2.0)
    assert summary.max_inference_s == 3.0


def test_summarize_rejects_an_empty_set() -> None:
    with pytest.raises(ValueError, match="empty"):
        summarize([])


def test_balanced_accuracy_is_the_mean_of_real_and_control() -> None:
    real = [scored("a", SPOKEN_INDEX, -1.0, -2.0), scored("b", SPOKEN_INDEX, -2.0, -1.0)]
    control = [scored("c", CORRECTED_INDEX, -2.0, -1.0), scored("d", CORRECTED_INDEX, -2.0, -1.0)]
    assert balanced_accuracy(real, control) == pytest.approx(0.75)


def test_margin_row_counts_low_margin_picks_as_unsure() -> None:
    clips = [
        scored("a", SPOKEN_INDEX, -1.0, -1.5),  # margin 0.5, right
        scored("b", SPOKEN_INDEX, -2.0, -1.0),  # margin 1.0, wrong
        scored("c", SPOKEN_INDEX, -1.0, -6.0),  # margin 5.0, right
    ]
    row = margin_row(clips, 1.0)
    assert (row.confident, row.unsure) == (2, 1)
    assert row.confident_accuracy == 0.5
    assert row.unsure_rate == pytest.approx(1 / 3)


def test_margin_table_with_nothing_confident_has_no_accuracy() -> None:
    rows = margin_table([scored("a", SPOKEN_INDEX, -1.0, -1.5)], thresholds=(0.0, 10.0))
    assert rows[0].confident_accuracy == 1.0
    assert rows[1].confident_accuracy is None
    assert rows[1].unsure_rate == 1.0


def test_candidate_scores_best_and_margin() -> None:
    scores = CandidateScores((-5.0, -2.0, -3.5), inference_s=0.5, encoder_s=0.2)
    assert scores.best_index == 1
    assert scores.margin == pytest.approx(1.5)


def test_candidate_scores_single_candidate_and_tie() -> None:
    assert CandidateScores((-1.0,), 0.1, 0.1).margin == float("inf")
    assert CandidateScores((-1.0, -1.0), 0.1, 0.1).best_index == 0


def test_candidate_scores_needs_a_candidate() -> None:
    with pytest.raises(ValueError, match="at least one"):
        CandidateScores((), 0.1, 0.1)
