"""How much of the content's German vocabulary the lexicon covers. Pure logic.

A form is *required* when it occurs somewhere other than in deliberate mistakes; it is *covered*
when ``forms.json`` has a link for it. Per-unit numbers (a unit is a lesson id, or
``skill:<id>`` for a skill item no lesson teaches) count the forms that occur in that unit.
"""

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass

from app.domain.lexicon import Lexicon
from app.domain.lexicon_usage import FormUsage


@dataclass(frozen=True)
class UnitCoverage:
    unit: str
    required: int
    covered: int

    @property
    def remaining(self) -> int:
        return self.required - self.covered


@dataclass(frozen=True)
class CoverageStats:
    total_forms: int
    wrong_only: int
    required: int
    covered: int
    units: tuple[UnitCoverage, ...]

    @property
    def remaining(self) -> int:
        return self.required - self.covered


def _required(usage: Mapping[str, FormUsage]) -> list[FormUsage]:
    return [u for u in usage.values() if not u.wrong_only]


def coverage(
    usage: Mapping[str, FormUsage], lexicon: Lexicon | None, unit_order: Iterable[str]
) -> CoverageStats:
    """Coverage overall and per unit, units listed in ``unit_order`` (those without any
    required form are left out)."""
    linked = lexicon.forms if lexicon else {}
    required = _required(usage)
    units: list[UnitCoverage] = []
    for unit in unit_order:
        here = [u for u in required if unit in u.units]
        if here:
            units.append(UnitCoverage(unit, len(here), sum(u.form in linked for u in here)))
    return CoverageStats(
        total_forms=len(usage),
        wrong_only=len(usage) - len(required),
        required=len(required),
        covered=sum(u.form in linked for u in required),
        units=tuple(units),
    )


def missing_forms(
    usage: Mapping[str, FormUsage], lexicon: Lexicon | None, units: Collection[str] | None = None
) -> list[FormUsage]:
    """Required forms without a link, most frequent first (then alphabetical); only forms that
    occur in one of ``units`` when given."""
    linked = lexicon.forms if lexicon else {}
    found = [
        u
        for u in _required(usage)
        if u.form not in linked and (units is None or not u.units.isdisjoint(units))
    ]
    return sorted(found, key=lambda u: (-u.count, u.form))
