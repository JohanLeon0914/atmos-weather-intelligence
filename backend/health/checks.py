from django.core.cache import cache
from django.db import connections


def check_postgres() -> bool:
    try:
        with connections["default"].cursor() as cursor:
            cursor.execute("SELECT 1")
            return cursor.fetchone() == (1,)
    except Exception:
        return False


def check_redis() -> bool:
    key = "atmos:health:readiness"
    try:
        cache.set(key, "ok", timeout=5)
        healthy = cache.get(key) == "ok"
        cache.delete(key)
        return healthy
    except Exception:
        return False

