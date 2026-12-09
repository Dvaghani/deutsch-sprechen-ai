"""The audio choices persisted as a small JSON file (``TUTOR_AUDIO_SETTINGS_PATH``)."""

import json
import logging
import os
import tempfile
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from app.domain.audio_settings import AudioChoices

logger = logging.getLogger(__name__)


class AudioChoicesStore:
    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self, defaults: AudioChoices) -> AudioChoices:
        """The saved choices, field by field: a value that is no longer valid (an engine that
        was removed) and any unknown key fall back to ``defaults`` and are
        logged. A missing or unreadable file gives ``defaults``."""
        try:
            raw = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return defaults
        except OSError:
            logger.exception("Could not read the audio settings file; using the defaults")
            return defaults
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            logger.exception("Audio settings file is not valid JSON; using the defaults")
            return defaults
        if not isinstance(data, dict):
            logger.warning("Audio settings file is not a JSON object; using the defaults")
            return defaults
        chosen = defaults.model_dump()
        for name, field in AudioChoices.model_fields.items():
            if name not in data:
                continue
            try:
                chosen[name] = TypeAdapter(field.rebuild_annotation()).validate_python(data[name])
            except ValidationError:
                logger.warning(
                    "Saved audio setting %r has an invalid value; using the default", name
                )
        ignored = sorted(set(data) - set(AudioChoices.model_fields))
        if ignored:
            logger.warning("Ignoring unknown saved audio settings: %s", ", ".join(ignored))
        return AudioChoices.model_validate(chosen)

    def save(self, choices: AudioChoices) -> None:
        """Write atomically so a crash never leaves a half-written file."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        handle, temp_name = tempfile.mkstemp(dir=self._path.parent, suffix=".tmp")
        temp = Path(temp_name)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                stream.write(choices.model_dump_json(indent=2) + "\n")
            temp.replace(self._path)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
