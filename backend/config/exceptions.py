import logging

from django.db import DatabaseError
from rest_framework.views import exception_handler

from weather.exceptions import WeatherAPIError

logger = logging.getLogger(__name__)


def safe_exception_handler(exc, context):
    if isinstance(exc, WeatherAPIError):
        from rest_framework.response import Response

        request = context.get("request")
        return Response(
            {
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                    "request_id": request.headers.get("X-Request-ID") if request else None,
                }
            },
            status=exc.status_code,
        )
    if isinstance(exc, DatabaseError):
        from rest_framework.response import Response

        logger.warning("database_request_failed", extra={"dependency": "postgres"})
        request = context.get("request")
        return Response(
            {
                "error": {
                    "code": "database_unavailable",
                    "message": "Weather data is temporarily unavailable.",
                    "details": [],
                    "request_id": request.headers.get("X-Request-ID") if request else None,
                }
            },
            status=503,
        )
    response = exception_handler(exc, context)
    if response is None:
        return None
    request = context.get("request")
    request_id = request.headers.get("X-Request-ID") if request else None
    details = response.data
    response.data = {
        "error": {
            "code": "request_failed",
            "message": "The request could not be completed.",
            "details": details,
            "request_id": request_id,
        }
    }
    return response
