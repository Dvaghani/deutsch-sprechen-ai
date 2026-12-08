"""One comparison table across candidate scorers. Pure formatting over scored clips."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.domain.candidate_eval import ScoredClip, balanced_accuracy, summarize

SET_A = "A real"
SET_B = "B piper corrected"
SET_B_REAL = "B real corrected"
SET_C = "C piper spoken"


def balanced_for(sets: Mapping[str, Sequence[ScoredClip]]) -> tuple[float, str]:
    """Balanced accuracy and its basis: A with the learner's real corrected clips (B-real) when
    any exist, otherwise A with the Piper corrected control."""
    if sets.get(SET_B_REAL):
        return balanced_accuracy(sets[SET_A], sets[SET_B_REAL]), "A+B-real"
    return balanced_accuracy(sets[SET_A], sets[SET_B]), "A+B-piper"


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
    """Fixed-width table: accuracy per set, balanced accuracy, margin, timing, memory.

    ``B real`` shows ``n/a`` until corrected clips are recorded; the last line says which sets the
    balanced column used.
    """
    header = (
        f"{'scorer':<10}{'A real':>8}{'B piper':>9}{'B real':>8}{'C piper':>9}{'balanced':>10}"
        f"{'A margin':>10}{'fwd s':>8}{'score s':>9}{'peak MB':>9}"
    )
    lines = [header, "-" * len(header)]
    for run in runs:
        a, b, c = (summarize(run.sets[key]) for key in (SET_A, SET_B, SET_C))
        balanced, basis = balanced_for(run.sets)
        b_real = (
            f"{summarize(run.sets[SET_B_REAL]).accuracy:.1%}" if run.sets.get(SET_B_REAL) else "n/a"
        )
        rss = "n/a" if run.peak_rss_mb is None else f"{run.peak_rss_mb:.0f}"
        lines.append(
            f"{run.name:<10}{a.accuracy:>8.1%}{b.accuracy:>9.1%}{b_real:>8}{c.accuracy:>9.1%}"
            f"{balanced:>10.1%}{a.mean_margin:>10.2f}{run.forward_s:>8.2f}"
            f"{run.scoring_s:>9.3f}{rss:>9}"
        )
    lines.append(f"balanced = mean of {basis}")
    return "\n".join(lines)
