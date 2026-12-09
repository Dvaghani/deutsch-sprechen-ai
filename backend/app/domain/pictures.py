"""Picture ids and the picture manifest: which Fluent Emoji the lessons may use (MIT licence,
github.com/microsoft/fluentui-emoji). Pure: building the manifest from a repository file listing
does no I/O.

A picture id is the snake_case folder name of the emoji ("Red apple" -> ``red_apple``). Each id maps
to the repository path of its flat-style SVG, pinned to one commit so downloads never change.
"""

import re
import unicodedata
from collections.abc import Iterable
from typing import Annotated

from pydantic import StringConstraints

from app.domain.base import DomainModel, PictureId, Text

SOURCE_REPO = "microsoft/fluentui-emoji"
LICENSE_NAME = "MIT"

# Most emoji: assets/<Name>/Flat/<file>.svg. Emoji with skin tones: assets/<Name>/Default/Flat/...
_SVG_PATH = re.compile(r"^assets/(?P<folder>[^/]+)/(?:Default/)?Flat/[^/]+\.svg$")
_NON_ID = re.compile(r"[^a-z0-9]+")

CommitSha = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]


class ManifestError(ValueError):
    """The repository listing cannot be turned into a manifest."""


class PictureManifest(DomainModel):
    source: Text
    commit: CommitSha
    license: Text
    pictures: dict[PictureId, Text]


def picture_id_for(folder: str) -> str:
    """snake_case id of an emoji folder name: lower case, ASCII only, runs of other characters
    become one underscore ("Red apple" -> "red_apple", "Piñata" -> "pinata")."""
    ascii_name = unicodedata.normalize("NFKD", folder).encode("ascii", "ignore").decode("ascii")
    return _NON_ID.sub("_", ascii_name.lower()).strip("_")


def build_manifest(commit: str, tree_paths: Iterable[str]) -> PictureManifest:
    """The manifest for the file paths of the repository at ``commit``.

    For every emoji folder the flat-style SVG is used. A folder with no flat SVG is skipped. A
    folder with two flat SVGs, or two folders that give the same id, raises ``ManifestError``.
    """
    svg_by_folder: dict[str, list[str]] = {}
    for path in tree_paths:
        if match := _SVG_PATH.match(path):
            svg_by_folder.setdefault(match["folder"], []).append(path)
    pictures: dict[str, str] = {}
    for folder in sorted(svg_by_folder):
        paths = svg_by_folder[folder]
        if len(paths) != 1:
            raise ManifestError(f"{folder!r} has {len(paths)} flat SVGs: {sorted(paths)}")
        picture_id = picture_id_for(folder)
        if picture_id in pictures:
            raise ManifestError(f"two emoji folders give the picture id {picture_id!r}")
        pictures[picture_id] = paths[0]
    return PictureManifest(
        source=SOURCE_REPO, commit=commit, license=LICENSE_NAME, pictures=pictures
    )
