from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
import redis
from django.test import override_settings

from weather.exceptions import ProviderError
from weather.provider_budget import OpenWeatherRequestBudget


@override_settings(
    REDIS_URL="redis://redis:6379/0",
    OPENWEATHER_REQUEST_BUDGET_PER_MINUTE=30,
    OPENWEATHER_REQUEST_BUDGET_PER_MONTH=10000,
)
def test_budget_atomically_counts_minute_and_month_windows():
    client = Mock()
    client.eval.return_value = 1
    now = datetime(2026, 11, 26, 20, 30, tzinfo=UTC)

    OpenWeatherRequestBudget(client=client, clock=lambda: now).consume()

    args = client.eval.call_args.args
    assert args[0].count("INCR") == 2
    assert args[1] == 2
    assert f"minute:{int(now.timestamp()) // 60}" in args[2]
    assert "month:202611" in args[3]
    assert args[4:6] == (30, 10000)


@override_settings(OPENWEATHER_REQUEST_BUDGET_PER_MINUTE=1)
def test_budget_denial_raises_safe_provider_error():
    client = Mock()
    client.eval.return_value = 0
    with pytest.raises(ProviderError, match="provider_request_budget_exhausted"):
        OpenWeatherRequestBudget(client=client).consume()


def test_budget_fails_closed_when_redis_unavailable():
    client = Mock()
    client.eval.side_effect = redis.ConnectionError("private connection detail")
    with pytest.raises(ProviderError, match="provider_budget_unavailable") as error:
        OpenWeatherRequestBudget(client=client).consume()
    assert "private" not in str(error.value)


@pytest.mark.integration
@override_settings(
    REDIS_URL="redis://redis:6379/0",
    OPENWEATHER_REQUEST_BUDGET_PER_MINUTE=4,
    OPENWEATHER_REQUEST_BUDGET_PER_MONTH=4,
)
def test_real_redis_budget_is_atomic_under_concurrent_consumers():
    import redis as redis_client

    now = datetime(2099, 2, 3, 4, 5, tzinfo=UTC)
    minute = int(now.timestamp()) // 60
    keys = [
        f"weather:provider-budget:v1:openweather:minute:{minute}",
        "weather:provider-budget:v1:openweather:month:209902",
    ]
    client = redis_client.Redis.from_url("redis://redis:6379/0")
    client.delete(*keys)

    def consume():
        try:
            OpenWeatherRequestBudget(client=client, clock=lambda: now).consume()
            return True
        except ProviderError as exc:
            if exc.code == "provider_request_budget_exhausted":
                return False
            raise

    try:
        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(lambda _: consume(), range(24)))
        assert sum(results) == 4
        assert [client.get(key) for key in keys] == [b"4", b"4"]
    finally:
        client.delete(*keys)
