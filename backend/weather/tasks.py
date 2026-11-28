import logging
from contextlib import suppress
from uuid import UUID

from celery import shared_task
from django.conf import settings

from weather.coordination import CoordinationUnavailable, MonitoringLeaseStore
from weather.exceptions import WeatherAPIError
from weather.models import City
from weather.providers.factory import build_weather_provider
from weather.services import WeatherIngestionService

logger = logging.getLogger(__name__)


@shared_task(name="weather.refresh_monitored_city", soft_time_limit=60, time_limit=75)
def refresh_monitored_city(city_id: str) -> dict:
    return refresh_city(city_id)


def refresh_city(city_id: str) -> dict:
    city = City.objects.filter(pk=city_id).first()
    if not city:
        return {"status": "skipped", "reason": "city_not_found"}
    try:
        result = WeatherIngestionService().get_current(city, force_refresh=True)
    except WeatherAPIError as exc:
        logger.warning(
            "weather_scheduled_refresh_failed",
            extra={"city_id": city_id, "error_code": exc.code},
        )
        return {"status": "failed", "reason": exc.code}
    return {
        "status": "created" if result.created else "reused",
        "observation_id": result.observation.id,
    }


def monitored_city_ids(provider: str, limit: int) -> list[str]:
    city_ids = MonitoringLeaseStore().active_city_ids(provider, limit)
    permanent_ids = []
    if provider == "openweather":
        for configured_id in settings.OPENWEATHER_PERMANENT_CITY_IDS[:12]:
            with suppress(ValueError):
                permanent_ids.append(UUID(configured_id))
        permanent_ids = [
            str(city_id)
            for city_id in City.objects.filter(pk__in=permanent_ids, provider="demo")
            .order_by("pk")
            .values_list("pk", flat=True)
        ]
    city_ids = list(dict.fromkeys([*permanent_ids, *city_ids]))[:limit]
    existing_ids = set(
        str(value) for value in City.objects.filter(pk__in=city_ids).values_list("id", flat=True)
    )
    return [city_id for city_id in city_ids if city_id in existing_ids]


@shared_task(name="weather.dispatch_monitored_refreshes", soft_time_limit=30, time_limit=45)
def dispatch_monitored_refreshes() -> dict:
    if not settings.WEATHER_SCHEDULED_REFRESH_ENABLED:
        logger.info("weather_scheduled_refresh_dispatch_disabled")
        return {"status": "disabled", "dispatched": 0}
    try:
        city_ids = monitored_city_ids(
            build_weather_provider().name, settings.MAX_REFRESH_DISPATCH_BATCH
        )
    except CoordinationUnavailable:
        return {"status": "degraded", "dispatched": 0}
    dispatched = 0
    for city_id in city_ids:
        try:
            refresh_monitored_city.delay(city_id)
            dispatched += 1
        except Exception:
            logger.warning("weather_refresh_dispatch_failed", extra={"city_id": city_id})
            break
    logger.info("weather_refreshes_dispatched", extra={"dispatch_count": dispatched})
    return {"status": "ok", "dispatched": dispatched}
