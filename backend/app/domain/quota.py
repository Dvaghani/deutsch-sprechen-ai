"""Daily usage counters: how much each key has used on the current UTC day.

Pure logic with an injectable clock and no I/O. The counters live in memory, so they reset when the
process restarts; with one server process that is acceptable. A shared store (Redis, a table) would
replace this class when the app runs on more than one process.
"""

import threading
from collections.abc import Callable
from datetime import UTC, date, datetime

DAILY_LIMIT_MESSAGE = "You've reached today's free practice limit. Come back tomorrow!"
DAILY_AI_QUOTA_MESSAGE = "The free tutor has used up today's AI quota. Please come back tomorrow."
DAILY_VOICE_BUDGET_MESSAGE = (
    "The free voice budget for today is used up. Lessons continue as text; come back tomorrow."
)

Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


class DailyQuota:
    """Per-key counters that start again at zero on each UTC day. Thread-safe."""

    def __init__(self, clock: Clock = _utc_now) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._day: date = clock().astimezone(UTC).date()
        self._used: dict[str, int] = {}

    def _roll_day(self) -> None:
        today = self._clock().astimezone(UTC).date()
        if today != self._day:
            self._day = today
            self._used.clear()

    def used(self, key: str) -> int:
        with self._lock:
            self._roll_day()
            return self._used.get(key, 0)

    def add(self, key: str, amount: int) -> None:
        """Count ``amount`` units for ``key``, even past a limit (usage already spent)."""
        if amount < 0:
            raise ValueError("amount must not be negative")
        with self._lock:
            self._roll_day()
            self._used[key] = self._used.get(key, 0) + amount

    def try_consume(self, key: str, limit: int, amount: int = 1) -> bool:
        """Count ``amount`` units if the key stays within ``limit``; return whether it did.

        Nothing is counted when the answer is ``False``. Check and count are one atomic step.
        """
        if amount < 0:
            raise ValueError("amount must not be negative")
        with self._lock:
            self._roll_day()
            current = self._used.get(key, 0)
            if current + amount > limit:
                return False
            self._used[key] = current + amount
            return True
