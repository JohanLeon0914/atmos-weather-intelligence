from django.http import JsonResponse
from django.views.decorators.http import require_GET

from .checks import check_postgres, check_redis


@require_GET
def live(_request):
    return JsonResponse({"status": "healthy"})


@require_GET
def ready(_request):
    postgres_healthy = check_postgres()
    redis_healthy = check_redis()
    dependencies = {
        "postgres": {"status": "healthy" if postgres_healthy else "unavailable"},
        "redis": {"status": "healthy" if redis_healthy else "unavailable"},
    }
    if not postgres_healthy:
        return JsonResponse({"status": "unavailable", "dependencies": dependencies}, status=503)
    if not redis_healthy:
        return JsonResponse(
            {
                "status": "degraded",
                "dependencies": dependencies,
                "limitations": [
                    "cache",
                    "websocket_distribution",
                    "refresh_coordination",
                    "monitoring_leases",
                    "background_jobs",
                    "weather_refresh_throttling",
                ],
            }
        )
    return JsonResponse({"status": "healthy", "dependencies": dependencies})
