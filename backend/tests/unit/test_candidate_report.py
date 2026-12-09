import pytest

from app.domain.candidate_eval import CORRECTED_INDEX, SPOKEN_INDEX, ScoredClip
from app.domain.candidate_report import (
    SET_A,
    SET_B,
    ScorerRun,
    balanced_for,
    comparison_table,
)


def clip(expected: int, picked: int, margin: float = 2.0, forward: float = 1.0) -> ScoredClip:
    likelihoods = (0.0, -margin) if picked == SPOKEN_INDEX else (-margin, 0.0)
    return ScoredClip("01", expected, likelihoods, inference_s=forward + 0.5, encoder_s=forward)


def run(name: str = "toy", rss: float | None = 1234.0) -> ScorerRun:
    return ScorerRun(
        name,
        {
            SET_A: [clip(SPOKEN_INDEX, SPOKEN_INDEX), clip(SPOKEN_INDEX, CORRECTED_INDEX)],
            SET_B: [clip(CORRECTED_INDEX, CORRECTED_INDEX)] * 2,
        },
        rss,
    )


def test_timing_splits_the_forward_pass_from_candidate_scoring() -> None:
    scorer = run()
    assert scorer.forward_s == pytest.approx(1.0)
    assert scorer.scoring_s == pytest.approx(0.5)


def test_table_reports_each_set_and_the_balanced_accuracy() -> None:
    table = comparison_table([run("one"), run("two", rss=None)]).splitlines()
    assert table[0].startswith("scorer")
    one = table[2].split()
    assert one[:5] == ["one", "50.0%", "100.0%", "75.0%", "2.00"]
    assert one[-1] == "1234"
    assert table[3].split()[-1] == "n/a"
    assert table[-1] == "balanced = mean of A real and B real"


def test_balanced_is_the_mean_of_the_mistake_and_the_corrected_clips() -> None:
    assert balanced_for(run().sets) == 0.75


def test_balanced_drops_when_the_corrected_clips_are_picked_wrong() -> None:
    sets = dict(run().sets)
    sets[SET_B] = [clip(CORRECTED_INDEX, SPOKEN_INDEX), clip(CORRECTED_INDEX, SPOKEN_INDEX)]
    assert balanced_for(sets) == 0.25
    table = comparison_table([ScorerRun("toy", sets, None)]).splitlines()
    assert table[2].split()[2] == "0.0%"
