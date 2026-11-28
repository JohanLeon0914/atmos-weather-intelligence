from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from weather.models import City, WeatherData


@pytest.fixture(autouse=True)
def use_demo_provider_by_default(settings):
    # Tests never inherit a developer's real provider key or make live HTTP calls.
    settings.WEATHER_PROVIDER = "demo"


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def cities(db):
    return list(City.objects.filter(provider="demo").order_by("name"))


def add_observation(city, *, hours=0, name=None, provider="demo"):
    if name is not None:
        city.name = name
        city.save()
    return WeatherData.objects.create(
        city=city,
        temperature_c="18.50",
        humidity_percent=60,
        wind_speed_mps="2.20",
        timestamp=datetime.now(UTC) - timedelta(hours=hours),
        provider=provider,
        provider_observation_id=f"test-{provider}-{city.id}-{hours}",
    )


@pytest.mark.django_db
def test_city_search_is_paginated(api_client, cities):
    response = api_client.get("/api/v1/cities/", {"search": "bog", "country_code": "co"})
    assert response.status_code == 200, response.data
    assert response.data["count"] == 1
    assert response.data["results"][0]["name"] == "Bogotá"


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="demo")
def test_history_filters_orders_and_paginates(api_client, cities):
    add_observation(cities[0], hours=2)
    add_observation(cities[0], hours=1)
    response = api_client.get("/api/v1/weather/", {"city_id": cities[0].id, "page_size": 1})
    assert response.status_code == 200
    assert response.data["count"] == 2
    assert len(response.data["results"]) == 1
    assert response.data["next"]


@pytest.mark.django_db
def test_history_rejects_missing_city_and_excessive_range(api_client, cities):
    assert api_client.get("/api/v1/weather/").status_code == 400
    start, end = datetime.now(UTC) - timedelta(days=32), datetime.now(UTC)
    response = api_client.get(
        "/api/v1/weather/",
        {"city_id": cities[0].id, "from": start.isoformat(), "to": end.isoformat()},
    )
    assert response.status_code == 400
    assert response.data["error"]["code"] == "range_limit_exceeded"
    assert response.data["error"]["request_id"] is None


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="demo")
def test_refresh_is_idempotent_and_explicitly_demo(api_client, cities):
    first = api_client.post(
        "/api/v1/weather/refresh/", {"city_ids": [str(cities[0].id)]}, format="json"
    )
    second = api_client.post(
        "/api/v1/weather/refresh/", {"city_ids": [str(cities[0].id)]}, format="json"
    )
    assert first.status_code == second.status_code == 200
    assert first.data["results"][0]["freshness"]["source"] == "demo"
    assert first.data["results"][0]["created"] is True
    assert second.data["results"][0]["created"] is False
    assert WeatherData.objects.filter(city=cities[0]).count() == 1


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="demo")
def test_dashboard_two_city_response_and_query_bound(
    api_client, cities, django_assert_max_num_queries
):
    add_observation(cities[0])
    add_observation(cities[1])
    with django_assert_max_num_queries(9):
        response = api_client.get(
            "/api/v1/dashboard-data/",
            [("city_id", str(cities[0].id)), ("city_id", str(cities[1].id))],
        )
    assert response.status_code == 200, response.data
    assert len(response.data["cities"]) == 2
    assert response["Cache-Control"] == "private, no-store"


@pytest.mark.django_db
def test_dashboard_rejects_duplicate_city(api_client, cities):
    response = api_client.get(
        "/api/v1/dashboard-data/", [("city_id", str(cities[0].id)), ("city_id", str(cities[0].id))]
    )
    assert response.status_code == 400


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="demo")
def test_csv_export_content_filters_and_formula_protection(api_client, cities):
    item = add_observation(cities[0], name="=FORMULA")
    start, end = item.timestamp - timedelta(minutes=1), item.timestamp + timedelta(minutes=1)
    response = api_client.get(
        "/api/v1/weather/export/",
        {"city_id": cities[0].id, "from": start.isoformat(), "to": end.isoformat()},
    )
    body = b"".join(response.streaming_content).decode()
    assert response.status_code == 200
    assert response["Content-Type"] == "text/csv; charset=utf-8"
    assert "'=FORMULA" in body
    assert "observation_id,city_id,city_name" in body


@pytest.mark.django_db
def test_csv_requires_bounded_range(api_client, cities):
    assert api_client.get("/api/v1/weather/export/", {"city_id": cities[0].id}).status_code == 400


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="demo")
@override_settings(MAX_CSV_EXPORT_ROWS=1)
def test_csv_rejects_row_limit_without_truncation(api_client, cities):
    add_observation(cities[0], hours=1)
    add_observation(cities[0], hours=2)
    response = api_client.get(
        "/api/v1/weather/export/",
        {
            "city_id": cities[0].id,
            "from": (datetime.now(UTC) - timedelta(days=1)).isoformat(),
            "to": datetime.now(UTC).isoformat(),
        },
    )
    assert response.status_code == 400
    assert response.data["error"]["code"] == "export_row_limit_exceeded"


@pytest.mark.django_db
def test_safe_not_found_error(api_client):
    response = api_client.get(
        "/api/v1/weather/", {"city_id": "00000000-0000-0000-0000-000000000000"}
    )
    assert response.status_code == 404
    assert "traceback" not in str(response.data).lower()


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="openweather", OPENWEATHER_API_KEY="")
def test_provider_failure_endpoint_uses_persisted_fallback(api_client, cities):
    old_provider_observation = add_observation(cities[0], provider="openweather")
    WeatherData.objects.filter(pk=old_provider_observation.pk).update(
        ingested_at=datetime.now(UTC) - timedelta(hours=1)
    )
    response = api_client.post(
        "/api/v1/weather/refresh/", {"city_ids": [str(cities[0].id)]}, format="json"
    )
    assert response.status_code == 200
    freshness = response.data["results"][0]["freshness"]
    assert freshness["source"] == "database_fallback"
    assert freshness["fallback_reason"] == "provider_not_configured"


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="openweather", OPENWEATHER_API_KEY="")
def test_real_provider_does_not_fall_back_to_synthetic_observations(api_client, cities):
    add_observation(cities[0], provider="demo")
    response = api_client.post(
        "/api/v1/weather/refresh/", {"city_ids": [str(cities[0].id)]}, format="json"
    )
    assert response.status_code == 503
    assert WeatherData.objects.filter(city=cities[0], provider="demo").count() == 1


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="openweather", OPENWEATHER_API_KEY="")
def test_real_provider_history_excludes_synthetic_observations(api_client, cities):
    add_observation(cities[0], provider="demo")
    response = api_client.get("/api/v1/weather/", {"city_id": cities[0].id})
    assert response.status_code == 200
    assert response.data["count"] == 0


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="openweather", OPENWEATHER_API_KEY="")
def test_real_provider_dashboard_and_export_exclude_synthetic_rows(api_client, cities):
    add_observation(cities[0], provider="demo")
    provider_rows = [
        add_observation(cities[0], provider="openweather"),
        add_observation(cities[1], provider="openweather"),
    ]
    dashboard = api_client.get(
        "/api/v1/dashboard-data/",
        [("city_id", str(cities[0].id)), ("city_id", str(cities[1].id))],
    )
    assert dashboard.status_code == 200, dashboard.data
    for city_result in dashboard.data["cities"]:
        assert city_result["latest"]["provider"] == "openweather"
        assert all(
            point.get("observation_id") in {row.id for row in provider_rows}
            for point in city_result["series"]
        )

    start, end = provider_rows[0].timestamp - timedelta(minutes=1), datetime.now(UTC)
    exported = api_client.get(
        "/api/v1/weather/export/",
        {"city_id": cities[0].id, "from": start.isoformat(), "to": end.isoformat()},
    )
    body = b"".join(exported.streaming_content).decode()
    assert exported.status_code == 200
    assert "openweather" in body
    assert "demo" not in body


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="openweather", OPENWEATHER_API_KEY="")
def test_provider_failure_endpoint_without_data_is_503(api_client, cities):
    response = api_client.post(
        "/api/v1/weather/refresh/", {"city_ids": [str(cities[0].id)]}, format="json"
    )
    assert response.status_code == 503
    assert response.data["error"]["code"] == "weather_data_unavailable"


@pytest.mark.django_db
def test_monitoring_lease_activation_does_not_call_provider(api_client, cities):
    with patch("weather.providers.demo.DemoWeatherProvider.fetch_current") as provider:
        response = api_client.post(
            "/api/v1/weather/monitor/",
            {"city_ids": [str(cities[0].id)]},
            format="json",
        )
    assert response.status_code == 200
    assert response.data["leases"][0]["city_id"] == cities[0].id
    provider.assert_not_called()
