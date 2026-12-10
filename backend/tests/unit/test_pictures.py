import json
from pathlib import Path

import pytest

from app.adapters.pictures.fetcher import UrllibFetcher
from app.adapters.pictures.manifest_file import (
    ManifestFileError,
    manifest_path,
    read_manifest,
    render_manifest,
    write_manifest,
)
from app.adapters.pictures.service import (
    LICENSE_FILE_NAME,
    MAX_SVG_BYTES,
    PictureError,
    check_svg,
    download_pictures,
    fetch_manifest,
    raw_url,
    resolve_commit,
)
from app.domain.pictures import (
    ManifestError,
    PictureManifest,
    build_manifest,
    picture_id_for,
)
from app.ports.http import FetchError
from tests.content_builders import TEST_COMMIT

SVG = b'<svg width="32" height="32" xmlns="http://www.w3.org/2000/svg"><path d="M0 0"/></svg>'
TREE_PATHS = [
    "README.md",
    "assets/Dog/3D/dog_3d.png",
    "assets/Dog/Flat/dog_flat.svg",
    "assets/Dog/Color/dog_color.svg",
    "assets/Red apple/Flat/red_apple_flat.svg",
    "assets/Man/Default/Flat/man_flat_default.svg",
    "assets/Man/Dark/Flat/man_flat_dark.svg",
    "assets/Man/Default/Color/man_color_default.svg",
    "assets/Eight-thirty/Flat/eight-thirty_flat.svg",
    "assets/Piñata/Flat/piñata_flat.svg",
    "assets/Only color/Color/only_color_color.svg",
]


class FakeFetcher:
    """Serves canned bodies by URL and records every request."""

    def __init__(self, bodies: dict[str, bytes]) -> None:
        self.bodies = bodies
        self.requests: list[str] = []

    def get(self, url: str, *, max_bytes: int) -> bytes:
        self.requests.append(url)
        if url not in self.bodies:
            raise FetchError(f"404 {url}")
        body = self.bodies[url]
        if len(body) > max_bytes:
            raise FetchError("too large")
        return body


def manifest(ids: dict[str, str] | None = None) -> PictureManifest:
    return PictureManifest(
        source="microsoft/fluentui-emoji",
        commit=TEST_COMMIT,
        license="MIT",
        pictures=ids
        or {"dog": "assets/Dog/Flat/dog_flat.svg", "cat": "assets/Cat/Flat/cat_flat.svg"},
    )


# --- ids and manifest building ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("folder", "expected"),
    [
        ("Dog", "dog"),
        ("Red apple", "red_apple"),
        ("Eight-thirty", "eight_thirty"),
        ("Piñata", "pinata"),
        ("1st place medal", "1st_place_medal"),
        ("Up! button", "up_button"),
        ("E-mail", "e_mail"),
    ],
)
def test_picture_id_is_the_snake_case_folder_name(folder: str, expected: str) -> None:
    assert picture_id_for(folder) == expected


def test_manifest_picks_flat_svgs_in_both_layouts() -> None:
    built = build_manifest(TEST_COMMIT, TREE_PATHS)
    assert built.pictures == {
        "dog": "assets/Dog/Flat/dog_flat.svg",
        "eight_thirty": "assets/Eight-thirty/Flat/eight-thirty_flat.svg",
        "man": "assets/Man/Default/Flat/man_flat_default.svg",
        "pinata": "assets/Piñata/Flat/piñata_flat.svg",
        "red_apple": "assets/Red apple/Flat/red_apple_flat.svg",
    }
    assert (built.source, built.commit, built.license) == (
        "microsoft/fluentui-emoji",
        TEST_COMMIT,
        "MIT",
    )


def test_manifest_skips_folders_without_a_flat_svg() -> None:
    assert "only_color" not in build_manifest(TEST_COMMIT, TREE_PATHS).pictures


def test_manifest_rejects_two_flat_svgs_in_one_folder() -> None:
    paths = ["assets/Dog/Flat/a.svg", "assets/Dog/Flat/b.svg"]
    with pytest.raises(ManifestError, match="2 flat SVGs"):
        build_manifest(TEST_COMMIT, paths)


def test_manifest_rejects_colliding_ids() -> None:
    paths = ["assets/Red apple/Flat/a.svg", "assets/Red-apple/Flat/b.svg"]
    with pytest.raises(ManifestError, match="red_apple"):
        build_manifest(TEST_COMMIT, paths)


def test_manifest_requires_a_full_commit_sha() -> None:
    with pytest.raises(ValueError, match="commit"):
        PictureManifest(source="s", commit="main", license="MIT", pictures={})


def test_manifest_rejects_a_bad_picture_id() -> None:
    with pytest.raises(ValueError, match="pictures"):
        PictureManifest(source="s", commit=TEST_COMMIT, license="MIT", pictures={"Red Apple": "p"})


def test_raw_urls_are_commit_pinned_and_quoted() -> None:
    url = raw_url(TEST_COMMIT, "assets/Red apple/Flat/red_apple_flat.svg")
    assert url == (
        "https://raw.githubusercontent.com/microsoft/fluentui-emoji/"
        f"{TEST_COMMIT}/assets/Red%20apple/Flat/red_apple_flat.svg"
    )


# --- manifest file ----------------------------------------------------------------------------


def test_manifest_json_is_deterministic_with_sorted_pictures() -> None:
    first = render_manifest(build_manifest(TEST_COMMIT, TREE_PATHS))
    second = render_manifest(build_manifest(TEST_COMMIT, list(reversed(TREE_PATHS))))
    assert first == second
    data = json.loads(first)
    assert list(data) == ["source", "commit", "license", "pictures"]
    assert list(data["pictures"]) == sorted(data["pictures"])
    assert first.endswith("}\n")


def test_manifest_round_trips_through_the_file(tmp_path: Path) -> None:
    path = manifest_path(tmp_path)
    original = build_manifest(TEST_COMMIT, TREE_PATHS)
    write_manifest(path, original)
    assert read_manifest(path) == original


def test_missing_manifest_says_which_command_to_run(tmp_path: Path) -> None:
    with pytest.raises(ManifestFileError, match="make pictures-manifest"):
        read_manifest(manifest_path(tmp_path))


def test_broken_manifest_files_are_reported(tmp_path: Path) -> None:
    path = manifest_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ManifestFileError, match="invalid"):
        read_manifest(path)
    path.write_text('{"source": "x"}', encoding="utf-8")
    with pytest.raises(ManifestFileError, match="invalid"):
        read_manifest(path)


# --- GitHub: commit and tree ------------------------------------------------------------------


def test_resolve_commit_reads_the_sha_of_the_branch() -> None:
    fetcher = FakeFetcher(
        {
            "https://api.github.com/repos/microsoft/fluentui-emoji/commits/main": b'{"sha": "%s"}'
            % TEST_COMMIT.encode()
        }
    )
    assert resolve_commit(fetcher) == TEST_COMMIT


def test_resolve_commit_rejects_an_answer_without_a_sha() -> None:
    url = "https://api.github.com/repos/microsoft/fluentui-emoji/commits/main"
    with pytest.raises(PictureError, match="no commit sha"):
        resolve_commit(FakeFetcher({url: b'{"message": "Not Found"}'}))
    with pytest.raises(PictureError, match="not JSON"):
        resolve_commit(FakeFetcher({url: b"<html>"}))


def tree_body(paths: list[str], truncated: bool = False) -> bytes:
    entries = [{"path": p, "type": "blob"} for p in paths] + [{"path": "assets", "type": "tree"}]
    return json.dumps({"tree": entries, "truncated": truncated}).encode()


def test_fetch_manifest_uses_the_pinned_commit_tree() -> None:
    url = (
        f"https://api.github.com/repos/microsoft/fluentui-emoji/git/trees/{TEST_COMMIT}?recursive=1"
    )
    fetcher = FakeFetcher({url: tree_body(TREE_PATHS)})
    built = fetch_manifest(fetcher, TEST_COMMIT)
    assert fetcher.requests == [url]
    assert built.commit == TEST_COMMIT
    assert "dog" in built.pictures


def test_fetch_manifest_refuses_a_truncated_listing() -> None:
    url = (
        f"https://api.github.com/repos/microsoft/fluentui-emoji/git/trees/{TEST_COMMIT}?recursive=1"
    )
    with pytest.raises(PictureError, match="truncated"):
        fetch_manifest(FakeFetcher({url: tree_body(TREE_PATHS, truncated=True)}), TEST_COMMIT)


def test_fetch_manifest_refuses_an_unexpected_answer() -> None:
    url = (
        f"https://api.github.com/repos/microsoft/fluentui-emoji/git/trees/{TEST_COMMIT}?recursive=1"
    )
    with pytest.raises(PictureError, match="unexpected"):
        fetch_manifest(FakeFetcher({url: b"[]"}), TEST_COMMIT)


# --- SVG check --------------------------------------------------------------------------------


def test_plain_svg_passes_the_check() -> None:
    check_svg(SVG)
    check_svg(b'\xef\xbb\xbf<?xml version="1.0"?>\n<svg></svg>\n')


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"<html></html>", "does not start"),
        (b"", "does not start"),
        (b"<svg><path/>", "does not end"),
        (b"<svg><SCRIPT>alert(1)</SCRIPT></svg>", "<script>"),
        (b"<svg>" + b"x" * MAX_SVG_BYTES + b"</svg>", "limit"),
    ],
)
def test_unsafe_or_broken_svg_is_refused(data: bytes, message: str) -> None:
    with pytest.raises(PictureError, match=message):
        check_svg(data)


# --- download ---------------------------------------------------------------------------------


def served(m: PictureManifest, body: bytes = SVG) -> FakeFetcher:
    return FakeFetcher({raw_url(m.commit, path): body for path in m.pictures.values()})


def test_download_fetches_only_the_requested_pictures(tmp_path: Path) -> None:
    m = manifest()
    fetcher = served(m)
    result = download_pictures(fetcher, m, ["dog"], tmp_path / "out")
    assert result.downloaded == ("dog",)
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == sorted(
        ["dog.svg", LICENSE_FILE_NAME]
    )
    assert fetcher.requests == [raw_url(TEST_COMMIT, "assets/Dog/Flat/dog_flat.svg")]
    assert (tmp_path / "out" / "dog.svg").read_bytes() == SVG


def test_download_creates_the_folder_and_writes_the_licence(tmp_path: Path) -> None:
    out = tmp_path / "a" / "b"
    download_pictures(served(manifest()), manifest(), [], out)
    text = (out / LICENSE_FILE_NAME).read_text(encoding="utf-8")
    assert "MIT License" in text
    assert "Microsoft Corporation" in text
    assert "github.com/microsoft/fluentui-emoji" in text


def test_download_skips_files_that_are_already_there(tmp_path: Path) -> None:
    m = manifest()
    download_pictures(served(m), m, ["dog"], tmp_path)
    fetcher = served(m)
    result = download_pictures(fetcher, m, ["dog", "cat"], tmp_path)
    assert (result.downloaded, result.skipped) == (("cat",), ("dog",))
    assert fetcher.requests == [raw_url(TEST_COMMIT, "assets/Cat/Flat/cat_flat.svg")]


def test_download_replaces_a_broken_existing_file(tmp_path: Path) -> None:
    (tmp_path / "dog.svg").write_bytes(b"<svg><path")
    result = download_pictures(served(manifest()), manifest(), ["dog"], tmp_path)
    assert result.downloaded == ("dog",)
    assert (tmp_path / "dog.svg").read_bytes() == SVG


def test_download_asks_each_picture_once(tmp_path: Path) -> None:
    m = manifest()
    fetcher = served(m)
    download_pictures(fetcher, m, ["dog", "dog", "dog"], tmp_path)
    assert len(fetcher.requests) == 1


def test_download_rejects_an_id_that_is_not_in_the_manifest(tmp_path: Path) -> None:
    fetcher = served(manifest())
    with pytest.raises(PictureError, match="unicorn"):
        download_pictures(fetcher, manifest(), ["dog", "unicorn"], tmp_path)
    assert fetcher.requests == []
    assert not list(tmp_path.glob("*.svg"))


def test_download_rejects_an_unsafe_svg_and_writes_nothing_for_it(tmp_path: Path) -> None:
    m = manifest()
    with pytest.raises(PictureError, match=r"dog: .*<script>"):
        download_pictures(served(m, b"<svg><script>x</script></svg>"), m, ["dog"], tmp_path)
    assert not (tmp_path / "dog.svg").exists()


def test_download_reports_a_failed_request_with_the_picture_id(tmp_path: Path) -> None:
    with pytest.raises(PictureError, match=r"dog: .*404"):
        download_pictures(FakeFetcher({}), manifest(), ["dog"], tmp_path)


# --- real fetcher (no network: only the refusals) ---------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://raw.githubusercontent.com/x",
        "https://example.com/x.svg",
        "file:///etc/passwd",
        "https://raw.githubusercontent.com.evil.test/x",
    ],
)
def test_the_real_fetcher_refuses_other_schemes_and_hosts(url: str) -> None:
    with pytest.raises(FetchError, match="refusing"):
        UrllibFetcher().get(url, max_bytes=10)
