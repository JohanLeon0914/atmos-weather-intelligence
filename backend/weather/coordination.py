import logging
import secrets
import time
from dataclasses import dataclass

from django.conf import settings
from django_redis import get_redis_connection

logger = logging.getLogger(__name__)

RELEASE_SCRIPT = """
if redis.call('get', KEYS[1]) == ARGV[1] then
  return redis.call('del', KEYS[1])
end
return 0
"""


@dataclass(frozen=True)
class LockHandle:
    key: str
    token: str


class RefreshCoordinator:
    def __init__(self, redis_client=None):
        self._redis = redis_client

    @property
    def redis(self):
        return self._redis or get_redis_connection("default")

    @staticmethod
    def key(city_id, provider: str) -> str:
        return f"weather:refresh-lock:v1:{provider}:{city_id}"

    def acquire(self, city_id, provider: str, *, ttl: int | None = None) -> LockHandle | None:
        key = self.key(city_id, provider)
        token = secrets.token_urlsafe(24)
        try:
            acquired = self.redis.set(
                key, token, nx=True, ex=ttl or settings.WEATHER_REFRESH_LOCK_SECONDS
            )
        except Exception:
            logger.warning("weather_refresh_lock_unavailable")
            raise CoordinationUnavailable from None
        logger.info(
            "weather_refresh_lock_acquired" if acquired else "weather_refresh_lock_contended",
            extra={"city_id": str(city_id), "weather_provider": provider},
        )
        return LockHandle(key, token) if acquired else None

    def release(self, handle: LockHandle) -> bool:
        try:
            released = bool(self.redis.eval(RELEASE_SCRIPT, 1, handle.key, handle.token))
        except Exception:
            logger.warning("weather_refresh_lock_release_failed")
            return False
        if not released:
            logger.warning("weather_refresh_lock_ownership_lost")
        return released


class CoordinationUnavailable(Exception):
    pass


LEASE_SCRIPT = """
redis.call('zremrangebyscore', KEYS[1], '-inf', ARGV[1])
local exists = redis.call('zscore', KEYS[1], ARGV[2])
local full = redis.call('zcard', KEYS[1]) >= tonumber(ARGV[4])
if not exists and full then
  return 0
end
redis.call('zadd', KEYS[1], ARGV[3], ARGV[2])
return 1
"""


class MonitoringLeaseStore:
    def __init__(self, redis_client=None, clock=time.time):
        self._redis = redis_client
        self.clock = clock

    @property
    def redis(self):
        return self._redis or get_redis_connection("default")

    @staticmethod
    def key(provider: str) -> str:
        return f"weather:monitoring:v1:{provider}"

    def activate(self, city_id, provider: str) -> float:
        now = self.clock()
        expires_at = now + settings.MONITORED_CITY_LEASE_SECONDS
        try:
            accepted = self.redis.eval(
                LEASE_SCRIPT,
                1,
                self.key(provider),
                now,
                str(city_id),
                expires_at,
                settings.MAX_MONITORED_CITIES,
            )
        except Exception:
            logger.warning("weather_monitoring_lease_unavailable")
            raise CoordinationUnavailable from None
        if not accepted:
            raise MonitoringLimitExceeded
        logger.info(
            "weather_monitoring_lease_activated",
            extra={"city_id": str(city_id), "weather_provider": provider},
        )
        return expires_at

    def active_city_ids(self, provider: str, limit: int | None = None) -> list[str]:
        now = self.clock()
        maximum = min(limit or settings.MAX_REFRESH_DISPATCH_BATCH, settings.MAX_MONITORED_CITIES)
        try:
            pipeline = self.redis.pipeline()
            pipeline.zremrangebyscore(self.key(provider), "-inf", now)
            pipeline.zrangebyscore(self.key(provider), now, "+inf", start=0, num=maximum)
            _, values = pipeline.execute()
        except Exception:
            logger.warning("weather_monitoring_enumeration_unavailable")
            raise CoordinationUnavailable from None
        return [value.decode() if isinstance(value, bytes) else str(value) for value in values]


class MonitoringLimitExceeded(Exception):
    pass
