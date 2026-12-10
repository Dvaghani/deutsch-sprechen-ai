"""Unit tests for the in-memory daily usage counters."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.domain.quota import DailyQuota


class FakeClock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(datetime(2026, 12, 9, 23, 59, tzinfo=UTC))


def test_consumes_up_to_the_limit_then_refuses(clock: FakeClock) -> None:
    quota = DailyQuota(clock)
    assert [quota.try_consume("k", 2) for _ in range(3)] == [True, True, False]
    assert quota.used("k") == 2


def test_refused_consume_counts_nothing(clock: FakeClock) -> None:
    quota = DailyQuota(clock)
    assert quota.try_consume("k", 5, amount=4)
    assert not quota.try_consume("k", 5, amount=2)
    assert quota.used("k") == 4
    assert quota.try_consume("k", 5, amount=1)


def test_keys_are_independent(clock: FakeClock) -> None:
    quota = DailyQuota(clock)
    assert quota.try_consume("a", 1)
    assert not quota.try_consume("a", 1)
    assert quota.try_consume("b", 1)


def test_counters_start_again_on_the_next_utc_day(clock: FakeClock) -> None:
    quota = DailyQuota(clock)
    assert quota.try_consume("k", 1)
    clock.now += timedelta(minutes=1)  # 00:00 UTC next day
    assert quota.used("k") == 0
    assert quota.try_consume("k", 1)


def test_day_is_taken_in_utc_whatever_the_clock_zone() -> None:
    # 22:00 on Dec 9 in UTC-5 is already Dec 10 in UTC.
    clock = FakeClock(
        datetime(2026, 12, 10, 3, 0, tzinfo=UTC).astimezone(timezone(timedelta(hours=-5)))
    )
    quota = DailyQuota(clock)
    quota.add("k", 3)
    clock.now = datetime(2026, 12, 10, 23, 0, tzinfo=UTC)
    assert quota.used("k") == 3


def test_add_counts_past_the_limit(clock: FakeClock) -> None:
    quota = DailyQuota(clock)
    quota.add("k", 10)
    assert quota.used("k") == 10
    assert not quota.try_consume("k", 5)


def test_negative_amounts_are_rejected(clock: FakeClock) -> None:
    quota = DailyQuota(clock)
    with pytest.raises(ValueError, match="negative"):
        quota.add("k", -1)
    with pytest.raises(ValueError, match="negative"):
        quota.try_consume("k", 5, amount=-1)
