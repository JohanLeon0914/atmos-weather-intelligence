"""Atomic, shared OpenWeather request accounting backed by Redis."""

import logging
from datetime import UTC, datetime

import redis
from django.conf import settings

from weather.exceptions import ProviderError

logger = logging.getLogger(__name__)

_CONSUME_SCRIPT = """
local minute_count = tonumber(redis.call('GET', KEYS[1]) or '0')
local month_count = tonumber(redis.call('GET', KEYS[2]) or '0')
if minute_count >= tonumber(ARGV[1]) or month_count >= tonumber(ARGV[2]) then
  return 0
end
minute_count = redis.call('INCR', KEYS[1])
if minute_count == 1 then redis.call('EXPIRE', KEYS[1], tonumber(ARGV[3])) end
month_count = redis.call('INCR', KEYS[2])
if month_count == 1 then redis.call('EXPIRE', KEYS[2], tonumber(ARGV[4])) end
return 1
"""


class OpenWeatherRequestBudget:
    """Counts every outbound HTTP attempt, including retries and geocoding."""

    def __init__(self, client=None, clock=None):
        self.client = client or redis.Redis.from_url(
            settings.REDIS_URL,
            socket_timeout=1,
            socket_connect_timeout=1,
        )
        self.clock = clock or (lambda: datetime.now(UTC))

    def consume(self) -> None:
        now = self.clock().astimezone(UTC)
        minute_bucket = int(now.timestamp()) // 60
        next_minute = (minute_bucket + 1) * 60
        month_key = now.strftime("%Y%m")
        month_expiry = 32 * 24 * 60 * 60
        try:
            allowed = self.client.eval(
                _CONSUME_SCRIPT,
                2,
                f"weather:provider-budget:v1:openweather:minute:{minute_bucket}",
                f"weather:provider-budget:v1:openweather:month:{month_key}",
                settings.OPENWEATHER_REQUEST_BUDGET_PER_MINUTE,
                settings.OPENWEATHER_REQUEST_BUDGET_PER_MONTH,
                max(1, next_minute - int(now.timestamp()) + 5),
                month_expiry,
            )
        except redis.RedisError as exc:
            logger.warning("openweather_request_budget_unavailable")
            raise ProviderError("provider_budget_unavailable") from exc
        if not allowed:
            logger.warning("openweather_request_budget_exhausted")
            raise ProviderError("provider_request_budget_exhausted")
