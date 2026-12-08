"""Per-backend totals for the STT error test and the side-by-side comparison table."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from app.domain.stt_eval import Outcome


@dataclass
class BackendTotals:
    """Running totals for one backend; filled clip by clip."""

    outcomes: Counter[Outcome] = field(default_factory=Counter)
    wers: list[float] = field(default_factory=list)
    inference_seconds: list[float] = field(default_factory=list)
    rtfs: list[float] = field(default_factory=list)
    non_german_clips: int = 0
    failed_clips: int = 0

    def add_clip(
        self,
        outcomes: Sequence[Outcome],
        wer: float,
        inference_s: float,
        rtf: float,
        non_german: bool,
    ) -> None:
        self.outcomes.update(outcomes)
        self.wers.append(wer)
        self.inference_seconds.append(inference_s)
        self.rtfs.append(rtf)
        self.non_german_clips += non_german

    @property
    def scored_clips(self) -> int:
        return len(self.wers)


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _fmt(value: float | None, digits: int) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


def format_comparison_table(rows: Sequence[tuple[str, BackendTotals]]) -> str:
    """One aligned text table: a row per backend, in the order given."""
    header = (
        "backend",
        "clips",
        "failed",
        "survived",
        "corrected",
        "other",
        "non-German",
        "mean WER",
        "mean STT s",
        "mean RTF",
    )
    body = [
        (
            name,
            str(totals.scored_clips),
            str(totals.failed_clips),
            str(totals.outcomes[Outcome.SURVIVED]),
            str(totals.outcomes[Outcome.CORRECTED]),
            str(totals.outcomes[Outcome.OTHER]),
            str(totals.non_german_clips),
            _fmt(_mean(totals.wers), 3),
            _fmt(_mean(totals.inference_seconds), 3),
            _fmt(_mean(totals.rtfs), 3),
        )
        for name, totals in rows
    ]
    widths = [max(len(line[i]) for line in (header, *body)) for i in range(len(header))]

    def render(line: tuple[str, ...]) -> str:
        return " | ".join(cell.ljust(width) for cell, width in zip(line, widths, strict=True))

    rule = "-+-".join("-" * width for width in widths)
    return "\n".join([render(header), rule, *(render(line) for line in body)])
