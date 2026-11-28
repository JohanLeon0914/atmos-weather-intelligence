import json
import logging
import time
from collections import deque
from datetime import UTC, datetime
from uuid import UUID

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.conf import settings

from weather.coordination import (
    CoordinationUnavailable,
    MonitoringLeaseStore,
    MonitoringLimitExceeded,
)
from weather.events import city_group
from weather.models import City
from weather.providers.factory import build_weather_provider

logger = logging.getLogger(__name__)


class WeatherConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        self.subscriptions: set[str] = set()
        self.message_times = deque()
        await self.accept()

    async def disconnect(self, close_code):
        for city_id in self.subscriptions:
            await self.channel_layer.group_discard(city_group(city_id), self.channel_name)
        logger.info("weather_websocket_disconnected")

    async def receive(self, text_data=None, bytes_data=None, **kwargs):
        size = len(text_data.encode()) if text_data is not None else len(bytes_data or b"")
        if size > settings.MAX_WEBSOCKET_MESSAGE_BYTES:
            await self.send_error("message_too_large")
            await self.close(code=4409)
            return
        if bytes_data is not None:
            await self.send_error("binary_messages_unsupported")
            return
        try:
            content = json.loads(text_data)
        except (TypeError, ValueError):
            await self.send_error("invalid_json")
            return
        await self.receive_json(content, **kwargs)

    async def receive_json(self, content, **kwargs):
        if not self._within_message_rate():
            await self.send_error("rate_limited")
            await self.close(code=4429)
            return
        if not isinstance(content, dict) or content.get("schema_version") != 1:
            await self.send_error("invalid_message")
            return
        message_type = content.get("type")
        if message_type not in {"weather.subscribe.v1", "weather.unsubscribe.v1"}:
            await self.send_error("unsupported_message")
            return
        city_ids = content.get("city_ids")
        if not isinstance(city_ids, list) or not city_ids:
            await self.send_error("invalid_city_ids")
            return
        try:
            normalized = [str(UUID(value)) for value in city_ids]
        except (TypeError, ValueError):
            await self.send_error("invalid_city_ids")
            return
        if len(set(normalized)) != len(normalized):
            await self.send_error("invalid_city_ids")
            return
        if message_type == "weather.subscribe.v1":
            await self._subscribe(normalized)
        else:
            await self._unsubscribe(normalized)

    async def _subscribe(self, city_ids):
        proposed = self.subscriptions | set(city_ids)
        if len(proposed) > settings.MAX_WEBSOCKET_SUBSCRIPTIONS:
            await self.send_error("subscription_limit_exceeded")
            return
        existing = await self._existing_city_ids(city_ids)
        if set(city_ids) != existing:
            await self.send_error("city_not_found")
            return
        for city_id in set(city_ids) - self.subscriptions:
            await self.channel_layer.group_add(city_group(city_id), self.channel_name)
            self.subscriptions.add(city_id)
            await self._activate_lease(city_id)
        logger.info(
            "weather_websocket_subscribed", extra={"subscription_count": len(self.subscriptions)}
        )
        await self.send_json(self._ack("weather.subscribed.v1"))

    async def _unsubscribe(self, city_ids):
        for city_id in set(city_ids) & self.subscriptions:
            await self.channel_layer.group_discard(city_group(city_id), self.channel_name)
            self.subscriptions.remove(city_id)
        await self.send_json(self._ack("weather.unsubscribed.v1"))

    async def weather_observation(self, event):
        await self.send_json(event["event"])

    async def send_error(self, code: str):
        await self.send_json({"type": "weather.error.v1", "schema_version": 1, "code": code})

    def _ack(self, event_type):
        return {
            "type": event_type,
            "schema_version": 1,
            "city_ids": sorted(self.subscriptions),
            "event_timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        }

    def _within_message_rate(self) -> bool:
        now = time.monotonic()
        while self.message_times and self.message_times[0] <= now - 60:
            self.message_times.popleft()
        if len(self.message_times) >= settings.MAX_WEBSOCKET_MESSAGES_PER_MINUTE:
            return False
        self.message_times.append(now)
        return True

    @database_sync_to_async
    def _existing_city_ids(self, city_ids):
        return set(
            str(value)
            for value in City.objects.filter(pk__in=city_ids).values_list("id", flat=True)
        )

    @database_sync_to_async
    def _activate_lease(self, city_id):
        try:
            MonitoringLeaseStore().activate(city_id, build_weather_provider().name)
        except (CoordinationUnavailable, MonitoringLimitExceeded):
            logger.warning("weather_websocket_lease_unavailable")
