"""Reading and atomically writing ``review.json`` (the local verification verdicts)."""

import json
import os
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from app.domain.clip_review import ReviewBook, Verdict


class ReviewStoreError(Exception):
    """``review.json`` exists but cannot be read, or could not be written."""


def utc_now() -> datetime:
    return datetime.now(UTC)


class ReviewStore:
    def __init__(self, path: Path, now: Callable[[], datetime] = utc_now) -> None:
        self.path = path
        self._now = now

    def exists(self) -> bool:
        return self.path.is_file()

    def load(self) -> ReviewBook:
        """The stored book, or an empty one when the file does not exist yet.

        A corrupt file raises instead of being reset, so verdicts are never lost silently.
        """
        if not self.exists():
            return ReviewBook()
        try:
            return ReviewBook.model_validate_json(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, ValidationError) as exc:
            raise ReviewStoreError(
                f"{self.path} is corrupt or unreadable and was left untouched. Fix it by hand "
                f"or delete it to start over.\n{exc}"
            ) from exc

    def save(self, book: ReviewBook) -> None:
        """Write via a temp file in the same folder and ``os.replace`` (all or nothing)."""
        payload = json.dumps(
            book.model_dump(mode="json"), indent=2, sort_keys=True, ensure_ascii=False
        )
        temp_name = ""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temp_name = handle.name
                handle.write(payload + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.path)
        except OSError as exc:
            if temp_name:
                Path(temp_name).unlink(missing_ok=True)
            raise ReviewStoreError(f"Could not write {self.path}: {exc}") from exc

    def set_verdict(self, file_name: str, verdict: Verdict) -> None:
        self.save(self.load().with_verdict(file_name, verdict, self._now()))

    def clear(self, file_name: str) -> None:
        """Forget a verdict (the file was replaced by an unverified recording)."""
        book = self.load()
        if book.verdict_for(file_name) is not None:
            self.save(book.without(file_name))
