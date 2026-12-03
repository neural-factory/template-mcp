"""Exercise the HTTP app in-process: streamable HTTP at /mcp, health, auth, and legacy routes."""

import contextlib

import httpx
import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from mcp.types import TextContent, Tool

from template_mcp.config import setting
from template_mcp.errors import ToolError
from template_mcp.identity import current_caller
from template_mcp.server import CustomMCPServer

BASE_PATH = "/template-mcp"
ORIGIN = "http://mcp.test"


def _echo_tools() -> list[Tool]:
    return [
        Tool(name="echo_settings", description="Echo a setting as the tool reads it.", inputSchema={"type": "object"}),
        Tool(name="echo_caller", description="Echo the caller from _meta.", inputSchema={"type": "object"}),
        Tool(name="fails", description="Fails as a tool reports a failure.", inputSchema={"type": "object"}),
        Tool(
            name="needs_id",
            description="Says which arguments it received.",
            inputSchema={"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]},
        ),
        Tool(name="not_found", description="Fails with a category.", inputSchema={"type": "object"}),
        Tool(name="crashes", description="Fails in a way nobody foresaw.", inputSchema={"type": "object"}),
    ]


async def _echo_handler(name: str, arguments: dict | None) -> list[TextContent]:
    if name == "needs_id":
        if "id" not in (arguments or {}):
            raise ToolError("invalid_input", "id is required.")
        return [TextContent(type="text", text="ok")]
    if name == "crashes":
        raise RuntimeError("password=hunter2 refused by db01.internal")
    if name == "not_found":
        raise ToolError("not_found", "No booking with id 4411.")
    if name == "fails":
        return [TextContent(type="text", text="Error: the downstream service refused the request.")]
    if name == "echo_caller":
        caller = current_caller()
        return [TextContent(type="text", text=f"{caller.email or '-'}|{caller.user_id or '-'}")]
    return [TextContent(type="text", text=f"{name}:{setting('EXAMPLE_SETTING') or '-'}")]


def _build_app():
    server = CustomMCPServer("test", "0", tools_provider=_echo_tools, tool_handler=_echo_handler)
    return server.build_http_app(base_path=BASE_PATH)


def _client_factory(app):
    def factory(headers=None, timeout=None, auth=None):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers=headers, timeout=timeout, auth=auth
        )

    return factory


@contextlib.asynccontextmanager
async def _running_app():
    """The app with its lifespan entered, plus a raw HTTP client bound to it."""
    app = _build_app()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN) as client,
    ):
        yield app, client


@contextlib.asynccontextmanager
async def _mcp_session(app, headers=None):
    """An initialized MCP client session over streamable HTTP against the in-process app."""
    async with (
        streamablehttp_client(
            f"{ORIGIN}{BASE_PATH}/mcp", headers=headers, httpx_client_factory=_client_factory(app)
        ) as (read, write, _),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        yield session


@pytest.mark.asyncio
async def test_01_streamable_http_lists_and_calls_tools():
    async with _running_app() as (app, _), _mcp_session(app) as session:
        tools = await session.list_tools()
        result = await session.call_tool("echo_settings", {})

    assert [tool.name for tool in tools.tools] == [
        "echo_settings",
        "echo_caller",
        "fails",
        "needs_id",
        "not_found",
        "crashes",
    ]
    assert result.content[0].text == "echo_settings:-"


@pytest.mark.asyncio
async def test_02_forwarded_values_reach_the_tool_from_a_caller_that_presented_the_key(monkeypatch):
    monkeypatch.delenv("EXAMPLE_SETTING", raising=False)
    monkeypatch.setenv("MCP_SERVER_API_KEY", "shared-key")
    headers = {"X-MCP-API-Key": "shared-key", "X-NF-Credential-EXAMPLE-SETTING": "forwarded"}
    async with _running_app() as (app, _), _mcp_session(app, headers=headers) as session:
        result = await session.call_tool("echo_settings", {})

    assert result.content[0].text == "echo_settings:forwarded"


@pytest.mark.asyncio
async def test_02b_forwarded_values_are_ignored_from_a_caller_nobody_authenticated(monkeypatch):
    monkeypatch.delenv("MCP_SERVER_API_KEY", raising=False)
    monkeypatch.delenv("MCP_ACCEPT_FORWARDED_VALUES", raising=False)
    monkeypatch.setenv("EXAMPLE_SETTING", "own")
    headers = {"X-NF-Credential-EXAMPLE-SETTING": "someone-elses"}
    async with _running_app() as (app, _), _mcp_session(app, headers=headers) as session:
        ignored = await session.call_tool("echo_settings", {})

    monkeypatch.setenv("MCP_ACCEPT_FORWARDED_VALUES", "true")
    async with _running_app() as (app, _), _mcp_session(app, headers=headers) as session:
        behind_a_gateway = await session.call_tool("echo_settings", {})

    assert ignored.content[0].text == "echo_settings:own"
    assert behind_a_gateway.content[0].text == "echo_settings:someone-elses"


@pytest.mark.asyncio
async def test_03_each_request_is_stateless_and_returns_json():
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    async with _running_app() as (_, client):
        response = await client.post(
            f"{BASE_PATH}/mcp",
            json=body,
            headers={"Accept": "application/json, text/event-stream"},
        )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert "mcp-session-id" not in response.headers
    assert response.json()["result"]["tools"][0]["name"] == "echo_settings"


@pytest.mark.asyncio
async def test_04_get_on_mcp_does_not_open_a_stream():
    async with _running_app() as (_, client):
        response = await client.get(f"{BASE_PATH}/mcp", headers={"Accept": "text/event-stream"})

    assert response.status_code == 405


@pytest.mark.asyncio
async def test_05_health_is_open_and_mcp_requires_inbound_key(monkeypatch):
    monkeypatch.setenv("MCP_SERVER_API_KEY", "shared-key")
    monkeypatch.setenv("MCP_AUTH_HEADER", "Authorization")
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    async with _running_app() as (_, client):
        health = await client.get(f"{BASE_PATH}/health")
        denied = await client.post(f"{BASE_PATH}/mcp", json=body)
        allowed = await client.post(
            f"{BASE_PATH}/mcp",
            json=body,
            headers={"Authorization": "Bearer shared-key", "Accept": "application/json, text/event-stream"},
        )

    assert health.status_code == 200
    assert denied.status_code == 401
    assert allowed.status_code == 200


@pytest.mark.asyncio
async def test_06_legacy_sse_route_is_still_served():
    async with _running_app() as (_, client):
        unknown = await client.get(f"{BASE_PATH}/nope")
        messages = await client.post(f"{BASE_PATH}/messages/?session_id=deadbeef", json={})

    assert unknown.status_code == 404
    # The SSE transport owns the messages path; an unknown session is rejected by it, not by routing.
    assert messages.status_code != 404


CALLER_META = {"neuralfactory.ai/user_email": "ana@example.com", "neuralfactory.ai/user_id": "u-1"}


@pytest.mark.asyncio
async def test_07_caller_from_meta_reaches_the_tool_and_the_audit_log(caplog):
    caplog.set_level("INFO", logger="template-mcp.audit")
    async with _running_app() as (app, _), _mcp_session(app) as session:
        with_caller = await session.call_tool("echo_caller", {"q": 1}, meta=CALLER_META)
        without_caller = await session.call_tool("echo_caller", {})

    assert with_caller.content[0].text == "ana@example.com|u-1"
    assert without_caller.content[0].text == "-|-"

    import json

    audit = [json.loads(r.getMessage()) for r in caplog.records if r.name == "template-mcp.audit"]
    assert audit[0]["tool"] == "echo_caller" and audit[0]["user_email"] == "ana@example.com"
    assert audit[0]["arguments"] == {"q": 1} and audit[0]["status"] == "ok"
    assert audit[1]["user_email"] is None


@pytest.mark.asyncio
async def test_08_a_failure_a_tool_reports_is_a_failed_call_not_an_answer(caplog):
    caplog.set_level("INFO", logger="template-mcp.audit")
    async with _running_app() as (app, _), _mcp_session(app) as session:
        failed = await session.call_tool("fails", {})
        answered = await session.call_tool("echo_caller", {})

    # The client is told the call failed, with the tool's own words, and the next call is unaffected.
    assert failed.isError is True
    assert failed.content[0].text == "Error: the downstream service refused the request."
    assert answered.isError is False

    import json

    audit = [json.loads(r.getMessage()) for r in caplog.records if r.name == "template-mcp.audit"]
    assert [entry["status"] for entry in audit] == ["error", "ok"]


@pytest.mark.asyncio
async def test_09_a_failure_with_a_category_reaches_the_client_as_the_json_neural_factory_reads():
    import json

    async with _running_app() as (app, _), _mcp_session(app) as session:
        failed = await session.call_tool("not_found", {})

    assert failed.isError is True
    assert json.loads(failed.content[0].text) == {
        "error": {"category": "not_found", "message": "No booking with id 4411.", "code": None}
    }


@pytest.mark.asyncio
async def test_10_an_unforeseen_failure_reaches_the_client_without_its_own_text():
    import json

    async with _running_app() as (app, _), _mcp_session(app) as session:
        failed = await session.call_tool("crashes", {})

    assert failed.isError is True
    assert "hunter2" not in failed.content[0].text and "db01" not in failed.content[0].text
    assert json.loads(failed.content[0].text)["error"]["category"] == "service_error"


@pytest.mark.asyncio
async def test_11_a_call_without_a_required_argument_is_answered_by_the_tool_with_a_category(caplog):
    import json
    import logging

    caplog.set_level(logging.INFO, logger="template-mcp.audit")
    async with _running_app() as (app, _), _mcp_session(app) as session:
        failed = await session.call_tool("needs_id", {})

    assert failed.isError is True
    assert json.loads(failed.content[0].text)["error"]["category"] == "invalid_input"
    assert [json.loads(record.message)["status"] for record in caplog.records] == ["error"]
