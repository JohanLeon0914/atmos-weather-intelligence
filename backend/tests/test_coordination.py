from concurrent.futures import ThreadPoolExecutor

import pytest
from django.test import override_settings
from django_redis import get_redis_connection

from weather.coordination import (
    LockHandle,
    MonitoringLeaseStore,
    MonitoringLimitExceeded,
    RefreshCoordinator,
)


@pytest.fixture
def redis_client():
    client = get_redis_connection("default")
    yield client
    for pattern in ("weather:refresh-lock:v1:test:*", "weather:monitoring:v1:test"):
        keys = client.keys(pattern)
        if keys:
            client.delete(*keys)


@pytest.mark.integration
def test_lock_acquisition_contention_independence_and_safe_release(redis_client):
    coordinator = RefreshCoordinator(redis_client)
    first = coordinator.acquire("city-a", "test")
    assert first is not None
    assert coordinator.acquire("city-a", "test") is None
    independent = coordinator.acquire("city-b", "test")
    assert independent is not None
    assert coordinator.release(LockHandle(first.key, "wrong-owner")) is False
    assert redis_client.exists(first.key)
    assert coordinator.release(first) is True
    assert coordinator.release(independent) is True


@pytest.mark.integration
def test_concurrent_lock_has_one_winner(redis_client):
    def acquire():
        return RefreshCoordinator(redis_client).acquire("city-concurrent", "test")

    with ThreadPoolExecutor(max_workers=4) as executor:
        handles = list(executor.map(lambda _: acquire(), range(4)))
    winners = [handle for handle in handles if handle]
    assert len(winners) == 1
    RefreshCoordinator(redis_client).release(winners[0])


@pytest.mark.integration
@override_settings(MAX_MONITORED_CITIES=2, MONITORED_CITY_LEASE_SECONDS=1800)
def test_monitoring_leases_renew_expire_enumerate_and_limit(redis_client):
    now = [1000.0]
    store = MonitoringLeaseStore(redis_client, clock=lambda: now[0])
    first_expiry = store.activate("city-a", "test")
    assert first_expiry == 2800
    now[0] = 1100
    assert store.activate("city-a", "test") == 2900
    store.activate("city-b", "test")
    with pytest.raises(MonitoringLimitExceeded):
        store.activate("city-c", "test")
    assert store.active_city_ids("test", 10) == ["city-a", "city-b"]
    now[0] = 3000
    assert store.active_city_ids("test", 10) == []
