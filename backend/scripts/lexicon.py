"""Work on the learner dictionary (``content/lexicon/``): list the German words of ``content/``
that have no lexicon entry yet, show coverage, or rewrite the files in canonical format.

Examples (from the repo root, via make):
  make lexicon-forms ARGS="--stats"
  make lexicon-forms ARGS="--missing --lesson A1-greet-01 --lesson A1-sein-01"
  make lexicon-forms ARGS="--missing --output tsv --lesson A1-wfragen-01"
  make lexicon-forms ARGS="--format"
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from app.adapters.content.files import read_content_dir
from app.adapters.content.lexicon_files import read_lexicon, write_lexicon
from app.domain.content_validation import ContentReport
from app.domain.lexicon import Lexicon
from app.domain.lexicon_coverage import CoverageStats, coverage, missing_forms
from app.domain.lexicon_usage import FormUsage, form_usage, german_texts
from app.settings import get_settings

_NO_ORDER = 1_000_000


def _unit_order(report: ContentReport) -> list[str]:
    """Lessons in curriculum order (lowest skill order first), then skill-only units."""
    order = {s.item.skill_id: s.item.order for s in report.skills}
    lessons = sorted(
        (
            min((order.get(sid, _NO_ORDER) for sid in b.item.lesson.skill_ids)),
            b.item.lesson.lesson_id,
        )
        for b in report.bundles
    )
    taught = {sid for b in report.bundles for sid in b.item.lesson.skill_ids}
    skill_units = sorted(
        f"skill:{s.item.skill_id}" for s in report.skills if s.item.skill_id not in taught
    )
    return [lesson_id for _, lesson_id in lessons] + skill_units


def _missing_records(missing: Sequence[FormUsage], order: Sequence[str]) -> list[dict[str, object]]:
    rank = {unit: i for i, unit in enumerate(order)}
    return [
        {
            "form": u.form,
            "count": u.count,
            "lessons": sorted(u.units, key=lambda unit: rank.get(unit, _NO_ORDER)),
            "example": u.example,
        }
        for u in missing
    ]


def _print_missing(records: Sequence[dict[str, object]], output: str) -> None:
    if output == "json":
        print(json.dumps(records, ensure_ascii=False, indent=2))
        return
    print("form\tcount\tlessons\texample")
    for r in records:
        lessons = ",".join(map(str, r["lessons"]))  # type: ignore[call-overload]
        example = str(r["example"]).replace("\t", " ")
        print(f"{r['form']}\t{r['count']}\t{lessons}\t{example}")


def _print_stats(stats: CoverageStats, only: set[str] | None) -> None:
    print(
        f"forms in content: {stats.total_forms} "
        f"({stats.wrong_only} only in deliberate mistakes, skipped)"
    )
    print(f"required: {stats.required}, covered: {stats.covered}, remaining: {stats.remaining}")
    print(f"{'unit':<28}{'required':>9}{'covered':>9}{'remaining':>10}")
    for unit in stats.units:
        if only is None or unit.unit in only:
            print(f"{unit.unit:<28}{unit.required:>9}{unit.covered:>9}{unit.remaining:>10}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--content-dir", type=Path, default=None, help="default: <repo>/content")
    parser.add_argument("--missing", action="store_true", help="list forms without a lexicon link")
    parser.add_argument(
        "--stats", action="store_true", help="print coverage overall and per lesson"
    )
    parser.add_argument(
        "--format",
        dest="rewrite",
        action="store_true",
        help="rewrite the lexicon files canonically",
    )
    parser.add_argument(
        "--lesson",
        action="append",
        default=None,
        metavar="ID",
        help="only this lesson (or skill:<id>); repeat for several",
    )
    parser.add_argument("--output", choices=("json", "tsv"), default="json", help="for --missing")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if not (args.missing or args.stats or args.rewrite):
        parser.error("choose --missing, --stats or --format")
    root = args.content_dir or get_settings().content_dir
    report = read_content_dir(root, require_narration=False, require_lexicon=False)
    lexicon, issues = read_lexicon(root)
    if issues:
        for issue in issues:
            print(issue, file=sys.stderr)
        return 1
    if args.rewrite:
        return _rewrite(root, lexicon)
    order = _unit_order(report)
    unknown = set(args.lesson or ()) - set(order)
    if unknown:
        parser.error(f"unknown lesson(s): {', '.join(sorted(unknown))}")
    only = set(args.lesson) if args.lesson else None
    usage = form_usage(german_texts(report.skills, report.bundles))
    if args.stats:
        _print_stats(coverage(usage, lexicon, order), only)
    if args.missing:
        _print_missing(_missing_records(missing_forms(usage, lexicon, only), order), args.output)
    return 0


def _rewrite(root: Path, lexicon: Lexicon | None) -> int:
    if lexicon is None:
        print("no content/lexicon folder to format", file=sys.stderr)
        return 1
    write_lexicon(root, lexicon)
    print(f"rewrote {len(lexicon.entries)} entries and {len(lexicon.forms)} forms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
