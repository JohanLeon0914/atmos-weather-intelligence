from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import close_old_connections

from weather.coordination import CoordinationUnavailable
from weather.domain import NormalizedObservation
from weather.exceptions import ProviderError, WeatherAPIError
from weather.models import City, WeatherData
from weather.services import WeatherIngestionService


class FakeCache:
    def __init__(self, value=None, broken=False):
        self.value, self.broken, self.writes = value, broken, []

    def get(self, city_id, provider):
        if self.broken:
            return None
        return self.value

    def set(self, city_id, provider, value):
        if not self.broken:
            self.writes.append((city_id, provider, value))


class FakeProvider:
    name = "demo"

    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result, error, 0

    def fetch_current(self, city):
        self.calls += 1
        if self.error:
            raise ProviderError(self.error)
        return self.result


class FakeCoordinator:
    def __init__(self, handle=None, unavailable=False):
        self.handle = handle
        self.unavailable = unavailable
        self.released = []

    def acquire(self, city_id, provider):
        if self.unavailable:
            raise CoordinationUnavailable
        return self.handle

    def release(self, handle):
        self.released.append(handle)
        return True


@pytest.fixture
def demo_city(db):
    return City.objects.create(
        name="Medellin",
        country_code="CO",
        latitude="6.244203",
        longitude="-75.581212",
        provider="demo",
        provider_city_id="demo-medellin",
    )


def normalized(timestamp=None):
    return NormalizedObservation(
        Decimal("22.10"),
        65,
        Decimal("1.20"),
        timestamp or datetime.now(UTC).replace(microsecond=0),
        "demo",
        "demo-observation",
    )


@pytest.mark.django_db
def test_city_canonical_uniqueness_and_validation(demo_city):
    with pytest.raises(ValidationError):
        City.objects.create(
            name="Other", country_code="CO", latitude="6.244203", longitude="-75.581212"
        )
    invalid = City(name="X", country_code="COL", latitude=0, longitude=0)
    with pytest.raises(ValidationError):
        invalid.save()


@pytest.mark.django_db
def test_ingestion_persists_and_reuses_observation(demo_city):
    provider, cache = FakeProvider(normalized()), FakeCache()
    service = WeatherIngestionService(provider=provider, weather_cache=cache)
    first = service.get_current(demo_city, force_refresh=True)
    second = service.get_current(demo_city, force_refresh=True)
    assert first.created is True and second.created is False
    assert WeatherData.objects.count() == 1
    assert len(cache.writes) == 2


@pytest.mark.django_db
def test_cache_hit_avoids_provider(demo_city):
    item = WeatherData.objects.create(
        city=demo_city,
        temperature_c=20,
        humidity_percent=50,
        wind_speed_mps=2,
        timestamp=datetime.now(UTC),
        provider="demo",
    )
    provider = FakeProvider(normalized())
    result = WeatherIngestionService(
        provider=provider, weather_cache=FakeCache({"schema_version": 1, "observation_id": item.id})
    ).get_current(demo_city)
    assert result.source == "cache"
    assert provider.calls == 0


@pytest.mark.django_db
def test_cache_entry_from_another_provider_is_never_returned(demo_city):
    synthetic = WeatherData.objects.create(
        city=demo_city,
        temperature_c=20,
        humidity_percent=50,
        wind_speed_mps=2,
        timestamp=datetime.now(UTC),
        provider="demo",
    )
    real = NormalizedObservation(
        Decimal("17.00"),
        70,
        Decimal("3.00"),
        datetime.now(UTC).replace(microsecond=0),
        "openweather",
        "provider-isolation-reading",
    )
    provider = FakeProvider(real)
    provider.name = "openweather"
    result = WeatherIngestionService(
        provider=provider,
        weather_cache=FakeCache({"schema_version": 1, "observation_id": synthetic.id}),
    ).get_current(demo_city)
    assert result.observation.provider == "openweather"
    assert result.observation.pk != synthetic.pk
    assert result.created is True
    assert provider.calls == 1


@pytest.mark.django_db
def test_provider_failure_uses_database_fallback(demo_city):
    item = WeatherData.objects.create(
        city=demo_city,
        temperature_c=20,
        humidity_percent=50,
        wind_speed_mps=2,
        timestamp=datetime.now(UTC) - timedelta(hours=1),
        provider="demo",
    )
    result = WeatherIngestionService(
        provider=FakeProvider(error="provider_timeout"), weather_cache=FakeCache()
    ).get_current(demo_city, force_refresh=True)
    assert result.observation == item
    assert result.source == "database_fallback"
    assert result.freshness()["is_stale"] is True
    assert result.fallback_reason == "provider_timeout"


@pytest.mark.django_db
def test_provider_failure_without_data_is_controlled(demo_city):
    service = WeatherIngestionService(
        provider=FakeProvider(error="provider_timeout"), weather_cache=FakeCache()
    )
    with pytest.raises(WeatherAPIError) as error:
        service.get_current(demo_city, force_refresh=True)
    assert error.value.code == "weather_data_unavailable"


@pytest.mark.django_db
def test_redis_failure_preserves_ingestion(demo_city):
    result = WeatherIngestionService(
        provider=FakeProvider(normalized()), weather_cache=FakeCache(broken=True)
    ).get_current(demo_city)
    assert result.created is True
    assert WeatherData.objects.count() == 1


@pytest.mark.django_db
def test_invalid_future_observation_is_not_persisted(demo_city):
    future = normalized(datetime.now(UTC) + timedelta(hours=1))
    service = WeatherIngestionService(provider=FakeProvider(future), weather_cache=FakeCache())
    with pytest.raises(WeatherAPIError):
        service.get_current(demo_city)
    assert not WeatherData.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_concurrent_ingestion_cannot_create_duplicates(demo_city):
    value = normalized()

    def ingest():
        close_old_connections()
        city = City.objects.get(pk=demo_city.pk)
        result = WeatherIngestionService(
            provider=FakeProvider(value), weather_cache=FakeCache()
        ).get_current(city, force_refresh=True)
        close_old_connections()
        return result.created

    with ThreadPoolExecutor(max_workers=2) as executor:
        created = list(executor.map(lambda _: ingest(), range(2)))
    assert sorted(created) == [False, True]
    assert WeatherData.objects.filter(city=demo_city).count() == 1


@pytest.mark.django_db
def test_real_provider_is_not_called_when_coordination_is_unavailable(demo_city):
    persisted = WeatherData.objects.create(
        city=demo_city,
        temperature_c=20,
        humidity_percent=50,
        wind_speed_mps=2,
        timestamp=datetime.now(UTC) - timedelta(hours=1),
        provider="openweather",
    )
    provider = FakeProvider(normalized())
    provider.name = "openweather"
    result = WeatherIngestionService(
        provider=provider,
        weather_cache=FakeCache(),
        coordinator=FakeCoordinator(unavailable=True),
    ).get_current(demo_city, force_refresh=True)
    assert result.observation == persisted
    assert result.fallback_reason == "refresh_coordination_unavailable"
    assert provider.calls == 0


@pytest.mark.django_db
def test_openweather_minimum_refresh_interval_uses_ingestion_time(demo_city):
    item = WeatherData.objects.create(
        city=demo_city,
        temperature_c=20,
        humidity_percent=50,
        wind_speed_mps=2,
        timestamp=datetime.now(UTC) - timedelta(minutes=12),
        provider="openweather",
        provider_observation_id="recently-ingested-openweather-reading",
    )
    provider = FakeProvider(error="provider_timeout")
    provider.name = "openweather"
    cache = FakeCache()
    result = WeatherIngestionService(provider=provider, weather_cache=cache).get_current(
        demo_city, force_refresh=True
    )
    assert result.observation == item
    assert result.source == "provider_cooldown"
    assert result.fallback_reason == "minimum_refresh_interval"
    assert result.freshness()["is_stale"] is True
    assert provider.calls == 0
    assert len(cache.writes) == 1


@pytest.mark.django_db
def test_openweather_refreshes_after_minimum_interval_elapsed(demo_city):
    item = WeatherData.objects.create(
        city=demo_city,
        temperature_c=20,
        humidity_percent=50,
        wind_speed_mps=2,
        timestamp=datetime.now(UTC) - timedelta(hours=1),
        provider="openweather",
        provider_observation_id="old-openweather-reading",
    )
    WeatherData.objects.filter(pk=item.pk).update(
        ingested_at=datetime.now(UTC) - timedelta(minutes=11)
    )
    provider = FakeProvider(
        NormalizedObservation(
            Decimal("22.10"),
            65,
            Decimal("1.20"),
            datetime.now(UTC).replace(microsecond=0),
            "openweather",
            "new-openweather-reading",
        )
    )
    provider.name = "openweather"
    result = WeatherIngestionService(
        provider=provider, weather_cache=FakeCache(), coordinator=FakeCoordinator(handle="lock")
    ).get_current(demo_city, force_refresh=True)
    assert result.source == "provider"
    assert result.created is True
    assert provider.calls == 1
    assert WeatherData.objects.filter(city=demo_city, provider="openweather").count() == 2
