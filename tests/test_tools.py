import json

import pytest

from custom_mcp_template import client, tools
from custom_mcp_template.config import AppSettings

TEST_SETTINGS = AppSettings(database_connection_string="driver://database")


@pytest.mark.asyncio
async def test_01_tool_is_discoverable():
    names = [tool.name for tool in tools.get_tools()]

    assert names == ["sample_database_lookup"]


@pytest.mark.asyncio
async def test_02_sample_database_lookup_returns_markdown(monkeypatch):
    async def fake_fetch_sample_data(_settings):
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
    async def fake_fetch_sample_data(_settings):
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

