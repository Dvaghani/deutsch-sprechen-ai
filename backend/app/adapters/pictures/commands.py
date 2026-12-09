"""The two picture commands behind ``scripts/pictures.py``, with the fetcher injected."""

from pathlib import Path

from app.adapters.content.files import read_content_dir
from app.adapters.pictures.manifest_file import (
    ManifestFileError,
    manifest_path,
    read_manifest,
    write_manifest,
)
from app.adapters.pictures.service import (
    DownloadResult,
    download_pictures,
    fetch_manifest,
    resolve_commit,
)
from app.domain.content import bundle_picture_refs, skill_picture_refs
from app.domain.pictures import PictureManifest
from app.ports.http import Fetcher


def update_manifest(
    content_dir: Path, fetcher: Fetcher, commit: str | None = None, latest: bool = False
) -> PictureManifest:
    """Write ``pictures/manifest.json``. The commit is, in order: the one given; the latest of the
    main branch if ``latest``; the one already pinned in the manifest; else the latest."""
    path = manifest_path(content_dir)
    if commit is None and not latest:
        try:
            commit = read_manifest(path).commit
        except ManifestFileError:
            commit = None
    if commit is None:
        commit = resolve_commit(fetcher)
    manifest = fetch_manifest(fetcher, commit)
    write_manifest(path, manifest)
    return manifest


def used_picture_ids(content_dir: Path) -> frozenset[str]:
    """Every picture id the skill items and lessons in ``content_dir`` refer to. Files with other
    problems still count: this only looks at what parsed."""
    report = read_content_dir(content_dir)
    used = {pid for s in report.skills for _, pid in skill_picture_refs(s.item)}
    used |= {pid for b in report.bundles for _, pid in bundle_picture_refs(b.item)}
    return frozenset(used)


def fetch_used_pictures(content_dir: Path, fetcher: Fetcher, out_dir: Path) -> DownloadResult:
    """Download the pictures the content uses (and only those) into ``out_dir``."""
    manifest = read_manifest(manifest_path(content_dir))
    return download_pictures(fetcher, manifest, used_picture_ids(content_dir), out_dir)
