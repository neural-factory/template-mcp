"""What the server offers as a whole: every tool of every source, and the check Neural Factory
calls. The tools themselves are tested beside their source."""

import pytest
from mcp.types import Tool

from template_mcp import tools
from template_mcp.config import AppSettings
from template_mcp.errors import ToolError
from template_mcp.results import text


class Source:
    """A stand-in for a module of ``tools.SOURCES``: one tool, and a check that answers as told."""

    def __init__(self, name, check):
        self.TOOLS = [Tool(name=f"{name}_read", description="Reads.", inputSchema={"type": "object"})]
        self.HANDLERS = {f"{name}_read": self._read}
        self._check = check
        self.name = name

    async def _read(self, settings, arguments):
        return text(f"{self.name}:{arguments}")

    async def check(self, settings):
        if isinstance(self._check, Exception):
            raise self._check
        return self._check


def _sources(monkeypatch, *sources):
    monkeypatch.setattr(tools, "SOURCES", list(sources))


async def _call(name, arguments=None):
    return await tools.handle_tool(name, arguments, settings_provider=AppSettings)


def test_01_the_template_offers_its_tools_with_descriptions_and_flat_parameters():
    offered = tools.get_tools()

    assert offered[-1].name == "validate_credentials"
    assert len({tool.name for tool in offered}) == len(offered) > 1
    for tool in offered:
        assert tool.description and len(tool.name) <= 64
        for parameter in tool.inputSchema["properties"].values():
            assert parameter["type"] in {"string", "integer", "number", "boolean"} and parameter["description"]


def test_02_every_tool_of_every_source_has_its_function():
    for source in tools.SOURCES:
        assert {tool.name for tool in source.TOOLS} == set(source.HANDLERS)


async def test_03_a_call_reaches_the_source_that_offers_the_tool(monkeypatch):
    _sources(monkeypatch, Source("crm", "the CRM"), Source("hr", "the HR system"))

    assert (await _call("hr_read", {"id": "7"}))[0].text == "hr:{'id': '7'}"
    assert (await _call("crm_read"))[0].text == "crm:{}"


async def test_04_an_unknown_tool_is_invalid_input_and_names_what_is_offered(monkeypatch):
    _sources(monkeypatch, Source("crm", "the CRM"))

    with pytest.raises(ToolError) as failure:
        await _call("missing_tool")

    assert failure.value.category == "invalid_input"
    assert "crm_read" in failure.value.message and "validate_credentials" not in failure.value.message


async def test_05_validate_credentials_names_every_system_that_accepted(monkeypatch):
    _sources(monkeypatch, Source("crm", "the CRM"), Source("unused", None), Source("hr", "the HR system"))

    assert (await _call("validate_credentials"))[0].text == "Accepted by the CRM and the HR system."


async def test_06_validate_credentials_fails_when_a_system_refuses(monkeypatch):
    _sources(monkeypatch, Source("crm", "the CRM"), Source("hr", ToolError("service_error", "The HR system is down.")))

    with pytest.raises(ToolError) as failure:
        await _call("validate_credentials")

    assert failure.value.category == "service_error"


async def test_07_validate_credentials_fails_when_nothing_is_configured(monkeypatch):
    _sources(monkeypatch, Source("crm", None))

    with pytest.raises(ToolError) as failure:
        await _call("validate_credentials")

    assert failure.value.category == "configuration"
