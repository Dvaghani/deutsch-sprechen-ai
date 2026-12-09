"""Read and write ``content/lexicon/`` (``entries.json`` and ``forms.json``).

Reading collects every problem as a ``ContentIssue`` instead of stopping at the first. A content
folder without a ``lexicon`` directory simply has no dictionary yet (``None``, no issue).
"""

import json
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter, ValidationError

from app.domain.content_validation import ContentIssue, error
from app.domain.lexicon import (
    FormLink,
    Lexicon,
    LexiconEntry,
    dumps_entries,
    dumps_forms,
    is_form_key,
)

LEXICON_DIRNAME = "lexicon"
ENTRIES_FILENAME = "entries.json"
FORMS_FILENAME = "forms.json"
ENTRIES_SOURCE = f"{LEXICON_DIRNAME}/{ENTRIES_FILENAME}"
FORMS_SOURCE = f"{LEXICON_DIRNAME}/{FORMS_FILENAME}"
MAX_LEXICON_FILE_BYTES = 16_000_000

_LINKS = TypeAdapter(tuple[FormLink, ...])


def _load_json_object(path: Path, source: str) -> tuple[dict[str, Any] | None, list[ContentIssue]]:
    try:
        if path.stat().st_size > MAX_LEXICON_FILE_BYTES:
            return None, [error(source, "", f"file is larger than {MAX_LEXICON_FILE_BYTES} bytes")]
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, [error(source, "", "file is missing")]
    except UnicodeDecodeError as exc:
        return None, [error(source, "", f"not valid UTF-8: {exc.reason}")]
    except OSError as exc:
        return None, [error(source, "", f"cannot read file: {exc.strerror or exc}")]
    except json.JSONDecodeError as exc:
        return None, [error(source, "", f"cannot parse file: {exc}")]
    if not isinstance(data, dict):
        return None, [error(source, "", "the top level must be a JSON object")]
    return data, []


def _parse_entries(data: dict[str, Any]) -> tuple[dict[str, LexiconEntry], list[ContentIssue]]:
    entries: dict[str, LexiconEntry] = {}
    issues: list[ContentIssue] = []
    for key, raw in data.items():
        try:
            entry = LexiconEntry.model_validate(raw)
        except ValidationError as exc:
            issues.extend(
                error(
                    ENTRIES_SOURCE,
                    ".".join([key, *map(str, e["loc"])]),
                    e["msg"].removeprefix("Value error, "),
                )
                for e in exc.errors()
            )
            continue
        if entry.lemma_id != key:
            issues.append(error(ENTRIES_SOURCE, key, f"key must equal lemma_id {entry.lemma_id!r}"))
            continue
        entries[key] = entry
    return entries, issues


def _parse_forms(
    data: dict[str, Any],
) -> tuple[dict[str, tuple[FormLink, ...]], list[ContentIssue]]:
    forms: dict[str, tuple[FormLink, ...]] = {}
    issues: list[ContentIssue] = []
    for key, raw in data.items():
        if not is_form_key(key):
            issues.append(
                error(FORMS_SOURCE, key, "form must be one lower-case word as tokenize() gives it")
            )
            continue
        try:
            links = _LINKS.validate_python(raw)
        except ValidationError as exc:
            issues.extend(
                error(
                    FORMS_SOURCE,
                    ".".join([key, *map(str, e["loc"])]),
                    e["msg"].removeprefix("Value error, "),
                )
                for e in exc.errors()
            )
            continue
        if not links:
            issues.append(error(FORMS_SOURCE, key, "a form needs at least one link"))
            continue
        forms[key] = links
    return forms, issues


def read_lexicon(root: Path) -> tuple[Lexicon | None, list[ContentIssue]]:
    """Parse ``<root>/lexicon``. ``None`` when the directory does not exist or a file cannot be
    parsed at all; individual bad entries or forms are reported and left out."""
    directory = root / LEXICON_DIRNAME
    if not directory.is_dir():
        return None, []
    raw_entries, entry_issues = _load_json_object(directory / ENTRIES_FILENAME, ENTRIES_SOURCE)
    raw_forms, form_issues = _load_json_object(directory / FORMS_FILENAME, FORMS_SOURCE)
    issues = [*entry_issues, *form_issues]
    if raw_entries is None or raw_forms is None:
        return None, issues
    entries, more = _parse_entries(raw_entries)
    forms, more_forms = _parse_forms(raw_forms)
    return Lexicon(entries, forms), [*issues, *more, *more_forms]


def read_lexicon_texts(root: Path) -> tuple[str | None, str | None]:
    """The raw text of both files (``None`` where missing), to compare with canonical output."""
    directory = root / LEXICON_DIRNAME

    def text(name: str) -> str | None:
        try:
            return (directory / name).read_text(encoding="utf-8")
        except FileNotFoundError:
            return None

    return text(ENTRIES_FILENAME), text(FORMS_FILENAME)


def write_lexicon(root: Path, lexicon: Lexicon) -> None:
    """Write both files in canonical (sorted, stable) format."""
    directory = root / LEXICON_DIRNAME
    directory.mkdir(parents=True, exist_ok=True)
    (directory / ENTRIES_FILENAME).write_text(dumps_entries(lexicon.entries), encoding="utf-8")
    (directory / FORMS_FILENAME).write_text(dumps_forms(lexicon.forms), encoding="utf-8")
