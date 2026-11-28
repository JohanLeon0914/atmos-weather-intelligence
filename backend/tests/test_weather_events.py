from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import Mock

import pytest
from django.db import transaction

from weather.domain import NormalizedObservation
from weather.events import observation_created_event
from weather.models import City, WeatherData
from weather.repositories import WeatherRepository


@pytest.fixture
def event_city(db):
    return City.objects.create(
        name="Event City",
        country_code="CO",
        latitude="1.000001",
        longitude="-70.000001",
        provider="demo",
        provider_city_id="event-city",
    )


def value(identifier="event-1"):
    return NormalizedObservation(
        Decimal("20.10"),
        55,
        Decimal("2.30"),
        datetime(2026, 1, 1, tzinfo=UTC),
        "demo",
        identifier,
    )


@pytest.mark.django_db
def test_new_observation_publishes_after_commit_only(
    event_city, django_capture_on_commit_callbacks
):
    publisher = Mock()
    repository = WeatherRepository(publisher)
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        observation, created = repository.persist(event_city, value())
        assert created is True
        assert publisher.publish_created.call_count == 0
    assert len(callbacks) == 1
    callbacks[0]()
    publisher.publish_created.assert_called_once_with(observation)


@pytest.mark.django_db
def test_duplicate_does_not_publish(event_city, django_capture_on_commit_callbacks):
    WeatherData.objects.create(
        city=event_city,
        temperature_c=20,
        humidity_percent=55,
        wind_speed_mps=2,
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        provider="demo",
        provider_observation_id="event-1",
    )
    publisher = Mock()
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        _, created = WeatherRepository(publisher).persist(event_city, value())
    assert created is False
    assert callbacks == []
    publisher.publish_created.assert_not_called()


@pytest.mark.django_db(transaction=True)
def test_rollback_does_not_publish(event_city):
    publisher = Mock()
    with pytest.raises(RuntimeError), transaction.atomic():
        WeatherRepository(publisher).persist(event_city, value())
        raise RuntimeError("rollback")
    publisher.publish_created.assert_not_called()
    assert not WeatherData.objects.filter(provider_observation_id="event-1").exists()


def test_event_contract_contains_stable_evidence(event_city):
    observation = WeatherData(
        id=42,
        city=event_city,
        temperature_c=Decimal("20.10"),
        humidity_percent=55,
        wind_speed_mps=Decimal("2.30"),
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        provider="demo",
    )
    event = observation_created_event(observation)
    assert event["type"] == "weather.observation.created.v1"
    assert event["schema_version"] == 1
    assert event["observation_id"] == 42
    assert event["payload"]["provenance"] == "demo"
