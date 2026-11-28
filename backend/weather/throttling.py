import logging

from rest_framework.throttling import ScopedRateThrottle

logger = logging.getLogger(__name__)


class ResilientScopedRateThrottle(ScopedRateThrottle):
    """Preserve database reads when the Redis-backed throttle cache is unavailable."""

    def allow_request(self, request, view):
        try:
            return super().allow_request(request, view)
        except Exception:
            logger.warning(
                "weather_throttle_degraded",
                extra={"throttle_scope": getattr(self, "scope", "unknown")},
            )
            return True
