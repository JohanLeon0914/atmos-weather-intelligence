from unittest.mock import patch

from rest_framework.test import APIRequestFactory

from weather.throttling import ResilientScopedRateThrottle


def test_throttle_fails_open_when_cache_is_unavailable():
    throttle = ResilientScopedRateThrottle()
    request = APIRequestFactory().get("/api/v1/weather/")
    view = type("View", (), {"throttle_scope": "weather_read"})()
    with patch(
        "rest_framework.throttling.ScopedRateThrottle.allow_request",
        side_effect=ConnectionError,
    ):
        assert throttle.allow_request(request, view) is True
