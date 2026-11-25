from rest_framework.response import Response
from rest_framework.views import exception_handler


def safe_exception_handler(exc, context):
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

