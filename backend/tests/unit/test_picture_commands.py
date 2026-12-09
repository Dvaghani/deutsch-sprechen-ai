import json
from pathlib import Path

import pytest
import yaml

from app.adapters.pictures.commands import fetch_used_pictures, update_manifest, used_picture_ids
from app.adapters.pictures.manifest_file import manifest_path, read_manifest
from app.adapters.pictures.service import API_URL, PictureError, raw_url
from app.ports.http import FetchError
from tests.content_builders import TEST_COMMIT, bundle_data, skill_data, write_test_manifest
from tests.unit.test_pictures import SVG, TREE_PATHS, FakeFetcher, tree_body

OTHER_COMMIT = "f" * 40


def github(commit: str = TEST_COMMIT, latest: str = OTHER_COMMIT) -> FakeFetcher:
    return FakeFetcher(
        {
            f"{API_URL}/commits/main": json.dumps({"sha": latest}).encode(),
            f"{API_URL}/git/trees/{commit}?recursive=1": tree_body(TREE_PATHS),
            f"{API_URL}/git/trees/{OTHER_COMMIT}?recursive=1": tree_body(TREE_PATHS[:3]),
        }
    )


def test_first_manifest_uses_the_latest_commit(tmp_path: Path) -> None:
    manifest = update_manifest(tmp_path, github())
    assert manifest.commit == OTHER_COMMIT
    assert read_manifest(manifest_path(tmp_path)) == manifest


def test_an_existing_manifest_keeps_its_pinned_commit(tmp_path: Path) -> None:
    write_test_manifest(tmp_path)
    fetcher = github()
    manifest = update_manifest(tmp_path, fetcher)
    assert manifest.commit == TEST_COMMIT
    assert f"{API_URL}/commits/main" not in fetcher.requests


def test_latest_moves_the_pin(tmp_path: Path) -> None:
    write_test_manifest(tmp_path)
    assert update_manifest(tmp_path, github(), latest=True).commit == OTHER_COMMIT


def test_an_explicit_commit_wins(tmp_path: Path) -> None:
    write_test_manifest(tmp_path)
    assert update_manifest(tmp_path, github(), commit=OTHER_COMMIT).commit == OTHER_COMMIT


def test_a_failed_listing_leaves_the_manifest_untouched(tmp_path: Path) -> None:
    write_test_manifest(tmp_path)
    before = manifest_path(tmp_path).read_text(encoding="utf-8")
    with pytest.raises(FetchError):
        update_manifest(tmp_path, FakeFetcher({}))
    assert manifest_path(tmp_path).read_text(encoding="utf-8") == before


def write_content(root: Path) -> None:
    (root / "skills").mkdir(parents=True)
    (root / "lessons").mkdir()
    skill = skill_data(vocab=[{"de": "der Hund", "en": "dog", "picture": "dog"}])
    (root / "skills" / "grammar.a.yaml").write_text(yaml.safe_dump(skill), encoding="utf-8")
    lesson = bundle_data()
    lesson["lesson"]["vocab"][0]["picture"] = "cat"
    (root / "lessons" / "L1.json").write_text(json.dumps(lesson), encoding="utf-8")


def test_used_picture_ids_come_from_skills_and_lessons(tmp_path: Path) -> None:
    write_test_manifest(tmp_path)
    write_content(tmp_path)
    # dialogue avatars in the default lesson add woman and man
    assert used_picture_ids(tmp_path) == {"dog", "cat", "woman", "man"}


def test_fetch_downloads_only_what_the_content_uses(tmp_path: Path) -> None:
    write_test_manifest(tmp_path, ["dog", "cat", "house", "woman", "man"])
    write_content(tmp_path)
    m = read_manifest(manifest_path(tmp_path))
    fetcher = FakeFetcher({raw_url(m.commit, path): SVG for path in m.pictures.values()})
    result = fetch_used_pictures(tmp_path, fetcher, tmp_path / "out")
    assert set(result.downloaded) == {"dog", "cat", "woman", "man"}
    assert not (tmp_path / "out" / "house.svg").exists()


def test_fetch_with_no_pictures_used_only_writes_the_licence(tmp_path: Path) -> None:
    write_test_manifest(tmp_path)
    result = fetch_used_pictures(tmp_path, FakeFetcher({}), tmp_path / "out")
    assert (result.downloaded, result.skipped) == ((), ())
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["LICENSE-fluentui-emoji.txt"]


def test_fetch_refuses_a_picture_that_is_not_in_the_manifest(tmp_path: Path) -> None:
    write_test_manifest(tmp_path, ["dog"])
    write_content(tmp_path)
    with pytest.raises(PictureError, match="not in the picture manifest"):
        fetch_used_pictures(tmp_path, FakeFetcher({}), tmp_path / "out")
