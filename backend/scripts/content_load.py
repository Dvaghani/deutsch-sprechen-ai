"""Validate the content folder, then mirror it into the database (TUTOR_DATABASE_URL).

Refuses to load when validation finds any error or the database has not been migrated.
"""

import argparse
import sys
from pathlib import Path

from app.adapters.content.loader import (
    ContentInvalidError,
    ContentTablesMissingError,
    load_content,
)
from app.adapters.db.engine import create_db_engine
from app.domain.content import SyncCounts
from app.domain.content_validation import format_report
from app.settings import get_settings


def _line(name: str, counts: SyncCounts) -> str:
    return (
        f"  {name}: {counts.inserted} inserted, {counts.updated} updated, "
        f"{counts.deleted} deleted, {counts.unchanged} unchanged"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--content-dir", type=Path, default=None, help="content folder (default: <repo>/content)"
    )
    args = parser.parse_args(argv)
    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    try:
        report, result = load_content(args.content_dir or settings.content_dir, engine)
    except ContentInvalidError as exc:
        print(format_report(exc.report))
        print("Not loaded: fix the errors above.")
        return 1
    except ContentTablesMissingError:
        print("Content tables are missing: run make migrate first.")
        return 1
    finally:
        engine.dispose()
    print(format_report(report))
    print("Loaded into the database:")
    print(_line("skill items", result.skills))
    print(_line("lessons", result.lessons))
    print(_line("exercises", result.exercises))
    return 0


if __name__ == "__main__":
    sys.exit(main())
