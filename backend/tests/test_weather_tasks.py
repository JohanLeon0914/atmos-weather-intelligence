from unittest.mock import Mock, patch

import pytest
from django.test import override_settings

from weather.coordination import CoordinationUnavailable
from weather.models import City
from weather.tasks import dispatch_monitored_refreshes, refresh_monitored_city


@pytest.mark.django_db
@override_settings(WEATHER_SCHEDULED_REFRESH_ENABLED=True)
def test_dispatch_only_active_existing_cities():
    city = City.objects.filter(provider="demo").first()
    with (
        patch(
            "weather.tasks.MonitoringLeaseStore.active_city_ids",
            return_value=[str(city.id), "00000000-0000-0000-0000-000000000000"],
        ),
        patch("weather.tasks.refresh_monitored_city.delay") as delay,
    ):
        result = dispatch_monitored_refreshes.run()
    assert result == {"status": "ok", "dispatched": 1}
    delay.assert_called_once_with(str(city.id))


@pytest.mark.django_db
@override_settings(WEATHER_SCHEDULED_REFRESH_ENABLED=True, WEATHER_PROVIDER="openweather")
def test_permanent_catalog_cities_dispatch_without_leases_and_are_deduplicated(settings):
    first, second = list(City.objects.filter(provider="demo")[:2])
    settings.OPENWEATHER_PERMANENT_CITY_IDS = [str(first.id), str(second.id), "invalid"]
    with (
        patch("weather.tasks.MonitoringLeaseStore.active_city_ids", return_value=[str(first.id)]),
        patch("weather.tasks.refresh_monitored_city.delay") as delay,
    ):
        assert dispatch_monitored_refreshes.run() == {"status": "ok", "dispatched": 2}
    assert {item.args[0] for item in delay.call_args_list} == {str(first.id), str(second.id)}


@override_settings(WEATHER_SCHEDULED_REFRESH_ENABLED=True)
def test_dispatch_degrades_when_leases_unavailable():
    with patch(
        "weather.tasks.MonitoringLeaseStore.active_city_ids",
        side_effect=CoordinationUnavailable,
    ):
        assert dispatch_monitored_refreshes.run() == {"status": "degraded", "dispatched": 0}


@override_settings(WEATHER_SCHEDULED_REFRESH_ENABLED=False)
def test_dispatch_can_be_paused_without_enqueuing_provider_work():
    with (
        patch("weather.tasks.MonitoringLeaseStore.active_city_ids") as active,
        patch("weather.tasks.refresh_monitored_city.delay") as delay,
    ):
        assert dispatch_monitored_refreshes.run() == {"status": "disabled", "dispatched": 0}
    active.assert_not_called()
    delay.assert_not_called()


@pytest.mark.django_db
def test_refresh_task_reuses_application_service():
    city = City.objects.filter(provider="demo").first()
    result = Mock(created=False, observation=Mock(id=123))
    with patch("weather.tasks.WeatherIngestionService.get_current", return_value=result) as service:
        assert refresh_monitored_city.run(str(city.id)) == {
            "status": "reused",
            "observation_id": 123,
        }
    service.assert_called_once()
