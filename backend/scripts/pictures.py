"""Picture tools: build the picture manifest and download the pictures the content uses.

manifest   list Fluent Emoji (MIT) at a pinned commit and write content/pictures/manifest.json
fetch      download only the SVGs that content/ refers to into frontend/public/pictures/
"""

import argparse
import logging
import sys
from pathlib import Path

from app.adapters.pictures.commands import fetch_used_pictures, update_manifest
from app.adapters.pictures.fetcher import UrllibFetcher
from app.adapters.pictures.manifest_file import ManifestFileError, manifest_path
from app.adapters.pictures.service import PictureError
from app.domain.pictures import ManifestError
from app.ports.http import Fetcher, FetchError
from app.settings import REPO_ROOT, get_settings

PICTURES_OUT_DIR = REPO_ROOT / "frontend" / "public" / "pictures"


def run_manifest(content_dir: Path, fetcher: Fetcher, commit: str | None, latest: bool) -> int:
    manifest = update_manifest(content_dir, fetcher, commit, latest)
    print(
        f"wrote {manifest_path(content_dir)}: {len(manifest.pictures)} pictures, "
        f"commit {manifest.commit}"
    )
    return 0


def run_fetch(content_dir: Path, fetcher: Fetcher, out_dir: Path) -> int:
    result = fetch_used_pictures(content_dir, fetcher, out_dir)
    used = len(result.downloaded) + len(result.skipped)
    print(
        f"{used} pictures used by content: {len(result.downloaded)} downloaded, "
        f"{len(result.skipped)} already present, in {out_dir}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--content-dir", type=Path, default=None, help="content folder (default: <repo>/content)"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    manifest = commands.add_parser("manifest", help="write content/pictures/manifest.json")
    group = manifest.add_mutually_exclusive_group()
    group.add_argument("--commit", help="pin this commit sha")
    group.add_argument(
        "--latest", action="store_true", help="move to the latest commit of the main branch"
    )
    commands.add_parser("fetch", help="download the pictures the content uses")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    content_dir = args.content_dir or get_settings().content_dir
    fetcher = UrllibFetcher()
    try:
        if args.command == "manifest":
            return run_manifest(content_dir, fetcher, args.commit, args.latest)
        return run_fetch(content_dir, fetcher, PICTURES_OUT_DIR)
    except (FetchError, PictureError, ManifestError, ManifestFileError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
