import json

from django.db import OperationalError
from django.test import RequestFactory

from config.exceptions import safe_exception_handler
from config.middleware import ControlledDatabaseFailureMiddleware
from config.settings import DATABASES


def test_database_statement_and_lock_timeouts_are_bounded():
    options = DATABASES["default"]["OPTIONS"]
    assert options["connect_timeout"] <= 2
    assert "statement_timeout=" in options["options"]
    assert "lock_timeout=" in options["options"]


def test_drf_database_errors_are_safe_503_without_exception_details(caplog):
    request = RequestFactory().get("/api/v1/weather/")
    response = safe_exception_handler(
        OperationalError("postgres://user:private@host/secret"), {"request": request}
    )
    assert response.status_code == 503
    assert response.data["error"]["code"] == "database_unavailable"
    assert "private" not in str(response.data)
    assert "secret" not in caplog.text


def test_non_database_exceptions_are_not_rewritten():
    response = safe_exception_handler(ValueError("bad request"), {"request": None})
    assert response is None


def test_middleware_maps_database_failure_without_leaking_exception_text():
    request = RequestFactory().get("/api/v1/weather/")
    middleware = ControlledDatabaseFailureMiddleware(lambda _: None)
    response = middleware.process_exception(
        request, OperationalError("postgres://user:private@host/secret")
    )
    assert response.status_code == 503
    assert json.loads(response.content)["error"]["code"] == "database_unavailable"
    assert "private" not in response.content.decode()


def test_database_failure_middleware_ignores_application_errors():
    middleware = ControlledDatabaseFailureMiddleware(lambda _: None)
    assert middleware.process_exception(RequestFactory().get("/"), ValueError("input")) is None
