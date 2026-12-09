from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import Engine

from app.adapters.db.engine import SessionFactory, create_db_engine, create_session_factory
from tests.alembic_helpers import alembic_config


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    return f"sqlite:///{tmp_path / 'test.db'}"


@pytest.fixture
def migrated_engine(db_url: str) -> Iterator[Engine]:
    """A temporary SQLite database built by the real migration."""
    command.upgrade(alembic_config(db_url), "head")
    engine = create_db_engine(db_url)
    yield engine
    engine.dispose()


@pytest.fixture
def session_factory(migrated_engine: Engine) -> SessionFactory:
    return create_session_factory(migrated_engine)
