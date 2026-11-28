from decimal import Decimal
from unittest.mock import Mock

import httpx
import pytest

from weather.exceptions import ProviderError
from weather.providers.openweather_geocoding import GEOCODING_URL, OpenWeatherGeocoder


def response(status=200, payload=None):
    request = httpx.Request("GET", GEOCODING_URL)
    return httpx.Response(status, json=payload, request=request)


def test_geocoder_uses_fixed_endpoint_and_bounded_candidates():
    client = Mock()
    client.get.return_value = response(
        payload=[
            {"name": "London", "country": "GB", "lat": 51.5074, "lon": -0.1278, "state": "England"},
            {"name": "London", "country": "US", "lat": 37.1299, "lon": -84.0833},
        ]
    )
    results = OpenWeatherGeocoder("secret", client=client).search("London")
    assert len(results) == 2
    assert results[0].latitude == Decimal("51.507400")
    assert results[0].country_code == "GB"
    client.get.assert_called_once_with(
        GEOCODING_URL,
        params={"q": "London", "limit": "5", "appid": "secret"},
        timeout=3.0,
    )


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, "geocoding_authentication_failed"),
        (429, "geocoding_rate_limited"),
        (503, "geocoding_unavailable"),
    ],
)
def test_geocoder_maps_provider_failures_safely(status, code):
    client = Mock()
    client.get.return_value = response(status, payload={"message": "private provider response"})
    with pytest.raises(ProviderError, match=code) as error:
        OpenWeatherGeocoder("secret", client=client).search("Paris")
    assert "private" not in str(error.value)
    assert "secret" not in str(error.value)


def test_geocoder_rejects_malformed_and_out_of_country_results():
    client = Mock()
    client.get.return_value = response(
        payload=[
            {"name": "Paris", "country": "FR", "lat": 48.8566, "lon": 2.3522},
            {"name": "Paris", "country": "US", "lat": 33.6609, "lon": -95.5555},
        ]
    )
    results = OpenWeatherGeocoder("secret", client=client).search("Paris", "FR")
    assert [(item.name, item.country_code) for item in results] == [("Paris", "FR")]

    client.get.return_value = response(payload={"invalid": "shape"})
    with pytest.raises(ProviderError, match="geocoding_invalid_response"):
        OpenWeatherGeocoder("secret", client=client).search("Paris")


def test_geocoder_does_not_log_or_return_timeout_details():
    client = Mock()
    client.get.side_effect = httpx.ReadTimeout("https://host/?appid=secret")
    with pytest.raises(ProviderError, match="geocoding_timeout") as error:
        OpenWeatherGeocoder("secret", client=client).search("Paris")
    assert "secret" not in str(error.value)
    assert "host" not in str(error.value)


def test_geocoder_consumes_shared_budget_before_http_request():
    client, budget = Mock(), Mock()
    client.get.return_value = response(payload=[])
    assert OpenWeatherGeocoder("secret", client=client, request_budget=budget).search("Paris") == []
    budget.consume.assert_called_once_with()
    client.get.assert_called_once()


def test_geocoder_fails_before_http_when_shared_budget_rejects():
    client, budget = Mock(), Mock()
    budget.consume.side_effect = ProviderError("provider_request_budget_exhausted")
    with pytest.raises(ProviderError, match="provider_request_budget_exhausted"):
        OpenWeatherGeocoder("secret", client=client, request_budget=budget).search("Paris")
    client.get.assert_not_called()
