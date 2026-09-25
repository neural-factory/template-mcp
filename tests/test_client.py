from typing import ClassVar

import pytest
from sqlalchemy.exc import SQLAlchemyError

from template_mcp import client
from template_mcp.config import AppSettings

TEST_SETTINGS = AppSettings(database_connection_string="driver://database")


class FakeResult:
    def mappings(self):
        return self

    def fetchall(self):
        return [{"sample_value": 1}]


class FakeConnection:
    executed: ClassVar[list] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, _exc_type, _exc, _tb):
        return None

    async def execute(self, query, params=None):
        FakeConnection.executed.append((str(query), params))
        return FakeResult()


class FakeEngine:
    def connect(self):
        return FakeConnection()

    async def dispose(self):
        return None


@pytest.mark.asyncio
async def test_01_fetch_sample_data_requires_connection_string():
    with pytest.raises(RuntimeError, match="Database connection string is not configured"):
        await client.fetch_sample_data(AppSettings(database_connection_string=""))


@pytest.mark.asyncio
async def test_02_fetch_sample_data_returns_rows(monkeypatch):
    def fake_create_async_engine(connection_string):
        assert connection_string == "driver://database"
        return FakeEngine()

    monkeypatch.setattr(client, "create_async_engine", fake_create_async_engine)

    assert await client.fetch_sample_data(TEST_SETTINGS) == [{"sample_value": 1}]


@pytest.mark.asyncio
async def test_03_fetch_sample_data_sanitizes_database_errors(monkeypatch):
    class FailingConnection(FakeConnection):
        async def execute(self, _query, _params=None):
            raise SQLAlchemyError("secret driver error")

    class FailingEngine(FakeEngine):
        def connect(self):
            return FailingConnection()

    monkeypatch.setattr(client, "create_async_engine", lambda _connection_string: FailingEngine())

    with pytest.raises(RuntimeError, match="Database query failed"):
        await client.fetch_sample_data(TEST_SETTINGS)


def test_04_database_error_message_is_sanitized():
    assert (
        client._database_error_message(Exception())
        == "Database query failed. Check the connection string, query, and database permissions."
    )


@pytest.mark.asyncio
async def test_90_caller_email_is_bound_as_a_query_parameter(monkeypatch):
    FakeConnection.executed.clear()
    monkeypatch.setattr(client, "create_async_engine", lambda _connection_string: FakeEngine())

    await client.fetch_sample_data(TEST_SETTINGS, user_email="ana@bank.test")
    await client.fetch_sample_data(TEST_SETTINGS)

    (query, params), (_, no_caller) = FakeConnection.executed
    assert ":user_email" in query and "ana@bank.test" not in query
    assert params == {"user_email": "ana@bank.test"}
    assert no_caller == {"user_email": None}
