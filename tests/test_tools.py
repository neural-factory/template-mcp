import json

import pytest

from template_mcp import client, tools
from template_mcp.config import AppSettings

TEST_SETTINGS = AppSettings(database_connection_string="driver://database")


@pytest.mark.asyncio
async def test_01_tool_is_discoverable():
    names = [tool.name for tool in tools.get_tools()]

    assert names == ["sample_database_lookup"]


@pytest.mark.asyncio
async def test_02_sample_database_lookup_returns_markdown(monkeypatch):
    async def fake_fetch_sample_data(_settings, user_email=None):
        return [{"sample_value": 1}]

    monkeypatch.setattr(client, "fetch_sample_data", fake_fetch_sample_data)

    result = await tools.handle_tool(
        "sample_database_lookup",
        {},
        settings_provider=lambda: TEST_SETTINGS,
    )

    assert len(result) == 1
    assert "| sample_value |" in result[0].text
    assert "| 1 |" in result[0].text


@pytest.mark.asyncio
async def test_03_sample_database_lookup_returns_json(monkeypatch):
    async def fake_fetch_sample_data(_settings, user_email=None):
        return [{"sample_value": 1}]

    monkeypatch.setattr(client, "fetch_sample_data", fake_fetch_sample_data)

    result = await tools.handle_tool(
        "sample_database_lookup",
        {"response_format": "json"},
        settings_provider=lambda: TEST_SETTINGS,
    )

    assert json.loads(result[0].text) == {
        "count": 1,
        "items": [{"sample_value": 1}],
    }


@pytest.mark.asyncio
async def test_04_unknown_tool_returns_helpful_error():
    result = await tools.handle_tool("missing_tool", {}, settings_provider=lambda: TEST_SETTINGS)

    assert "Available tool is sample_database_lookup" in result[0].text


@pytest.mark.asyncio
async def test_90_sample_database_lookup_passes_the_caller_email(monkeypatch):
    from template_mcp.identity import Caller, reset_caller, set_caller

    seen = {}

    async def fake_fetch_sample_data(_settings, user_email=None):
        seen["user_email"] = user_email
        return [{"sample_value": 1, "requested_by": user_email}]

    monkeypatch.setattr(client, "fetch_sample_data", fake_fetch_sample_data)

    token = set_caller(Caller(email="ana@bank.test", user_id="u-1"))
    try:
        await tools.handle_tool("sample_database_lookup", {}, settings_provider=lambda: TEST_SETTINGS)
    finally:
        reset_caller(token)

    assert seen["user_email"] == "ana@bank.test"
