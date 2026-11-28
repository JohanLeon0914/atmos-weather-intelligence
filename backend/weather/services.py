import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from django.conf import settings

from weather.cache import WeatherCache
from weather.coordination import CoordinationUnavailable, RefreshCoordinator
from weather.exceptions import ProviderError, WeatherAPIError
from weather.models import City, WeatherData
from weather.providers.factory import build_weather_provider
from weather.repositories import WeatherRepository

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WeatherResult:
    observation: WeatherData
    source: str
    created: bool
    fallback_reason: str | None = None

    def freshness(self) -> dict:
        age = max(0, int((datetime.now(UTC) - self.observation.timestamp).total_seconds()))
        return {
            "source": self.source,
            "observation_timestamp": self.observation.timestamp,
            "ingested_at": self.observation.ingested_at,
            "age_seconds": age,
            "freshness_ttl_seconds": settings.WEATHER_CACHE_TTL_SECONDS,
            "is_stale": self.source == "database_fallback"
            or age > settings.WEATHER_CACHE_TTL_SECONDS,
            "fallback_reason": self.fallback_reason,
        }


class WeatherIngestionService:
    def __init__(self, provider=None, repository=None, weather_cache=None, coordinator=None):
        self.provider = provider or build_weather_provider()
        self.repository = repository or WeatherRepository()
        self.cache = weather_cache or WeatherCache()
        self.coordinator = coordinator or RefreshCoordinator()

    def get_current(self, city: City, *, force_refresh: bool = False) -> WeatherResult:
        initial_latest = self.repository.latest(city, self.provider.name)
        if not force_refresh:
            cached = self.cache.get(city.id, self.provider.name)
            if cached:
                observation = WeatherData.objects.filter(
                    pk=cached.get("observation_id"), city=city, provider=self.provider.name
                ).first()
                if observation:
                    return WeatherResult(observation, "cache", False)
            latest = initial_latest
            if latest and datetime.now(UTC) - latest.timestamp <= timedelta(
                seconds=settings.WEATHER_CACHE_TTL_SECONDS
            ):
                self._cache(latest)
                return WeatherResult(
                    latest, "demo" if latest.provider == "demo" else "provider", False
                )
        try:
            lock = self.coordinator.acquire(city.id, self.provider.name)
        except CoordinationUnavailable:
            if self.provider.name != "demo":
                return self._fallback_or_error(city, "refresh_coordination_unavailable")
            lock = None
            coordination_unavailable = True
        else:
            coordination_unavailable = False
        if lock is None and not coordination_unavailable:
            completed = self._wait_for_competing_refresh(city)
            if completed:
                self._cache(completed)
                return WeatherResult(
                    completed,
                    "demo" if completed.provider == "demo" else "provider",
                    False,
                )
            return self._fallback_or_error(city, "refresh_in_progress")
        try:
            latest_after_lock = self.repository.latest(city, self.provider.name)
            if (
                lock is not None
                and latest_after_lock
                and initial_latest
                and latest_after_lock.id != initial_latest.id
                and self._is_fresh(latest_after_lock)
            ):
                logger.info("weather_refresh_skipped_fresh_after_lock")
                self._cache(latest_after_lock)
                return WeatherResult(
                    latest_after_lock,
                    "demo" if latest_after_lock.provider == "demo" else "provider",
                    False,
                )
            if (
                self.provider.name == "openweather"
                and latest_after_lock
                and datetime.now(UTC) - latest_after_lock.ingested_at
                < timedelta(seconds=settings.OPENWEATHER_MIN_REFRESH_INTERVAL_SECONDS)
            ):
                logger.info(
                    "weather_refresh_skipped_provider_interval",
                    extra={"provider": self.provider.name},
                )
                self._cache(latest_after_lock)
                return WeatherResult(
                    latest_after_lock, "provider_cooldown", False, "minimum_refresh_interval"
                )
            normalized = self.provider.fetch_current(city)
            self._validate(normalized)
            observation, created = self.repository.persist(city, normalized)
            self._cache(observation)
            logger.info(
                "weather_observation_persisted",
                extra={"weather_provider": normalized.provider, "observation_created": created},
            )
            return WeatherResult(
                observation, "demo" if normalized.provider == "demo" else "provider", created
            )
        except ProviderError as exc:
            return self._fallback_or_error(city, exc.code, cause=exc)
        finally:
            if lock is not None:
                self.coordinator.release(lock)

    @staticmethod
    def _is_fresh(observation) -> bool:
        return datetime.now(UTC) - observation.timestamp <= timedelta(
            seconds=settings.WEATHER_CACHE_TTL_SECONDS
        )

    def _fallback_or_error(self, city, reason: str, cause=None):
        # A real-provider failure must never relabel a persisted demo reading as real.
        fallback = self.repository.latest(city, self.provider.name)
        if fallback:
            logger.warning("weather_provider_fallback", extra={"fallback_reason": reason})
            return WeatherResult(fallback, "database_fallback", False, reason)
        error = WeatherAPIError(
            "weather_data_unavailable",
            "Weather data is temporarily unavailable.",
            status_code=503,
            details=[{"reason": reason}],
        )
        if cause:
            raise error from cause
        raise error

    def _wait_for_competing_refresh(self, city):
        deadline = time.monotonic() + settings.WEATHER_REFRESH_LOCK_WAIT_MILLISECONDS / 1000
        while time.monotonic() < deadline:
            observation = self.repository.latest(city, self.provider.name)
            if observation:
                return observation
            time.sleep(0.05)
        return None

    @staticmethod
    def _validate(value):
        now = datetime.now(UTC)
        if value.timestamp.tzinfo is None or value.timestamp > now + timedelta(minutes=5):
            raise ProviderError("provider_invalid_response")
        if not (
            -100 <= value.temperature_c <= 70
            and 0 <= value.humidity_percent <= 100
            and 0 <= value.wind_speed_mps <= 150
        ):
            raise ProviderError("provider_invalid_response")

    def _cache(self, observation):
        self.cache.set(
            observation.city_id,
            observation.provider,
            {"schema_version": 1, "observation_id": observation.id},
        )


def observation_dict(observation: WeatherData) -> dict:
    return {
        "id": observation.id,
        "city": city_dict(observation.city),
        "temperature_c": str(observation.temperature_c),
        "humidity_percent": observation.humidity_percent,
        "wind_speed_mps": str(observation.wind_speed_mps),
        "observation_timestamp": observation.timestamp,
        "ingested_at": observation.ingested_at,
        "provider": observation.provider,
    }


def city_dict(city: City) -> dict:
    return {
        "id": city.id,
        "name": city.name,
        "country_code": city.country_code,
        "latitude": str(city.latitude),
        "longitude": str(city.longitude),
    }


def result_dict(result: WeatherResult) -> dict:
    return {
        "observation": observation_dict(result.observation),
        "freshness": result.freshness(),
        "created": result.created,
    }
