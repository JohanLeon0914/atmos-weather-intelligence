import pytest


@pytest.fixture(autouse=True)
def close_database_connections_after_test():
    """Do not carry persistent Django connections into pytest database teardown."""
    yield
    from django.db import connections

    connections.close_all()
