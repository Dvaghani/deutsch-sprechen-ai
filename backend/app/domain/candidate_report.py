"""One comparison table across candidate scorers. Pure formatting over scored clips."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.domain.candidate_eval import ScoredClip, balanced_accuracy, summarize

SET_A = "A real"
SET_B = "B real"


def balanced_for(sets: Mapping[str, Sequence[ScoredClip]]) -> float:
    """Balanced accuracy: the mean of set A (the learner's mistake clips, spoken form expected)
    and set B (the learner's corrected clips, corrected form expected)."""
    return balanced_accuracy(sets[SET_A], sets[SET_B])


@dataclass(frozen=True)
class ScorerRun:
    """Everything one scorer produced: its scored clips per set and its memory peak."""

    name: str
    sets: Mapping[str, Sequence[ScoredClip]]
    peak_rss_mb: float | None  # None where the platform cannot report it

    def all_clips(self) -> list[ScoredClip]:
        return [clip for clips in self.sets.values() for clip in clips]

    @property
    def forward_s(self) -> float:
        """Mean seconds per clip spent in the model forward pass."""
        clips = self.all_clips()
        return sum(clip.encoder_s for clip in clips) / len(clips)

    @property
    def scoring_s(self) -> float:
        """Mean seconds per clip spent scoring candidates after the forward pass."""
        clips = self.all_clips()
        return sum(clip.inference_s - clip.encoder_s for clip in clips) / len(clips)


def comparison_table(runs: Sequence[ScorerRun]) -> str:
    """Fixed-width table: accuracy per set, balanced accuracy, margin, timing, memory."""
    header = (
        f"{'scorer':<10}{'A real':>8}{'B real':>8}{'balanced':>10}"
        f"{'A margin':>10}{'fwd s':>8}{'score s':>9}{'peak MB':>9}"
    )
    lines = [header, "-" * len(header)]
    for run in runs:
        a, b = (summarize(run.sets[key]) for key in (SET_A, SET_B))
        rss = "n/a" if run.peak_rss_mb is None else f"{run.peak_rss_mb:.0f}"
        lines.append(
            f"{run.name:<10}{a.accuracy:>8.1%}{b.accuracy:>8.1%}"
            f"{balanced_for(run.sets):>10.1%}{a.mean_margin:>10.2f}{run.forward_s:>8.2f}"
            f"{run.scoring_s:>9.3f}{rss:>9}"
        )
    lines.append("balanced = mean of A real and B real")
    return "\n".join(lines)
