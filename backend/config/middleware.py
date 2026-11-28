import logging

from django.db import DatabaseError
from django.http import JsonResponse

logger = logging.getLogger(__name__)


class ControlledDatabaseFailureMiddleware:
    """Map database failures outside DRF views to a safe bounded response."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        if not isinstance(exception, DatabaseError):
            return None
        logger.warning("database_request_failed", extra={"dependency": "postgres"})
        return JsonResponse(
            {
                "error": {
                    "code": "database_unavailable",
                    "message": "Weather data is temporarily unavailable.",
                    "details": [],
                    "request_id": request.headers.get("X-Request-ID"),
                }
            },
            status=503,
        )
