"""Validate the content folder (skill items and lesson bundles). Exit 1 on any error."""

import argparse
import sys
from pathlib import Path

from app.adapters.content.files import read_content_dir
from app.domain.content_validation import format_report
from app.settings import get_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--content-dir", type=Path, default=None, help="content folder (default: <repo>/content)"
    )
    args = parser.parse_args(argv)
    report = read_content_dir(args.content_dir or get_settings().content_dir)
    print(format_report(report))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
