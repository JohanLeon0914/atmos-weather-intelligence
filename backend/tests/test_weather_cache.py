import time
from unittest.mock import Mock

import pytest
from django.core.cache import cache
from django.test import override_settings

from weather.cache import WeatherCache


def test_cache_rejects_unknown_schema():
    backend = Mock()
    backend.get.return_value = {"schema_version": 99}
    assert WeatherCache(backend).get("city", "demo") is None


def test_cache_failures_are_non_fatal():
    backend = Mock()
    backend.get.side_effect = ConnectionError
    backend.set.side_effect = ConnectionError
    weather_cache = WeatherCache(backend)
    assert weather_cache.get("city", "demo") is None
    weather_cache.set("city", "demo", {"schema_version": 1})


@pytest.mark.integration
@override_settings(WEATHER_CACHE_TTL_SECONDS=1)
def test_real_redis_cache_population_and_expiration():
    weather_cache = WeatherCache(cache)
    key = weather_cache.key("expiry-city", "demo")
    cache.delete(key)
    weather_cache.set("expiry-city", "demo", {"schema_version": 1, "observation_id": 1})
    assert weather_cache.get("expiry-city", "demo")["observation_id"] == 1
    deadline = time.monotonic() + 2.5
    while time.monotonic() < deadline and weather_cache.get("expiry-city", "demo") is not None:
        time.sleep(0.05)
    assert weather_cache.get("expiry-city", "demo") is None
