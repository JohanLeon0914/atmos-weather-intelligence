import logging

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)


class WeatherCache:
    def __init__(self, backend=cache):
        self.backend = backend

    @staticmethod
    def key(city_id, provider: str) -> str:
        return f"weather:latest:v1:{provider}:{city_id}"

    def get(self, city_id, provider: str):
        try:
            value = self.backend.get(self.key(city_id, provider))
            logger.info("weather_cache_read", extra={"cache_result": "hit" if value else "miss"})
            return value if isinstance(value, dict) and value.get("schema_version") == 1 else None
        except Exception:
            logger.warning("weather_cache_unavailable", extra={"cache_result": "error"})
            return None

    def set(self, city_id, provider: str, value: dict) -> None:
        try:
            self.backend.set(self.key(city_id, provider), value, settings.WEATHER_CACHE_TTL_SECONDS)
        except Exception:
            logger.warning("weather_cache_write_failed")
