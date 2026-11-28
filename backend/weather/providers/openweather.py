import email.utils
import random
import time
from contextlib import suppress
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import httpx

from weather.domain import NormalizedObservation
from weather.exceptions import ProviderError
from weather.models import City


class OpenWeatherProvider:
    name = "openweather"

    def __init__(
        self,
        api_key: str,
        base_url: str,
        timeout: float,
        max_retries: int,
        client=None,
        sleeper=time.sleep,
        request_budget=None,
    ):
        self.api_key, self.base_url, self.timeout, self.max_retries = (
            api_key,
            base_url,
            timeout,
            max_retries,
        )
        self.client = client or httpx.Client(timeout=timeout)
        self.sleeper = sleeper
        self.request_budget = request_budget

    def fetch_current(self, city: City) -> NormalizedObservation:
        if not self.api_key:
            raise ProviderError("provider_not_configured")
        for attempt in range(self.max_retries + 1):
            if self.request_budget is not None:
                self.request_budget.consume()
            try:
                response = self.client.get(
                    self.base_url,
                    params={
                        "lat": str(city.latitude),
                        "lon": str(city.longitude),
                        "appid": self.api_key,
                        "units": "metric",
                    },
                    timeout=self.timeout,
                )
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                if attempt >= self.max_retries:
                    raise ProviderError(
                        "provider_timeout"
                        if isinstance(exc, httpx.TimeoutException)
                        else "provider_network_error"
                    ) from exc
                self._wait(attempt, None)
                continue
            if response.status_code == 429 or response.status_code >= 500:
                if attempt < self.max_retries:
                    self._wait(attempt, response.headers.get("Retry-After"))
                    continue
                raise ProviderError(
                    "provider_rate_limited"
                    if response.status_code == 429
                    else "provider_unavailable"
                )
            if response.status_code in {401, 403}:
                raise ProviderError("provider_authentication_failed")
            if response.status_code == 404:
                raise ProviderError("city_not_found")
            if response.status_code >= 400:
                raise ProviderError("provider_request_rejected")
            try:
                data = response.json()
                observed = datetime.fromtimestamp(int(data["dt"]), UTC)
                temperature = Decimal(str(data["main"]["temp"])).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                humidity = int(data["main"]["humidity"])
                wind = Decimal(str(data["wind"]["speed"])).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
            except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
                raise ProviderError("provider_invalid_response") from exc
            return NormalizedObservation(
                temperature,
                humidity,
                wind,
                observed,
                self.name,
                f"openweather:{data.get('id', city.id)}:{int(data['dt'])}",
            )
        raise ProviderError("provider_unavailable")

    def _wait(self, attempt: int, retry_after: str | None):
        delay = None
        if retry_after:
            try:
                delay = min(float(retry_after), 30.0)
            except ValueError:
                with suppress(TypeError, ValueError):
                    delay = max(
                        0.0,
                        min(
                            (
                                email.utils.parsedate_to_datetime(retry_after) - datetime.now(UTC)
                            ).total_seconds(),
                            30.0,
                        ),
                    )
        self.sleeper(
            delay if delay is not None else min(0.25 * 2**attempt + random.uniform(0, 0.1), 2.0)
        )
