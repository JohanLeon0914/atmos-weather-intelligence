from decimal import Decimal
from importlib import import_module
from unittest.mock import Mock

import pytest
from django.apps import apps
from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from rest_framework.test import APIClient

from weather.city_discovery import CityDiscoveryService
from weather.models import City, WeatherData
from weather.providers.openweather_geocoding import GeocodedCity


@pytest.mark.django_db
def test_expanded_city_seed_is_idempotent_and_preserves_existing_rows():
    bogota = City.objects.get(country_code="CO", normalized_name="bogota")
    original_id = bogota.id
    observation = WeatherData.objects.create(
        city=bogota,
        temperature_c=18,
        humidity_percent=60,
        wind_speed_mps=2,
        timestamp="2026-01-01T00:00:00Z",
        provider="demo",
        provider_observation_id="seed-preservation-test",
    )
    migration = import_module("weather.migrations.0003_expand_demo_city_catalog")
    migration.seed_cities(apps, None)
    migration.seed_cities(apps, None)
    assert City.objects.filter(provider="demo").count() == 12
    bogota.refresh_from_db()
    assert bogota.id == original_id
    assert WeatherData.objects.filter(pk=observation.pk).exists()


@pytest.mark.django_db
def test_demo_catalog_search_never_calls_geocoder(db, monkeypatch):
    geocoder_class = Mock(side_effect=AssertionError("external geocoder must not run"))
    monkeypatch.setattr("weather.city_discovery.OpenWeatherGeocoder", geocoder_class)
    with override_settings(WEATHER_PROVIDER="demo", OPENWEATHER_API_KEY="test"):
        query, candidates, status = CityDiscoveryService().search("cucuta", "CO")
    assert [city.name for city in query] == ["Cúcuta"]
    assert candidates == []
    assert status == "local_only"
    geocoder_class.assert_not_called()


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="openweather", OPENWEATHER_API_KEY="configured")
def test_external_candidate_is_not_persisted_until_explicit_resolution(monkeypatch):
    cache_values = {}
    monkeypatch.setattr("weather.city_discovery.cache.get", lambda key: cache_values.get(key))

    def cache_add(key, value, timeout):
        if key in cache_values:
            return False
        cache_values[key] = value
        return True

    monkeypatch.setattr("weather.city_discovery.cache.add", cache_add)
    monkeypatch.setattr(
        "weather.city_discovery.cache.set",
        lambda key, value, timeout: cache_values.__setitem__(key, value),
    )
    geocoder = Mock()
    geocoder.search.return_value = [
        GeocodedCity("Berlin", "DE", Decimal("52.520000"), Decimal("13.405000"), "")
    ]
    before = City.objects.count()
    service = CityDiscoveryService(geocoder)
    query, candidates, status = service.search("Berlin")
    assert list(query) == []
    assert status == "external"
    assert len(candidates) == 1
    assert City.objects.count() == before

    city, created = service.resolve(candidates[0]["candidate_token"])
    same_city, created_again = service.resolve(candidates[0]["candidate_token"])
    assert created is True
    assert created_again is False
    assert city.id == same_city.id
    assert City.objects.count() == before + 1


@pytest.mark.django_db
def test_ambiguous_external_results_are_returned_as_distinct_candidates(monkeypatch):
    values = {}
    monkeypatch.setattr("weather.city_discovery.cache.get", lambda key: values.get(key))
    monkeypatch.setattr(
        "weather.city_discovery.cache.add",
        lambda key, value, timeout: values.setdefault(key, value) == value,
    )
    monkeypatch.setattr(
        "weather.city_discovery.cache.set",
        lambda key, value, timeout: values.__setitem__(key, value),
    )
    geocoder = Mock()
    geocoder.search.return_value = [
        GeocodedCity("London", "GB", Decimal("51.507400"), Decimal("-0.127800"), "England"),
        GeocodedCity("London", "US", Decimal("37.129900"), Decimal("-84.083300"), "Kentucky"),
    ]
    with override_settings(WEATHER_PROVIDER="openweather", OPENWEATHER_API_KEY="configured"):
        _, candidates, _ = CityDiscoveryService(geocoder).search("London")
    assert [(item["name"], item["country_code"]) for item in candidates] == [("London", "US")]


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="openweather", OPENWEATHER_API_KEY="configured")
def test_city_search_api_persists_only_explicitly_selected_candidate(monkeypatch):
    from weather.throttling import ResilientScopedRateThrottle

    monkeypatch.setattr(ResilientScopedRateThrottle, "allow_request", lambda *args: True)
    fake = Mock()
    fake.search.return_value = [
        GeocodedCity("Verificationville", "ZZ", Decimal("10.123456"), Decimal("20.654321"), "")
    ]
    monkeypatch.setattr(
        "weather.city_discovery.OpenWeatherGeocoder",
        lambda api_key, request_budget=None: fake,
    )
    key = CityDiscoveryService._cache_key("verificationville", "")
    cache.delete(key)
    cache.delete(f"{key}:inflight")

    client = APIClient()
    before = City.objects.count()
    search = client.get("/api/v1/cities/", {"search": "Verificationville"})
    assert search.status_code == 200, search.data
    assert search.data["geocoding_status"] == "external"
    candidate = search.data["candidates"][0]
    assert City.objects.count() == before

    resolved = client.post(
        "/api/v1/cities/resolve/",
        {"candidate_token": candidate["candidate_token"]},
        format="json",
    )
    assert resolved.status_code == 201, resolved.data
    assert resolved.data["city"]["name"] == "Verificationville"
    assert City.objects.count() == before + 1
    assert fake.search.call_count == 1


@pytest.mark.django_db
def test_demo_history_command_is_bounded_and_idempotent(capsys):
    city = City.objects.get(country_code="CO", normalized_name="bogota")
    call_command("generate_demo_history", days=1, interval_minutes=1440, city_id=[str(city.id)])
    first_count = WeatherData.objects.filter(city=city, provider="demo").count()
    assert first_count == 2
    first = WeatherData.objects.filter(city=city, provider="demo").order_by("timestamp").first()
    first_temperature = first.temperature_c
    first.temperature_c = Decimal("20.00")
    first.save(update_fields=["temperature_c"])
    call_command("generate_demo_history", days=1, interval_minutes=1440, city_id=[str(city.id)])
    assert WeatherData.objects.filter(city=city, provider="demo").count() == first_count
    first.refresh_from_db()
    assert first.temperature_c == Decimal("20.00")
    assert first_temperature != first.temperature_c
    assert "Existing rows were preserved" in capsys.readouterr().out


@pytest.mark.django_db
def test_demo_provider_observations_vary_by_city_and_timestamp():
    from datetime import UTC, datetime, timedelta

    from weather.providers.demo import DemoWeatherProvider

    bogota = City.objects.get(country_code="CO", normalized_name="bogota")
    london = City.objects.get(country_code="GB", normalized_name="london")
    provider = DemoWeatherProvider()
    observed_at = datetime(2026, 3, 1, 12, tzinfo=UTC)
    bogota_now = provider.observation_at(bogota, observed_at)
    bogota_later = provider.observation_at(bogota, observed_at + timedelta(hours=6))
    london_now = provider.observation_at(london, observed_at)
    assert bogota_now == provider.observation_at(bogota, observed_at)
    assert bogota_now.provider == bogota_later.provider == london_now.provider == "demo"
    assert bogota_now.provider_observation_id != bogota_later.provider_observation_id
    assert bogota_now.temperature_c != bogota_later.temperature_c
    assert bogota_now.temperature_c != london_now.temperature_c
    for value in (bogota_now, bogota_later, london_now):
        assert -100 <= value.temperature_c <= 70
        assert 0 <= value.humidity_percent <= 100
        assert 0 <= value.wind_speed_mps <= 150
