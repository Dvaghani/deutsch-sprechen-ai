from argparse import Namespace
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, inspect

from app.adapters.db.engine import create_db_engine
from app.adapters.db.tables import Base
from app.settings import Settings
from tests.alembic_helpers import alembic_config

EXPECTED_TABLES = {
    "learners",
    "skill_states",
    "error_records",
    "patterns",
    "session_summaries",
    "learner_facts",
}


CONTENT_TABLES = {"skill_items", "lessons", "exercises"}
PROGRESS_TABLES = {"lesson_progress", "exercise_results"}
LIVE_SESSION_TABLES = {"live_sessions"}


def test_upgrade_head_creates_all_tables(migrated_engine: Engine) -> None:
    tables = set(inspect(migrated_engine).get_table_names())
    all_app_tables = EXPECTED_TABLES | CONTENT_TABLES | PROGRESS_TABLES | LIVE_SESSION_TABLES
    assert tables >= all_app_tables
    assert tables - all_app_tables == {"alembic_version"}


def test_content_tables_are_shared_and_carry_no_learner_id(migrated_engine: Engine) -> None:
    inspector = inspect(migrated_engine)
    for table in CONTENT_TABLES:
        assert "learner_id" not in {c["name"] for c in inspector.get_columns(table)}, table


def test_content_tables_have_the_specified_columns(migrated_engine: Engine) -> None:
    inspector = inspect(migrated_engine)
    columns = {t: {c["name"] for c in inspector.get_columns(t)} for t in CONTENT_TABLES}
    assert columns["skill_items"] == {
        "skill_id", "kind", "level", "order", "title", "rule_en",
        "examples", "prerequisites", "common_errors", "topic", "vocab",
    }  # fmt: skip
    assert columns["lessons"] == {"lesson_id", "level", "goal", "skill_ids", "payload"}
    assert columns["exercises"] >= {
        "exercise_id",
        "lesson_id",
        "skill_id",
        "mode",
        "type",
        "payload",
    }


def test_skill_item_order_is_unique(migrated_engine: Engine) -> None:
    uniques = inspect(migrated_engine).get_unique_constraints("skill_items")
    assert [u["column_names"] for u in uniques] == [["order"]]


def test_exercises_cascade_from_lessons(migrated_engine: Engine) -> None:
    (fk,) = inspect(migrated_engine).get_foreign_keys("exercises")
    assert fk["referred_table"] == "lessons"
    assert fk["options"]["ondelete"] == "CASCADE"


def test_downgrade_to_0001_drops_only_the_content_tables(
    db_url: str, migrated_engine: Engine
) -> None:
    command.downgrade(alembic_config(db_url), "0001")
    tables = set(inspect(migrated_engine).get_table_names())
    assert not tables & CONTENT_TABLES
    assert tables >= EXPECTED_TABLES
    command.upgrade(alembic_config(db_url), "head")
    assert set(inspect(migrated_engine).get_table_names()) >= CONTENT_TABLES


def test_every_table_carries_an_indexed_learner_id(migrated_engine: Engine) -> None:
    inspector = inspect(migrated_engine)
    for table in EXPECTED_TABLES | PROGRESS_TABLES | LIVE_SESSION_TABLES:
        columns = {c["name"] for c in inspector.get_columns(table)}
        assert "learner_id" in columns, table
        if table == "learners":
            continue
        leading = [
            index["column_names"][0] for index in inspector.get_indexes(table)
        ] + inspector.get_pk_constraint(table)["constrained_columns"][:1]
        assert "learner_id" in leading, table


def test_downgrade_to_0003_drops_only_the_progress_tables(
    db_url: str, migrated_engine: Engine
) -> None:
    command.downgrade(alembic_config(db_url), "0003")
    tables = set(inspect(migrated_engine).get_table_names())
    assert not tables & (PROGRESS_TABLES | LIVE_SESSION_TABLES)
    assert tables >= EXPECTED_TABLES | CONTENT_TABLES
    command.upgrade(alembic_config(db_url), "head")
    assert set(inspect(migrated_engine).get_table_names()) >= (
        PROGRESS_TABLES | LIVE_SESSION_TABLES
    )


def test_downgrade_to_0004_drops_only_live_sessions(db_url: str, migrated_engine: Engine) -> None:
    command.downgrade(alembic_config(db_url), "0004")
    tables = set(inspect(migrated_engine).get_table_names())
    assert not tables & LIVE_SESSION_TABLES
    assert tables >= EXPECTED_TABLES | CONTENT_TABLES | PROGRESS_TABLES
    command.upgrade(alembic_config(db_url), "head")
    assert set(inspect(migrated_engine).get_table_names()) >= LIVE_SESSION_TABLES


def test_migrated_schema_matches_the_orm_metadata(migrated_engine: Engine) -> None:
    with migrated_engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        assert compare_metadata(context, Base.metadata) == []


def test_downgrade_base_removes_everything(db_url: str, migrated_engine: Engine) -> None:
    command.downgrade(alembic_config(db_url), "base")
    assert set(inspect(migrated_engine).get_table_names()) <= {"alembic_version"}


def test_upgrade_is_repeatable(db_url: str, migrated_engine: Engine) -> None:
    command.upgrade(alembic_config(db_url), "head")
    assert set(inspect(migrated_engine).get_table_names()) >= EXPECTED_TABLES


def test_x_argument_url_overrides_the_configured_one(tmp_path: Path) -> None:
    configured = tmp_path / "configured.db"
    override = tmp_path / "override.db"
    config = alembic_config(f"sqlite:///{configured}")
    config.cmd_opts = Namespace(x=[f"url=sqlite:///{override}"])
    command.upgrade(config, "head")
    assert override.is_file()
    assert not configured.exists()


def test_engine_creates_the_database_folder(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "dir" / "app.db"
    engine = create_db_engine(f"sqlite:///{path}")
    try:
        with engine.connect():
            pass
    finally:
        engine.dispose()
    assert path.parent.is_dir()


def test_sqlite_foreign_keys_are_enforced(migrated_engine: Engine) -> None:
    with migrated_engine.connect() as connection:
        value = connection.exec_driver_sql("PRAGMA foreign_keys").scalar()
    assert value == 1


def test_default_database_url_points_into_the_repo_data_folder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TUTOR_DATABASE_URL", raising=False)
    url = Settings(_env_file=None).database_url
    assert url.startswith("sqlite:///")
    assert url.endswith("/data/tutor.db")
