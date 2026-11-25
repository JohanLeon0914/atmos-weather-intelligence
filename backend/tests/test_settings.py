import pytest
from django.core.exceptions import ImproperlyConfigured

from config.settings import env_bool, env_int


def test_env_bool_rejects_ambiguous_values(monkeypatch) -> None:
    monkeypatch.setenv("TEST_BOOLEAN", "sometimes")

    with pytest.raises(ImproperlyConfigured, match="must be a boolean"):
        env_bool("TEST_BOOLEAN")


def test_env_int_enforces_minimum(monkeypatch) -> None:
    monkeypatch.setenv("TEST_INTEGER", "0")

    with pytest.raises(ImproperlyConfigured, match="at least 1"):
        env_int("TEST_INTEGER", 2, minimum=1)

