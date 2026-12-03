"""The database sample against a faked engine: what the tool returns, that its query is fixed and
its values bound, and that a driver's own error never leaves the server."""

import json
from typing import ClassVar

import pytest
from sqlalchemy.exc import SQLAlchemyError

from template_mcp import database
from template_mcp.config import AppSettings
from template_mcp.errors import ToolError
from template_mcp.identity import Caller, reset_caller, set_caller

SETTINGS = AppSettings(database_connection_string="driver://database")


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def mappings(self):
        return self

    def fetchmany(self, size):
        return self.rows[:size]


class FakeConnection:
    executed: ClassVar[list] = []
    rows: ClassVar[list] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, _exc_type, _exc, _tb):
        return None

    async def execute(self, query, params=None):
        FakeConnection.executed.append((str(query), params))
        return FakeResult(FakeConnection.rows)


class FakeEngine:
    disposed: ClassVar[int] = 0

    def connect(self):
        return FakeConnection()

    async def dispose(self):
        FakeEngine.disposed += 1


@pytest.fixture(autouse=True)
def opened(monkeypatch):
    """Every engine the code opens is a fake; the fixture is the connection strings it opened."""
    FakeConnection.executed.clear()
    FakeConnection.rows = [{"sample_value": 1, "note": "a|b"}]
    FakeEngine.disposed = 0
    strings = []

    def create(connection_string):
        strings.append(connection_string)
        return FakeEngine()

    monkeypatch.setattr(database, "create_async_engine", create)
    return strings


async def test_01_the_tool_returns_a_table_or_json(opened):
    table = await database.sample_database_lookup(SETTINGS, {})
    as_json = await database.sample_database_lookup(SETTINGS, {"response_format": "json"})

    assert "| sample_value | note |" in table[0].text and "| 1 | a\\|b |" in table[0].text
    assert json.loads(as_json[0].text) == {
        "count": 1,
        "truncated": False,
        "items": [{"sample_value": 1, "note": "a|b"}],
    }
    assert opened == ["driver://database", "driver://database"]
    assert FakeEngine.disposed == 2


async def test_02_a_large_result_is_cut_and_says_so():
    FakeConnection.rows = [{"n": n} for n in range(database.MAX_ROWS + 50)]

    as_json = json.loads((await database.sample_database_lookup(SETTINGS, {"response_format": "json"}))[0].text)
    table = (await database.sample_database_lookup(SETTINGS, {}))[0].text

    assert (as_json["count"], as_json["truncated"]) == (database.MAX_ROWS, True)
    assert f"Only the first {database.MAX_ROWS} rows are shown" in table


async def test_03_no_rows_is_said_in_words():
    FakeConnection.rows = []

    assert (await database.sample_database_lookup(SETTINGS, {}))[0].text == "The query returned no rows."


async def test_04_the_caller_is_bound_as_a_parameter_never_written_into_the_query():
    token = set_caller(Caller(email="ana@example.com"))
    try:
        await database.sample_database_lookup(SETTINGS, {})
    finally:
        reset_caller(token)
    await database.sample_database_lookup(SETTINGS, {})

    (query, params), (_, no_caller) = FakeConnection.executed
    assert ":user_email" in query and "ana@example.com" not in query
    assert params == {"user_email": "ana@example.com"}
    assert no_caller == {"user_email": None}


async def test_05_a_wrong_argument_is_invalid_input(opened):
    with pytest.raises(ToolError) as failure:
        await database.sample_database_lookup(SETTINGS, {"response_format": "xml"})

    assert failure.value.category == "invalid_input"
    assert opened == []


async def test_06_a_missing_connection_string_is_a_configuration_failure(opened):
    with pytest.raises(ToolError) as failure:
        await database.sample_database_lookup(AppSettings(), {})

    assert failure.value.category == "configuration"
    assert opened == []


async def test_07_a_driver_error_is_a_service_error_without_its_own_text(monkeypatch):
    class FailingConnection(FakeConnection):
        async def execute(self, _query, _params=None):
            raise SQLAlchemyError("login failed for user 'svc' on host db01.internal")

    class FailingEngine(FakeEngine):
        def connect(self):
            return FailingConnection()

    monkeypatch.setattr(database, "create_async_engine", lambda _connection_string: FailingEngine())

    with pytest.raises(ToolError) as failure:
        await database.sample_database_lookup(SETTINGS, {})

    assert failure.value.category == "service_error"
    assert "db01" not in failure.value.message and "svc" not in failure.value.message
    assert FakeEngine.disposed == 1


async def test_08_the_check_is_one_cheap_query_and_is_skipped_without_a_database(opened):
    assert await database.check(SETTINGS) == "the database"
    assert await database.check(AppSettings()) is None

    assert FakeConnection.executed == [("SELECT 1", {})]
    assert opened == ["driver://database"]


async def test_09_a_driver_that_is_not_installed_is_a_configuration_failure(monkeypatch):
    def no_driver(_connection_string):
        raise ImportError("libodbc.so.2: cannot open shared object file")

    monkeypatch.setattr(database, "create_async_engine", no_driver)

    with pytest.raises(ToolError) as failure:
        await database.check(SETTINGS)

    assert failure.value.category == "configuration"
    assert "libodbc" not in failure.value.message
