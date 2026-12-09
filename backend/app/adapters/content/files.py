"""Read ``content/`` from disk: parse every file, check the file-name rules, then run the
cross-file validator. Reading never stops at the first problem; every issue is collected."""

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ValidationError

from app.adapters.content.lexicon_files import read_lexicon
from app.adapters.pictures.manifest_file import (
    MANIFEST_RELATIVE_PATH,
    ManifestFileError,
    manifest_path,
    read_manifest,
)
from app.domain.content import LessonBundle, SkillItemSpec
from app.domain.content_validation import (
    ContentIssue,
    ContentReport,
    Sourced,
    error,
    validate_content,
)

logger = logging.getLogger(__name__)

SKILLS_DIRNAME = "skills"
LESSONS_DIRNAME = "lessons"
MAX_CONTENT_FILE_BYTES = 1_000_000


def _field_path(location: tuple[int | str, ...]) -> str:
    return ".".join(str(part) for part in location)


def _read_text(path: Path, source: str) -> tuple[str | None, list[ContentIssue]]:
    try:
        size = path.stat().st_size
        if size > MAX_CONTENT_FILE_BYTES:
            message = f"file is {size} bytes, more than the {MAX_CONTENT_FILE_BYTES} byte limit"
            return None, [error(source, "", message)]
        return path.read_text(encoding="utf-8"), []
    except UnicodeDecodeError as exc:
        return None, [error(source, "", f"not valid UTF-8: {exc.reason}")]
    except OSError as exc:
        return None, [error(source, "", f"cannot read file: {exc.strerror or exc}")]


def _parse_yaml(text: str) -> Any:  # parsed YAML is untyped until validated
    return yaml.safe_load(text)


def _parse_json(text: str) -> Any:  # parsed JSON is untyped until validated
    return json.loads(text)


def _load_file[M: BaseModel](
    path: Path,
    source: str,
    model: type[M],
    parse: Callable[[str], Any],
    id_of: Callable[[M], str],
    id_name: str,
) -> tuple[M | None, list[ContentIssue]]:
    text, issues = _read_text(path, source)
    if text is None:
        return None, issues
    try:
        data = parse(text)
    except (yaml.YAMLError, json.JSONDecodeError) as exc:
        return None, [error(source, "", f"cannot parse file: {exc}")]
    try:
        parsed = model.model_validate(data)
    except ValidationError as exc:
        return None, [
            error(source, _field_path(e["loc"]), e["msg"].removeprefix("Value error, "))
            for e in exc.errors()
        ]
    if id_of(parsed) != path.stem:
        issues.append(
            error(
                source,
                id_name,
                f"{id_of(parsed)!r} must equal the file name {path.stem!r}",
            )
        )
    return parsed, issues


def _files(
    directory: Path, suffix: str, wrong_suffix: str | None
) -> tuple[list[Path], list[ContentIssue]]:
    if not directory.is_dir():
        return [], []
    entries = sorted(p for p in directory.iterdir() if p.is_file())
    found = [p for p in entries if p.suffix == suffix]
    wrong = [
        error(f"{directory.name}/{p.name}", "", f"use the {suffix} extension, not {wrong_suffix}")
        for p in entries
        if wrong_suffix and p.suffix == wrong_suffix
    ]
    return found, wrong


def read_content_dir(
    root: Path, *, require_narration: bool = True, require_lexicon: bool = True
) -> ContentReport:
    """Parse and validate everything under ``root`` (``skills/*.yaml``, ``lessons/*.json``, and the
    picture manifest ``pictures/manifest.json`` that picture ids are checked against).

    ``require_narration=False`` tolerates slides without a narration script (see
    ``validate_content``); ``require_lexicon=False`` tolerates German words without a lexicon
    form. ``lexicon/`` is read when the folder exists."""
    issues: list[ContentIssue] = []
    if not root.is_dir():
        return ContentReport((), (), (error(str(root), "", "content folder does not exist"),))
    skills: list[Sourced[SkillItemSpec]] = []
    bundles: list[Sourced[LessonBundle]] = []

    paths, wrong = _files(root / SKILLS_DIRNAME, ".yaml", ".yml")
    issues.extend(wrong)
    for path in paths:
        source = f"{SKILLS_DIRNAME}/{path.name}"
        spec, file_issues = _load_file(
            path, source, SkillItemSpec, _parse_yaml, lambda s: s.skill_id, "skill_id"
        )
        issues.extend(file_issues)
        if spec is not None:
            skills.append(Sourced(source, spec))

    paths, wrong = _files(root / LESSONS_DIRNAME, ".json", None)
    issues.extend(wrong)
    for path in paths:
        source = f"{LESSONS_DIRNAME}/{path.name}"
        bundle, file_issues = _load_file(
            path,
            source,
            LessonBundle,
            _parse_json,
            lambda b: b.lesson.lesson_id,
            "lesson.lesson_id",
        )
        issues.extend(file_issues)
        if bundle is not None:
            bundles.append(Sourced(source, bundle))

    picture_ids: frozenset[str] | None = None
    try:
        picture_ids = frozenset(read_manifest(manifest_path(root)).pictures)
    except ManifestFileError as exc:
        issues.append(error(str(MANIFEST_RELATIVE_PATH), "", str(exc)))
    lexicon, lexicon_issues = read_lexicon(root)
    issues.extend(lexicon_issues)
    issues.extend(
        validate_content(
            skills,
            bundles,
            picture_ids,
            require_narration=require_narration,
            lexicon=lexicon,
            require_lexicon=require_lexicon,
        )
    )
    logger.info(
        "read content: %d skills, %d lessons, %d issues", len(skills), len(bundles), len(issues)
    )
    return ContentReport(tuple(skills), tuple(bundles), tuple(issues))
