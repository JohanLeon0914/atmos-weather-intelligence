import logging
import uuid
from datetime import UTC, datetime

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

logger = logging.getLogger(__name__)


def city_group(city_id) -> str:
    return f"weather.city.{city_id}"


def observation_created_event(observation) -> dict:
    return {
        "type": "weather.observation.created.v1",
        "schema_version": 1,
        "event_id": str(uuid.uuid4()),
        "city_id": str(observation.city_id),
        "observation_id": observation.id,
        "observation_timestamp": observation.timestamp.isoformat().replace("+00:00", "Z"),
        "event_timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "payload": {
            "temperature_c": float(observation.temperature_c),
            "humidity_percent": observation.humidity_percent,
            "wind_speed_mps": float(observation.wind_speed_mps),
            "provider": observation.provider,
            "provenance": "demo" if observation.provider == "demo" else "provider",
        },
    }


class WeatherEventPublisher:
    def __init__(self, channel_layer=None):
        self.channel_layer = channel_layer

    def publish_created(self, observation) -> bool:
        event = observation_created_event(observation)
        try:
            layer = self.channel_layer or get_channel_layer()
            async_to_sync(layer.group_send)(
                city_group(observation.city_id),
                {"type": "weather.observation", "event": event},
            )
        except Exception:
            logger.warning(
                "weather_event_publication_failed",
                extra={"city_id": str(observation.city_id), "observation_id": observation.id},
            )
            return False
        logger.info(
            "weather_event_published",
            extra={"city_id": str(observation.city_id), "observation_id": observation.id},
        )
        return True
