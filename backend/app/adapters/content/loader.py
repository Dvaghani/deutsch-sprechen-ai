"""Validate ``content/`` and mirror it into the database."""

import logging
from pathlib import Path

from sqlalchemy import Engine, inspect

from app.adapters.content.files import read_content_dir
from app.adapters.db.engine import create_session_factory, session_scope
from app.adapters.db.repositories import SqlContentRepository
from app.adapters.db.tables import ExerciseRow, LessonRow, SkillItemRow
from app.domain.content import ContentSyncResult
from app.domain.content_validation import ContentReport

logger = logging.getLogger(__name__)

CONTENT_TABLES = (
    SkillItemRow.__tablename__,
    LessonRow.__tablename__,
    ExerciseRow.__tablename__,
)


class ContentLoadError(Exception):
    """Base class for reasons the content could not be loaded."""


class ContentInvalidError(ContentLoadError):
    def __init__(self, report: ContentReport) -> None:
        super().__init__(f"content has {len(report.errors)} errors; nothing was loaded")
        self.report = report


class ContentTablesMissingError(ContentLoadError):
    def __init__(self, missing: tuple[str, ...]) -> None:
        super().__init__(f"content tables missing ({', '.join(missing)}): run make migrate first")
        self.missing = missing


def load_content(root: Path, engine: Engine) -> tuple[ContentReport, ContentSyncResult]:
    """Validate ``root`` and, only if it has no errors, sync it into the database in one
    transaction. Raise ``ContentInvalidError`` or ``ContentTablesMissingError`` otherwise."""
    # The dictionary is not mirrored into the database, so its completeness must not block loading.
    report = read_content_dir(root, require_lexicon=False)
    if not report.ok:
        raise ContentInvalidError(report)
    existing = set(inspect(engine).get_table_names())
    missing = tuple(t for t in CONTENT_TABLES if t not in existing)
    if missing:
        raise ContentTablesMissingError(missing)
    factory = create_session_factory(engine)
    with session_scope(factory) as session:
        result = SqlContentRepository(session).replace_all(
            [s.item for s in report.skills], [b.item for b in report.bundles]
        )
    logger.info("content synced: changed=%s", result.changed)
    return report, result
