from unittest.mock import MagicMock, patch

from health.checks import check_postgres, check_redis


@patch("health.checks.connections")
def test_postgres_check_hides_dependency_errors(mock_connections) -> None:
    mock_connections.__getitem__.side_effect = RuntimeError("postgres://user:secret@host/db")

    assert check_postgres() is False


@patch("health.checks.cache")
def test_redis_check_hides_dependency_errors(mock_cache: MagicMock) -> None:
    mock_cache.set.side_effect = RuntimeError("redis://:secret@host")

    assert check_redis() is False

