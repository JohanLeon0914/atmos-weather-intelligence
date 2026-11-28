import logging
import time
from collections import Counter

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from weather.coordination import CoordinationUnavailable, RefreshCoordinator
from weather.tasks import monitored_city_ids, refresh_city

logger = logging.getLogger(__name__)
JOB_LOCK_SECONDS = 240
WORK_WINDOW_SECONDS = 100
MAX_CITIES = 8


class Command(BaseCommand):
    help = "Run one bounded cloud weather collection batch without a Celery worker."

    def handle(self, *args, **options):
        if not settings.WEATHER_SCHEDULED_REFRESH_ENABLED:
            self.stdout.write("Weather collection is disabled.")
            return
        if settings.WEATHER_PROVIDER != "openweather" or not settings.OPENWEATHER_API_KEY:
            raise CommandError("Cloud refresh requires OpenWeather configuration.")
        coordinator = RefreshCoordinator()
        try:
            lock = coordinator.acquire("cloud-job", "openweather", ttl=JOB_LOCK_SECONDS)
        except CoordinationUnavailable:
            raise CommandError("Redis coordination is unavailable.") from None
        if lock is None:
            self.stdout.write("Another refresh job owns the batch lock.")
            return
        counts = Counter()
        try:
            deadline = time.monotonic() + WORK_WINDOW_SECONDS
            city_ids = monitored_city_ids("openweather", MAX_CITIES)
            for city_id in city_ids:
                if time.monotonic() >= deadline:
                    break
                result = refresh_city(city_id)
                counts[result["status"]] += 1
        except CoordinationUnavailable:
            raise CommandError("Redis coordination is unavailable.") from None
        finally:
            coordinator.release(lock)
            logger.info("cloud_weather_batch_finished counts=%s", dict(counts))
