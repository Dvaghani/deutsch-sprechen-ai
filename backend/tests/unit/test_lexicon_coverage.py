from app.domain.lexicon import Lexicon
from app.domain.lexicon_coverage import coverage, missing_forms
from app.domain.lexicon_usage import FormUsage, GermanText, form_usage
from tests.lexicon_builders import lexicon_of, noun_entry


def usage_of(*items: tuple[str, str, bool]) -> dict[str, FormUsage]:
    return form_usage(GermanText("s", "f", text, (unit,), wrong) for text, unit, wrong in items)


def test_coverage_counts_required_and_covered_forms_overall_and_per_unit() -> None:
    usage = usage_of(
        ("Ich habe einen Hund", "L1", False), ("Der Hund", "L2", False), ("Ich lernt", "L2", True)
    )
    lexicon = lexicon_of([noun_entry()], {"hund": ["Hund_n"], "der": ["Hund_n"]})
    stats = coverage(usage, lexicon, ["L1", "L2", "L3"])
    assert (
        stats.total_forms,
        stats.wrong_only,
        stats.required,
        stats.covered,
        stats.remaining,
    ) == (6, 1, 5, 2, 3)
    assert [(u.unit, u.required, u.covered, u.remaining) for u in stats.units] == [
        ("L1", 4, 1, 3),
        ("L2", 3, 2, 1),
    ]


def test_without_a_lexicon_nothing_is_covered() -> None:
    stats = coverage(usage_of(("Hund", "L1", False)), None, ["L1"])
    assert (stats.required, stats.covered) == (1, 0)


def test_missing_forms_are_most_frequent_first_and_skip_wrong_only_words() -> None:
    usage = usage_of(
        ("der Hund und der Hund", "L1", False), ("lernt", "L1", True), ("Katze", "L2", False)
    )
    lexicon: Lexicon = lexicon_of([noun_entry()], {"hund": ["Hund_n"]})
    assert [u.form for u in missing_forms(usage, lexicon)] == ["der", "katze", "und"]


def test_missing_forms_can_be_limited_to_units() -> None:
    usage = usage_of(("der Hund", "L1", False), ("Katze", "L2", False))
    assert [u.form for u in missing_forms(usage, None, {"L2"})] == ["katze"]
    assert missing_forms(usage, None, set()) == []
