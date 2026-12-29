from datetime import UTC, datetime

import pytest

from ingestion_api.core.security.quota import get_daily_window


def test_get_daily_window():
    now = datetime(2026, 12, 29, 15, 30, tzinfo=UTC)

    day, reset_at = get_daily_window(now)
    assert day == "2026-12-29"
    assert reset_at == datetime(2026, 12, 30, tzinfo=UTC)


def test_get_daily_window_year_transition():
    now = datetime(2026, 12, 31, 23, 59, tzinfo=UTC)

    day, reset_at = get_daily_window(now)
    assert day == "2026-12-31"
    assert reset_at == datetime(2027, 1, 1, tzinfo=UTC)


def test_daily_window_rejects_naive_datetime():
    with pytest.raises(ValueError):
        get_daily_window(datetime(2026, 12, 29))  # noqa: DTZ001
