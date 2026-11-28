from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import Mock

import httpx
import pytest
from django.test import override_settings

from weather.exceptions import ProviderError
from weather.models import City
from weather.providers.demo import DemoWeatherProvider
from weather.providers.factory import build_weather_provider
from weather.providers.openweather import OpenWeatherProvider


def city(provider="openweather"):
    return City(
        name="Bogota",
        normalized_name="bogota",
        country_code="CO",
        latitude=Decimal("4.711000"),
        longitude=Decimal("-74.072100"),
        provider=provider,
    )


def response(status=200, payload=None, headers=None):
    request = httpx.Request("GET", "https://api.openweathermap.org/data/2.5/weather")
    return httpx.Response(status, json=payload, headers=headers, request=request)


def test_demo_provider_is_deterministic_and_labelled():
    provider = DemoWeatherProvider()
    target = city("demo")
    first = provider.fetch_current(target)
    second = provider.fetch_current(target)
    assert first == second
    assert first.provider == "demo"


def test_demo_provider_rejects_non_demo_city():
    with pytest.raises(ProviderError, match="demo_city_unsupported"):
        DemoWeatherProvider().fetch_current(city())


def test_openweather_normalizes_response():
    client = Mock()
    client.get.return_value = response(
        payload={
            "dt": 1_700_000_000,
            "id": 123,
            "main": {"temp": 18.126, "humidity": 72},
            "wind": {"speed": 2.345},
        }
    )
    result = OpenWeatherProvider("secret", "https://example.test", 5, 0, client).fetch_current(
        city()
    )
    assert result.temperature_c == Decimal("18.13")
    assert result.wind_speed_mps == Decimal("2.35")
    assert result.timestamp == datetime.fromtimestamp(1_700_000_000, UTC)


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, "provider_authentication_failed"),
        (404, "city_not_found"),
        (429, "provider_rate_limited"),
        (500, "provider_unavailable"),
    ],
)
def test_openweather_maps_http_errors(status, code):
    client = Mock()
    client.get.return_value = response(status)
    with pytest.raises(ProviderError, match=code):
        OpenWeatherProvider("secret", "https://example.test", 5, 0, client).fetch_current(city())


def test_openweather_retries_transient_failure_and_honors_retry_after():
    client, sleeper, budget = Mock(), Mock(), Mock()
    client.get.side_effect = [
        response(429, headers={"Retry-After": "1"}),
        response(
            payload={"dt": 1_700_000_000, "main": {"temp": 1, "humidity": 2}, "wind": {"speed": 3}}
        ),
    ]
    OpenWeatherProvider(
        "secret", "https://example.test", 5, 1, client, sleeper, budget
    ).fetch_current(city())
    sleeper.assert_called_once_with(1.0)
    assert budget.consume.call_count == 2


def test_openweather_rejects_malformed_response():
    client = Mock()
    client.get.return_value = response(payload={"dt": "bad"})
    with pytest.raises(ProviderError, match="provider_invalid_response"):
        OpenWeatherProvider("secret", "https://example.test", 5, 0, client).fetch_current(city())


def test_openweather_maps_timeout_without_leaking_details():
    client = Mock()
    client.get.side_effect = httpx.ReadTimeout("secret-url")
    with pytest.raises(ProviderError, match="provider_timeout"):
        OpenWeatherProvider("secret", "https://example.test", 5, 0, client).fetch_current(city())


@override_settings(WEATHER_PROVIDER="demo")
def test_factory_selects_demo():
    assert isinstance(build_weather_provider(), DemoWeatherProvider)


@override_settings(WEATHER_PROVIDER="invalid")
def test_factory_rejects_unknown_provider():
    with pytest.raises(ProviderError, match="unknown_provider"):
        build_weather_provider()
