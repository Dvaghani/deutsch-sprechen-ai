"""Build the picture manifest from GitHub and download the pictures the content uses.

All network access goes through an injected ``Fetcher``, so tests run offline.
"""

import json
import logging
import urllib.parse
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.domain.pictures import SOURCE_REPO, PictureManifest, build_manifest
from app.ports.http import Fetcher, FetchError

logger = logging.getLogger(__name__)

API_URL = f"https://api.github.com/repos/{SOURCE_REPO}"
RAW_URL = f"https://raw.githubusercontent.com/{SOURCE_REPO}"
MAX_API_BYTES = 30_000_000
MAX_SVG_BYTES = 200 * 1024
LICENSE_FILE_NAME = "LICENSE-fluentui-emoji.txt"

LICENSE_TEXT = f"""\
Pictures in this folder are Fluent Emoji (flat style) by Microsoft, from
https://github.com/{SOURCE_REPO}, used under the MIT licence.

MIT License

Copyright (c) Microsoft Corporation.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


class PictureError(Exception):
    """A picture tool step failed (bad GitHub answer, unsafe SVG, unknown id)."""


def raw_url(commit: str, path: str) -> str:
    """Commit-pinned download URL of a repository file."""
    return f"{RAW_URL}/{commit}/{urllib.parse.quote(path)}"


def _get_json(fetcher: Fetcher, url: str) -> Any:  # parsed GitHub JSON, checked by the callers
    try:
        return json.loads(fetcher.get(url, max_bytes=MAX_API_BYTES))
    except json.JSONDecodeError as exc:
        raise PictureError(f"GitHub answered with something that is not JSON: {url}") from exc


def resolve_commit(fetcher: Fetcher, ref: str = "main") -> str:
    """The commit sha a branch or tag currently points to."""
    data = _get_json(fetcher, f"{API_URL}/commits/{urllib.parse.quote(ref)}")
    sha = data.get("sha") if isinstance(data, dict) else None
    if not isinstance(sha, str):
        raise PictureError(f"no commit sha in the GitHub answer for {ref!r}")
    return sha


def fetch_manifest(fetcher: Fetcher, commit: str) -> PictureManifest:
    """List the repository at ``commit`` and build the manifest from it."""
    data = _get_json(fetcher, f"{API_URL}/git/trees/{commit}?recursive=1")
    if not isinstance(data, dict) or not isinstance(data.get("tree"), list):
        raise PictureError("unexpected GitHub tree answer")
    if data.get("truncated"):
        raise PictureError("GitHub truncated the file listing; the manifest would be incomplete")
    paths = [
        entry["path"]
        for entry in data["tree"]
        if isinstance(entry, dict) and entry.get("type") == "blob"
    ]
    return build_manifest(commit, paths)


def check_svg(data: bytes) -> None:
    """Refuse anything that is not a small, plain SVG. Raise ``PictureError``."""
    if len(data) >= MAX_SVG_BYTES:
        raise PictureError(f"SVG is {len(data)} bytes, limit is {MAX_SVG_BYTES}")
    text = data.decode("utf-8", errors="replace").lstrip("﻿ \t\r\n")
    if not text.startswith(("<svg", "<?xml")):
        raise PictureError("file does not start with <svg or an XML prolog")
    if not text.rstrip().endswith("</svg>"):
        raise PictureError("file does not end with </svg> (truncated?)")
    if "<script" in text.lower():
        raise PictureError("SVG contains a <script> element")


@dataclass(frozen=True)
class DownloadResult:
    downloaded: tuple[str, ...]
    skipped: tuple[str, ...]


def download_pictures(
    fetcher: Fetcher,
    manifest: PictureManifest,
    picture_ids: Iterable[str],
    out_dir: Path,
) -> DownloadResult:
    """Download the SVG of each id into ``out_dir/<id>.svg``, and write the licence file.

    Only the given ids are fetched. A file that already exists and passes the SVG check is kept
    (URLs are commit-pinned, so it is the same file). Raises ``PictureError`` for an id that is
    not in the manifest, and for a download that fails or is not a safe SVG; nothing is written
    for that picture.
    """
    wanted = sorted(set(picture_ids))
    unknown = [i for i in wanted if i not in manifest.pictures]
    if unknown:
        raise PictureError(f"not in the picture manifest: {', '.join(unknown)}")
    out_dir.mkdir(parents=True, exist_ok=True)
    downloaded: list[str] = []
    skipped: list[str] = []
    for picture_id in wanted:
        target = out_dir / f"{picture_id}.svg"
        if _is_valid_existing(target):
            skipped.append(picture_id)
            continue
        url = raw_url(manifest.commit, manifest.pictures[picture_id])
        try:
            data = fetcher.get(url, max_bytes=MAX_SVG_BYTES)
            check_svg(data)
        except (FetchError, PictureError) as exc:
            raise PictureError(f"{picture_id}: {exc}") from exc
        target.write_bytes(data)
        downloaded.append(picture_id)
        logger.info("downloaded picture %s", picture_id)
    (out_dir / LICENSE_FILE_NAME).write_text(LICENSE_TEXT, encoding="utf-8")
    return DownloadResult(tuple(downloaded), tuple(skipped))


def _is_valid_existing(path: Path) -> bool:
    try:
        check_svg(path.read_bytes())
    except (OSError, PictureError):
        return False
    return True
