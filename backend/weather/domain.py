from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from weather.models import City


@dataclass(frozen=True)
class NormalizedObservation:
    temperature_c: Decimal
    humidity_percent: int
    wind_speed_mps: Decimal
    timestamp: datetime
    provider: str
    provider_observation_id: str = ""


class WeatherProvider(Protocol):
    name: str

    def fetch_current(self, city: City) -> NormalizedObservation: ...
