import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy import Engine

from app.adapters.content.files import MAX_CONTENT_FILE_BYTES, read_content_dir
from app.adapters.content.loader import (
    ContentInvalidError,
    ContentTablesMissingError,
    load_content,
)
from app.adapters.db.engine import create_db_engine
from app.domain.content_validation import ContentReport
from app.settings import REPO_ROOT
from tests.content_builders import bundle_data, skill_data, write_test_manifest


def write_skill(root: Path, name: str | None = None, **overrides: Any) -> Path:
    data = skill_data(**overrides)
    ensure_manifest(root)
    path = root / "skills" / f"{name or data['skill_id']}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


def ensure_manifest(root: Path) -> None:
    if not (root / "pictures" / "manifest.json").exists():
        write_test_manifest(root)


def write_lesson(root: Path, lesson_id: str = "L1", **kwargs: object) -> Path:
    ensure_manifest(root)
    path = root / "lessons" / f"{lesson_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(bundle_data(lesson_id, **kwargs)), encoding="utf-8")  # type: ignore[arg-type]
    return path


def messages(report: ContentReport) -> list[str]:
    return [str(i) for i in report.errors]


def test_valid_folder_reads_without_issues(tmp_path: Path) -> None:
    write_skill(tmp_path)
    write_lesson(tmp_path)
    report = read_content_dir(tmp_path)
    assert report.ok
    assert report.issues == ()
    assert (len(report.skills), len(report.bundles), report.exercise_count) == (1, 1, 20)


def test_missing_folder_is_an_error(tmp_path: Path) -> None:
    report = read_content_dir(tmp_path / "nope")
    assert not report.ok
    assert "does not exist" in messages(report)[0]


def test_empty_folder_with_a_manifest_is_valid(tmp_path: Path) -> None:
    write_test_manifest(tmp_path)
    assert read_content_dir(tmp_path).issues == ()


def test_missing_manifest_is_an_error_that_names_the_command(tmp_path: Path) -> None:
    write_skill(tmp_path)
    (tmp_path / "pictures" / "manifest.json").unlink()
    report = read_content_dir(tmp_path)
    assert any("make pictures-manifest" in m for m in messages(report))


def test_missing_manifest_does_not_flood_with_unknown_picture_errors(tmp_path: Path) -> None:
    write_skill(tmp_path, vocab=[{"de": "der Hund", "en": "dog", "picture": "dog"}])
    (tmp_path / "pictures" / "manifest.json").unlink()
    assert len(messages(read_content_dir(tmp_path))) == 1


def test_broken_manifest_is_reported(tmp_path: Path) -> None:
    write_skill(tmp_path)
    (tmp_path / "pictures" / "manifest.json").write_text("{nope", encoding="utf-8")
    assert any("invalid" in m for m in messages(read_content_dir(tmp_path)))


def test_unknown_picture_id_is_reported_against_the_manifest(tmp_path: Path) -> None:
    write_skill(tmp_path, vocab=[{"de": "der Hund", "en": "dog", "picture": "unicorn"}])
    report = read_content_dir(tmp_path)
    assert any(
        "skills/grammar.a.yaml: vocab.0.picture" in m and "unicorn" in m for m in messages(report)
    )


def test_bad_yaml_is_reported_with_the_file_name(tmp_path: Path) -> None:
    path = tmp_path / "skills" / "grammar.bad.yaml"
    path.parent.mkdir()
    path.write_text("skill_id: [unclosed\n", encoding="utf-8")
    report = read_content_dir(tmp_path)
    assert any("skills/grammar.bad.yaml" in m and "cannot parse" in m for m in messages(report))


def test_bad_json_is_reported_with_the_file_name(tmp_path: Path) -> None:
    path = tmp_path / "lessons" / "L1.json"
    path.parent.mkdir()
    path.write_text("{not json", encoding="utf-8")
    report = read_content_dir(tmp_path)
    assert any("lessons/L1.json" in m and "cannot parse" in m for m in messages(report))


def test_yaml_that_is_not_a_mapping_is_a_schema_error(tmp_path: Path) -> None:
    path = tmp_path / "skills" / "grammar.a.yaml"
    path.parent.mkdir()
    path.write_text("- just\n- a list\n", encoding="utf-8")
    assert not read_content_dir(tmp_path).ok


def test_unsafe_yaml_tags_are_not_executed(tmp_path: Path) -> None:
    path = tmp_path / "skills" / "grammar.a.yaml"
    path.parent.mkdir()
    path.write_text("skill_id: !!python/object/apply:os.getcwd []\n", encoding="utf-8")
    report = read_content_dir(tmp_path)
    assert any("cannot parse" in m for m in messages(report))


def test_schema_error_names_the_file_and_field(tmp_path: Path) -> None:
    write_skill(tmp_path, level="C1")
    report = read_content_dir(tmp_path)
    assert any("skills/grammar.a.yaml: level:" in m for m in messages(report))


def test_unknown_field_is_a_schema_error(tmp_path: Path) -> None:
    write_skill(tmp_path, titel="typo")
    assert any("titel" in m for m in messages(read_content_dir(tmp_path)))


def test_nested_field_path_is_reported(tmp_path: Path) -> None:
    write_skill(tmp_path, examples=skill_data()["examples"][:2])
    assert any("examples" in m for m in messages(read_content_dir(tmp_path)))


def test_skill_file_name_must_equal_skill_id(tmp_path: Path) -> None:
    write_skill(tmp_path, name="grammar.other")
    report = read_content_dir(tmp_path)
    assert any(
        "skills/grammar.other.yaml: skill_id" in m and "'grammar.a'" in m for m in messages(report)
    )


def test_lesson_file_name_must_equal_lesson_id(tmp_path: Path) -> None:
    write_skill(tmp_path)
    path = write_lesson(tmp_path, "L1")
    path.rename(path.with_name("renamed.json"))
    report = read_content_dir(tmp_path)
    assert any("lessons/renamed.json: lesson.lesson_id" in m for m in messages(report))


def test_yml_extension_is_flagged_instead_of_silently_ignored(tmp_path: Path) -> None:
    write_skill(tmp_path).rename(tmp_path / "skills" / "grammar.a.yml")
    assert any("use the .yaml extension" in m for m in messages(read_content_dir(tmp_path)))


def test_non_content_files_are_ignored(tmp_path: Path) -> None:
    write_skill(tmp_path)
    (tmp_path / "skills" / "README.md").write_text("notes", encoding="utf-8")
    assert read_content_dir(tmp_path).ok


def test_oversized_file_is_rejected_without_parsing(tmp_path: Path) -> None:
    path = tmp_path / "skills" / "grammar.big.yaml"
    path.parent.mkdir()
    path.write_text("x: " + "a" * MAX_CONTENT_FILE_BYTES, encoding="utf-8")
    assert any("byte limit" in m for m in messages(read_content_dir(tmp_path)))


def test_invalid_utf8_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "skills" / "grammar.a.yaml"
    path.parent.mkdir()
    path.write_bytes(b"title: \xff\xfe\n")
    assert any("UTF-8" in m for m in messages(read_content_dir(tmp_path)))


def test_umlauts_survive_reading(tmp_path: Path) -> None:
    write_skill(tmp_path, title="Käse, Größe, Straße")
    assert read_content_dir(tmp_path).skills[0].item.title == "Käse, Größe, Straße"


def test_cross_file_errors_surface_through_the_reader(tmp_path: Path) -> None:
    write_skill(tmp_path)
    write_lesson(tmp_path, exercise_count=2)
    assert any("at least 20" in m for m in messages(read_content_dir(tmp_path)))


def test_the_real_content_folder_validates_with_no_errors_or_warnings() -> None:
    # Every slide is narrated and every German word has a lexicon entry, so all rules apply.
    report = read_content_dir(REPO_ROOT / "content")
    assert report.errors == ()
    assert report.warnings == ()
    assert {s.item.skill_id for s in report.skills} >= {
        "grammar.articles.nominative",
        "grammar.accusative.articles",
    }


def test_real_skill_examples_are_in_curriculum_order() -> None:
    report = read_content_dir(REPO_ROOT / "content")
    by_id = {s.item.skill_id: s.item for s in report.skills}
    accusative = by_id["grammar.accusative.articles"]
    assert accusative.prerequisites == ("grammar.articles.nominative",)
    assert by_id["grammar.articles.nominative"].order < accusative.order


# --- loader -------------------------------------------------------------------------------


def test_load_content_syncs_a_valid_folder(tmp_path: Path, migrated_engine: Engine) -> None:
    write_skill(tmp_path)
    write_lesson(tmp_path)
    report, result = load_content(tmp_path, migrated_engine)
    assert report.ok
    assert (result.skills.inserted, result.lessons.inserted, result.exercises.inserted) == (
        1,
        1,
        20,
    )


def test_load_content_is_idempotent(tmp_path: Path, migrated_engine: Engine) -> None:
    write_skill(tmp_path)
    write_lesson(tmp_path)
    load_content(tmp_path, migrated_engine)
    _, second = load_content(tmp_path, migrated_engine)
    assert not second.changed
    assert second.exercises.unchanged == 20


def test_load_content_refuses_invalid_content_and_writes_nothing(
    tmp_path: Path, migrated_engine: Engine
) -> None:
    write_skill(tmp_path)
    write_lesson(tmp_path, exercise_count=2)
    with pytest.raises(ContentInvalidError) as caught:
        load_content(tmp_path, migrated_engine)
    assert not caught.value.report.ok
    with migrated_engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT COUNT(*) FROM skill_items").scalar() == 0


def test_load_content_asks_for_a_migration_when_tables_are_missing(tmp_path: Path) -> None:
    write_skill(tmp_path)
    engine = create_db_engine(f"sqlite:///{tmp_path / 'empty.db'}")
    try:
        with pytest.raises(ContentTablesMissingError, match="make migrate"):
            load_content(tmp_path, engine)
    finally:
        engine.dispose()
