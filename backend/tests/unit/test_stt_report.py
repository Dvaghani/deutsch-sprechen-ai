from app.domain.stt_eval import Outcome
from app.domain.stt_report import BackendTotals, format_comparison_table


def _totals() -> BackendTotals:
    totals = BackendTotals()
    totals.add_clip([Outcome.SURVIVED, Outcome.OTHER], 0.2, 1.0, 0.5, non_german=False)
    totals.add_clip([Outcome.CORRECTED], 0.4, 3.0, 1.5, non_german=True)
    totals.failed_clips = 1
    return totals


def test_add_clip_accumulates_counts_and_lists() -> None:
    totals = _totals()
    assert totals.outcomes == {Outcome.SURVIVED: 1, Outcome.OTHER: 1, Outcome.CORRECTED: 1}
    assert totals.scored_clips == 2
    assert totals.non_german_clips == 1


def test_comparison_table_has_a_row_per_backend_with_means() -> None:
    table = format_comparison_table([("alpha", _totals()), ("beta", BackendTotals())])
    lines = table.splitlines()
    assert len(lines) == 4  # header, rule, two rows
    assert [cell.strip() for cell in lines[2].split("|")] == [
        "alpha", "2", "1", "1", "1", "1", "1", "0.300", "2.000", "1.000",
    ]  # fmt: skip
    assert lines[3].split("|")[-1].strip() == "-"  # no clips scored: no means


def test_comparison_table_columns_are_aligned() -> None:
    lines = format_comparison_table([("a-long-backend-name", _totals())]).splitlines()
    assert len({len(line) for line in lines}) == 1
