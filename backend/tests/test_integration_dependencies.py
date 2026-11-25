import pytest
from django.core.cache import cache
from django.db import connection


@pytest.mark.integration
@pytest.mark.django_db
def test_real_postgres_and_redis_connectivity() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        assert cursor.fetchone() == (1,)

    cache.set("atmos:test:connectivity", "ok", timeout=5)
    assert cache.get("atmos:test:connectivity") == "ok"
    cache.delete("atmos:test:connectivity")

