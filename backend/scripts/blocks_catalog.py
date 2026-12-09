"""Write the block catalog for the lesson-generating AI: content/BLOCKS.md and
content/schema/lesson-bundle.schema.json. With --check, change nothing and exit 1 if stale."""

import argparse
import sys
from pathlib import Path

from app.domain.blocks_catalog import render_blocks_markdown, render_lesson_schema
from app.settings import get_settings

BLOCKS_FILE = Path("BLOCKS.md")
SCHEMA_FILE = Path("schema") / "lesson-bundle.schema.json"


def generated_files() -> dict[Path, str]:
    """Generated files, relative to the content folder, with their current text."""
    return {BLOCKS_FILE: render_blocks_markdown(), SCHEMA_FILE: render_lesson_schema()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--content-dir", type=Path, default=None, help="content folder (default: <repo>/content)"
    )
    parser.add_argument("--check", action="store_true", help="exit 1 if a file is out of date")
    args = parser.parse_args(argv)
    content_dir = args.content_dir or get_settings().content_dir
    stale = 0
    for relative, text in generated_files().items():
        path = content_dir / relative
        if args.check:
            if not path.is_file() or path.read_text(encoding="utf-8") != text:
                print(f"stale: {path} (run make blocks-catalog)")
                stale += 1
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"wrote {path}")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
