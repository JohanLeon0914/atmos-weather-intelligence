import json
from datetime import UTC, datetime
from unittest.mock import Mock, patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import override_settings

from weather.management.commands.weather_snapshot import canonical, snapshot_rows
from weather.models import City, WeatherData


@override_settings(
    WEATHER_SCHEDULED_REFRESH_ENABLED=True,
    WEATHER_PROVIDER="openweather",
    OPENWEATHER_API_KEY="test",
)
def test_cloud_refresh_reuses_dispatch_selection_and_excludes_overlapping_jobs():
    with (
        patch("weather.management.commands.cloud_refresh.RefreshCoordinator") as coordinator,
        patch("weather.management.commands.cloud_refresh.monitored_city_ids") as cities,
        patch("weather.management.commands.cloud_refresh.refresh_city") as refresh,
    ):
        coordinator.return_value.acquire.return_value = None
        call_command("cloud_refresh")
        cities.assert_not_called()
        refresh.assert_not_called()
        lock = Mock()
        coordinator.return_value.acquire.return_value = lock
        cities.return_value = ["city-id"]
        refresh.return_value = {"status": "created"}
        call_command("cloud_refresh")
        cities.assert_called_once_with("openweather", 8)
        refresh.assert_called_once_with("city-id")
        coordinator.return_value.release.assert_called_once_with(lock)


@pytest.mark.django_db
def test_weather_snapshot_preserves_identity_times_and_provenance(tmp_path):
    city = City.objects.filter(provider_city_id="demo-london-gb").get()
    obs = WeatherData.objects.create(
        city=city,
        provider="openweather",
        provider_observation_id="openweather:test",
        temperature_c="11.00",
        humidity_percent=50,
        wind_speed_mps="2.00",
        timestamp=datetime(2026, 11, 27, 12, 13, 5, 123456, UTC),
    )
    evaluation = WeatherData.objects.create(
        city=city,
        provider="evaluation",
        temperature_c="11.00",
        humidity_percent=50,
        wind_speed_mps="2.00",
        timestamp=obs.timestamp,
    )
    path = tmp_path / "weather.json"
    path.write_bytes(canonical(snapshot_rows()))
    rows = json.loads(path.read_bytes())
    assert not any(item["fields"].get("provider") == "evaluation" for item in rows)
    with pytest.raises(CommandError, match="destination is not an empty"):
        call_command("weather_snapshot", "import", path)
    WeatherData.objects.filter(pk__in=[obs.pk, evaluation.pk]).delete()
    # Exercises import into a database that already has the standard migration seeds.
    call_command("weather_snapshot", "import", path)
    restored = WeatherData.objects.get(pk=obs.pk)
    assert restored.city_id == obs.city_id
    assert restored.timestamp == obs.timestamp
    assert restored.ingested_at == obs.ingested_at
    assert restored.provider_observation_id == obs.provider_observation_id
    assert canonical(snapshot_rows()) == path.read_bytes()
    with connection.cursor() as cursor:
        cursor.execute("SELECT nextval(pg_get_serial_sequence('weather_weatherdata','id'))")
        assert cursor.fetchone()[0] > obs.id
