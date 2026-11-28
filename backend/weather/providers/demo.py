import hashlib
import math
from datetime import UTC, datetime
from decimal import Decimal

from weather.domain import NormalizedObservation
from weather.exceptions import ProviderError
from weather.models import City


class DemoWeatherProvider:
    name = "demo"

    def fetch_current(self, city: City) -> NormalizedObservation:
        if city.provider != "demo":
            raise ProviderError("demo_city_unsupported")
        now = datetime.now(UTC).replace(second=0, microsecond=0)
        bucket = now.replace(minute=(now.minute // 5) * 5)
        return self.observation_at(city, bucket)

    def observation_at(self, city: City, timestamp: datetime) -> NormalizedObservation:
        if city.provider != "demo":
            raise ProviderError("demo_city_unsupported")
        if timestamp.tzinfo is None:
            raise ProviderError("provider_invalid_response")
        timestamp = timestamp.astimezone(UTC).replace(second=0, microsecond=0)
        identity = f"{city.country_code}:{city.normalized_name}".encode()
        seed = int.from_bytes(hashlib.sha256(identity).digest()[:4], "big")
        city_phase = (seed % 10_000) / 10_000 * math.tau
        local_solar_hour = (
            timestamp.hour + timestamp.minute / 60 + float(city.longitude) / 15
        ) % 24
        day_cycle = math.sin(math.tau * (local_solar_hour - 9) / 24)
        seasonal_cycle = math.sin(math.tau * (timestamp.timetuple().tm_yday + seed % 365) / 365)
        climate_baselines = {
            "bogota": 14.0,
            "cucuta": 27.0,
            "medellin": 22.0,
            "cali": 25.0,
            "bucaramanga": 23.0,
            "new york": 13.0,
            "miami": 27.0,
            "london": 12.0,
            "madrid": 18.0,
            "paris": 14.0,
            "tokyo": 16.0,
            "buenos aires": 18.0,
        }
        baseline = climate_baselines.get(
            city.normalized_name,
            max(-5.0, 27.0 - abs(float(city.latitude)) * 0.35),
        )
        temperature = baseline + 4.5 * day_cycle + 1.5 * seasonal_cycle
        humidity = int(
            max(
                25,
                min(
                    95,
                    61
                    + 17 * math.sin(math.tau * local_solar_hour / 24 + city_phase)
                    - 5 * seasonal_cycle,
                ),
            )
        )
        wind = max(
            0.2,
            2.6 + 1.7 * math.sin(math.tau * (timestamp.timestamp() / 25_200) + city_phase),
        )
        return NormalizedObservation(
            temperature_c=Decimal(str(round(temperature, 2))),
            humidity_percent=humidity,
            wind_speed_mps=Decimal(str(round(wind, 2))),
            timestamp=timestamp,
            provider="demo",
            provider_observation_id=f"demo:{city.id}:{timestamp.isoformat()}",
        )
