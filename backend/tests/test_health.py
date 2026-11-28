from unittest.mock import patch

import pytest
from django.test import Client


@pytest.fixture
def client() -> Client:
    return Client()


def test_liveness_is_independent_of_dependencies(client: Client) -> None:
    response = client.get("/health/live/")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


@patch("health.views.check_redis", return_value=True)
@patch("health.views.check_postgres", return_value=True)
def test_readiness_is_healthy(_postgres, _redis, client: Client) -> None:
    response = client.get("/health/ready/")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"
    assert response.json()["dependencies"] == {
        "postgres": {"status": "healthy"},
        "redis": {"status": "healthy"},
    }


@patch("health.views.check_redis", return_value=False)
@patch("health.views.check_postgres", return_value=True)
def test_readiness_is_degraded_when_redis_is_unavailable(_postgres, _redis, client: Client) -> None:
    response = client.get("/health/ready/")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded"
    assert body["dependencies"]["redis"] == {"status": "unavailable"}
    assert set(body["limitations"]) == {
        "cache",
        "websocket_distribution",
        "refresh_coordination",
        "monitoring_leases",
        "background_jobs",
        "weather_refresh_throttling",
    }
    assert "exception" not in response.content.decode().lower()


@patch("health.views.check_redis", return_value=False)
@patch("health.views.check_postgres", return_value=False)
def test_readiness_is_unavailable_when_postgres_is_unavailable(
    _postgres, _redis, client: Client
) -> None:
    response = client.get("/health/ready/")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "unavailable"
    assert body["dependencies"]["postgres"] == {"status": "unavailable"}
    assert "password" not in response.content.decode().lower()


def test_health_endpoints_reject_unsupported_methods(client: Client) -> None:
    response = client.post("/health/live/")

    assert response.status_code == 405
    assert b"secret" not in response.content.lower()
