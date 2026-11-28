import pytest
from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.db import connections

from config.asgi import application
from weather.events import city_group
from weather.models import City


def communicator(origin=b"http://localhost:5173"):
    return WebsocketCommunicator(
        application,
        "/ws/weather/",
        headers=[(b"origin", origin)],
    )


def create_cities():
    return [
        City.objects.create(
            name="Socket One",
            country_code="CO",
            latitude="2.000001",
            longitude="-70.000001",
            provider="demo",
            provider_city_id="socket-one",
        ),
        City.objects.create(
            name="Socket Two",
            country_code="CO",
            latitude="2.000002",
            longitude="-70.000002",
            provider="demo",
            provider_city_id="socket-two",
        ),
    ]


@pytest.mark.django_db(transaction=True)
def test_websocket_subscription_delivery_isolation_unsubscribe_and_malformed():
    cities = create_cities()

    async def scenario():
        client = communicator()
        connected, _ = await client.connect()
        assert connected is True
        await client.send_json_to(
            {
                "type": "weather.subscribe.v1",
                "schema_version": 1,
                "city_ids": [str(cities[0].id)],
            }
        )
        ack = await client.receive_json_from(timeout=2)
        assert ack["type"] == "weather.subscribed.v1"

        event = {
            "type": "weather.observation.created.v1",
            "schema_version": 1,
            "event_id": "event-1",
            "city_id": str(cities[0].id),
            "observation_id": 99,
        }
        layer = get_channel_layer()
        await layer.group_send(
            city_group(cities[0].id), {"type": "weather.observation", "event": event}
        )
        assert await client.receive_json_from(timeout=2) == event

        await layer.group_send(
            city_group(cities[1].id),
            {"type": "weather.observation", "event": {**event, "city_id": str(cities[1].id)}},
        )
        assert await client.receive_nothing(timeout=0.2)

        await client.send_to(text_data="{")
        assert (await client.receive_json_from(timeout=2))["code"] == "invalid_json"
        await client.send_json_to(
            {
                "type": "weather.unsubscribe.v1",
                "schema_version": 1,
                "city_ids": [str(cities[0].id)],
            }
        )
        assert (await client.receive_json_from(timeout=2))["type"] == "weather.unsubscribed.v1"
        await client.disconnect()
        await database_sync_to_async(connections.close_all)()

    async_to_sync(scenario)()


@pytest.mark.django_db(transaction=True)
def test_websocket_validation_and_subscription_limit():
    cities = create_cities()

    async def scenario():
        client = communicator()
        assert (await client.connect())[0]
        await client.send_json_to(
            {
                "type": "unknown",
                "schema_version": 1,
                "city_ids": [str(cities[0].id)],
            }
        )
        assert (await client.receive_json_from())["code"] == "unsupported_message"
        await client.send_json_to(
            {
                "type": "weather.subscribe.v1",
                "schema_version": 1,
                "city_ids": [
                    str(cities[0].id),
                    str(cities[1].id),
                    "00000000-0000-0000-0000-000000000000",
                ],
            }
        )
        assert (await client.receive_json_from())["code"] == "subscription_limit_exceeded"
        await client.disconnect()
        await database_sync_to_async(connections.close_all)()

    async_to_sync(scenario)()


def test_websocket_rejects_invalid_origin():
    async def scenario():
        client = communicator(b"https://evil.example")
        connected, code = await client.connect()
        assert connected is False
        assert code == 1000
        client.stop()
        await database_sync_to_async(connections.close_all)()

    async_to_sync(scenario)()
