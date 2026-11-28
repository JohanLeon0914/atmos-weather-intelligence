from django.db import IntegrityError, transaction

from weather.events import WeatherEventPublisher
from weather.models import City, WeatherData


class WeatherRepository:
    def __init__(self, event_publisher=None):
        self.event_publisher = event_publisher or WeatherEventPublisher()

    def latest(self, city: City, provider: str | None = None):
        query = WeatherData.objects.filter(city=city)
        if provider:
            query = query.filter(provider=provider)
        return query.order_by("-timestamp", "-id").first()

    def persist(self, city: City, observation):
        lookup = {
            "city": city,
            "provider": observation.provider,
            "timestamp": observation.timestamp,
        }
        defaults = {
            "temperature_c": observation.temperature_c,
            "humidity_percent": observation.humidity_percent,
            "wind_speed_mps": observation.wind_speed_mps,
            "provider_observation_id": observation.provider_observation_id,
        }
        try:
            with transaction.atomic():
                observation, created = WeatherData.objects.get_or_create(
                    **lookup, defaults=defaults
                )
                if created:
                    transaction.on_commit(lambda: self.event_publisher.publish_created(observation))
                return observation, created
        except IntegrityError:
            return WeatherData.objects.get(**lookup), False
