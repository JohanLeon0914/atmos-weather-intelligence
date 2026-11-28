from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

import httpx

from weather.exceptions import ProviderError

GEOCODING_URL = "https://api.openweathermap.org/geo/1.0/direct"


@dataclass(frozen=True)
class GeocodedCity:
    name: str
    country_code: str
    latitude: Decimal
    longitude: Decimal
    state: str


class OpenWeatherGeocoder:
    """Fixed-endpoint adapter for bounded OpenWeather direct geocoding."""

    result_limit = 5
    timeout_seconds = 3.0

    def __init__(self, api_key: str, client=None, request_budget=None):
        self.api_key = api_key
        self.client = client
        self.request_budget = request_budget

    def search(self, search: str, country_code: str = "") -> list[GeocodedCity]:
        if not self.api_key:
            raise ProviderError("geocoding_not_configured")
        params = {"q": search, "limit": str(self.result_limit), "appid": self.api_key}
        if self.request_budget is not None:
            self.request_budget.consume()
        if country_code:
            params["q"] = f"{search},{country_code}"
        try:
            if self.client is not None:
                response = self.client.get(
                    GEOCODING_URL, params=params, timeout=self.timeout_seconds
                )
            else:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    response = client.get(GEOCODING_URL, params=params)
            if response.status_code == 429:
                raise ProviderError("geocoding_rate_limited")
            if response.status_code in {401, 403}:
                raise ProviderError("geocoding_authentication_failed")
            if response.status_code >= 500:
                raise ProviderError("geocoding_unavailable")
            if response.status_code >= 400:
                raise ProviderError("geocoding_request_rejected")
            payload = response.json()
        except httpx.TimeoutException as exc:
            raise ProviderError("geocoding_timeout") from exc
        except httpx.HTTPError as exc:
            raise ProviderError("geocoding_network_error") from exc
        except ValueError as exc:
            raise ProviderError("geocoding_invalid_response") from exc
        if not isinstance(payload, list) or len(payload) > self.result_limit:
            raise ProviderError("geocoding_invalid_response")

        results = []
        try:
            for item in payload:
                if not isinstance(item, dict):
                    raise ValueError
                name = item["name"].strip()
                country = item["country"].strip().upper()
                latitude = Decimal(str(item["lat"])).quantize(Decimal("0.000001"))
                longitude = Decimal(str(item["lon"])).quantize(Decimal("0.000001"))
                state = str(item.get("state", "")).strip()[:80]
                if (
                    not 1 <= len(name) <= 120
                    or len(country) != 2
                    or not country.isascii()
                    or not country.isalpha()
                    or not Decimal("-90") <= latitude <= Decimal("90")
                    or not Decimal("-180") <= longitude <= Decimal("180")
                    or (country_code and country != country_code)
                ):
                    continue
                results.append(GeocodedCity(name, country, latitude, longitude, state))
        except (KeyError, AttributeError, TypeError, InvalidOperation, ValueError) as exc:
            raise ProviderError("geocoding_invalid_response") from exc
        return results[: self.result_limit]
