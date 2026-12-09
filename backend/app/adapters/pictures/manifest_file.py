"""Read and write ``content/pictures/manifest.json``."""

import json
from pathlib import Path

from pydantic import ValidationError

from app.domain.pictures import PictureManifest

MANIFEST_RELATIVE_PATH = Path("pictures") / "manifest.json"
MAX_MANIFEST_BYTES = 5_000_000


class ManifestFileError(Exception):
    """The manifest file is missing or unusable."""


def manifest_path(content_dir: Path) -> Path:
    return content_dir / MANIFEST_RELATIVE_PATH


def read_manifest(path: Path) -> PictureManifest:
    """Parse the manifest. Raise ``ManifestFileError`` (with a hint what to run) if it is missing,
    too large, not JSON or not a valid manifest."""
    try:
        if path.stat().st_size > MAX_MANIFEST_BYTES:
            raise ManifestFileError(f"{path} is larger than {MAX_MANIFEST_BYTES} bytes")
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ManifestFileError(
            f"picture manifest {path} is missing: run `make pictures-manifest`"
        ) from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise ManifestFileError(f"cannot read picture manifest {path}: {exc}") from exc
    try:
        return PictureManifest.model_validate_json(text)
    except ValidationError as exc:
        raise ManifestFileError(f"picture manifest {path} is invalid: {exc}") from exc


def render_manifest(manifest: PictureManifest) -> str:
    """Deterministic JSON text: fixed top-level key order, picture ids sorted."""
    data = {
        "source": manifest.source,
        "commit": manifest.commit,
        "license": manifest.license,
        "pictures": dict(sorted(manifest.pictures.items())),
    }
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def write_manifest(path: Path, manifest: PictureManifest) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_manifest(manifest), encoding="utf-8")
