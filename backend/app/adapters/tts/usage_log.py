"""Append-only JSONL log of real TTS synthesis calls (cache misses only).

Records timestamp, backend name, language and character count — never raw learner text — so the
learner can track billed TTS characters today and month-to-date.
"""

import json
import logging
import threading
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from app.domain.speech_markup import SpeechLanguage

logger = logging.getLogger(__name__)


class UsageBucket(BaseModel):
    model_config = ConfigDict(frozen=True)

    total_chars: int
    by_backend: dict[str, int]


class TtsUsageSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    today: UsageBucket
    month: UsageBucket


def _parse_utc_timestamp(raw: object) -> datetime | None:
    if not isinstance(raw, str):
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def summarize_usage_lines(lines: Iterable[str], now: datetime) -> TtsUsageSummary:
    """Aggregate today and month-to-date billed characters per backend from JSONL lines."""
    now_utc = now.astimezone(UTC) if now.tzinfo is not None else now.replace(tzinfo=UTC)
    today_date = now_utc.date()
    month_key = (now_utc.year, now_utc.month)

    today_by_backend: dict[str, int] = {}
    month_by_backend: dict[str, int] = {}

    for line_no, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            entry = json.loads(stripped)
        except json.JSONDecodeError:
            logger.warning("Skipping malformed TTS usage line %d", line_no)
            continue
        if not isinstance(entry, dict):
            continue
        ts = _parse_utc_timestamp(entry.get("ts"))
        backend = entry.get("backend")
        chars = entry.get("chars")
        if (
            ts is None
            or not isinstance(backend, str)
            or not backend
            or not isinstance(chars, int)
            or isinstance(chars, bool)
            or chars < 0
        ):
            continue
        if (ts.year, ts.month) == month_key:
            month_by_backend[backend] = month_by_backend.get(backend, 0) + chars
        if ts.date() == today_date:
            today_by_backend[backend] = today_by_backend.get(backend, 0) + chars

    return TtsUsageSummary(
        today=UsageBucket(
            total_chars=sum(today_by_backend.values()),
            by_backend=dict(sorted(today_by_backend.items())),
        ),
        month=UsageBucket(
            total_chars=sum(month_by_backend.values()),
            by_backend=dict(sorted(month_by_backend.items())),
        ),
    )


class TtsUsageLog:
    """Thread-safe JSONL writer and reader for TTS synthesis character counts."""

    def __init__(
        self,
        path: Path,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._path = path
        self._clock = clock
        self._lock = threading.Lock()

    @property
    def path(self) -> Path:
        return self._path

    def record(self, backend: str, language: SpeechLanguage, chars: int) -> None:
        """Append one synthesis usage event. Safe for concurrent calls."""
        if chars <= 0:
            return
        timestamp = self._clock().astimezone(UTC).isoformat().replace("+00:00", "Z")
        payload = json.dumps(
            {"ts": timestamp, "backend": backend, "lang": language, "chars": chars},
            ensure_ascii=False,
        )
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as handle:
                handle.write(payload + "\n")

    def summarize(self, now: datetime | None = None) -> TtsUsageSummary:
        """Compute today and month-to-date usage totals from the log file."""
        reference = now or self._clock()
        with self._lock:
            if not self._path.exists():
                return summarize_usage_lines((), reference)
            text = self._path.read_text(encoding="utf-8")
        return summarize_usage_lines(text.splitlines(), reference)
