import asyncio
import contextlib
import json
import logging
import os
import secrets
import sys
import time
from collections.abc import Awaitable, Callable
from typing import Any

import click
import uvicorn
from dotenv import load_dotenv
from mcp.server.lowlevel import Server
from mcp.server.sse import SseServerTransport
from mcp.server.stdio import stdio_server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.types import TextContent, Tool
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Mount, Route

from template_mcp import tools
from template_mcp.config import reset_request_credentials, set_request_credentials
from template_mcp.errors import SERVICE_ERROR, ToolError
from template_mcp.identity import caller_from_meta, reset_caller, set_caller

SERVER_NAME = "Template MCP"
SERVER_VERSION = "0.1.0"
DEFAULT_PORT = 8080
FORWARDED_CREDENTIAL_PREFIX = "x-nf-credential-"

logger = logging.getLogger("template-mcp")
# One JSON line per tool call. Route this logger wherever the client collects audit logs.
audit_logger = logging.getLogger("template-mcp.audit")


class ToolFailed(Exception):
    """A tool call that did not succeed. Raised so the MCP result says so (``isError``): the client
    then knows the call failed, and an agent is told so instead of reading the text as an answer."""


class CustomMCPServer:
    def __init__(
        self,
        server_name: str,
        server_version: str,
        tools_provider: Callable[[], list[Tool]],
        tool_handler: Callable[[str, dict[str, Any] | None], Awaitable[list[TextContent]]],
    ):
        self.server_name = server_name
        self.server_version = server_version
        self.app = Server(server_name)

        @self.app.list_tools()
        async def list_tools() -> list[Tool]:
            return tools_provider()

        # Arguments are checked by the tool itself, so that a wrong call is answered with a category
        # (errors.py) and written to the audit log like every other call.
        @self.app.call_tool(validate_input=False)
        async def call_tool(name: str, arguments: dict[str, Any] | None) -> list[TextContent]:
            caller = caller_from_meta(self.app.request_context.meta)
            token = set_caller(caller)
            started = time.monotonic()
            status = "error"
            try:
                try:
                    result = await tool_handler(name, arguments)
                except ToolError as failure:
                    # One text block with the category Neural Factory reads (errors.py).
                    raise ToolFailed(failure.as_text()) from failure
                except Exception as failure:
                    # What a tool did not foresee stays in this server's log: an exception's own
                    # text can name hosts, queries and credentials, and would reach the agent.
                    logger.exception("Tool %s failed unexpectedly", name)
                    unexpected = ToolError(
                        SERVICE_ERROR, "The tool failed unexpectedly. The server's log has the detail."
                    )
                    raise ToolFailed(unexpected.as_text()) from failure
                if _is_error_result(result):
                    # Handed back as content, a failure reads to an MCP client as the tool's answer.
                    raise ToolFailed(result[0].text)
                status = "ok"
                return result
            finally:
                reset_caller(token)
                audit_logger.info(
                    json.dumps(
                        {
                            "event": "tool_call",
                            "tool": name,
                            "user_email": caller.email,
                            "user_id": caller.user_id,
                            "arguments": arguments or {},
                            "status": status,
                            "duration_ms": round((time.monotonic() - started) * 1000),
                        },
                        ensure_ascii=False,
                        default=str,
                    )
                )

    async def run_stdio(self) -> None:
        async with stdio_server() as streams:
            await self.app.run(streams[0], streams[1], self.app.create_initialization_options())

    def build_http_app(self, base_path: str = "", debug: bool = False) -> Starlette:
        """Build the ASGI app serving every HTTP transport under ``base_path``.

        Routes:
          ``{base_path}/health``     liveness probe, unauthenticated
          ``{base_path}/mcp``        MCP streamable HTTP, stateless with JSON responses
          ``{base_path}/sse``        legacy MCP SSE transport (with ``{base_path}/messages/``)

        The ``/mcp`` endpoint answers each request with a complete JSON body and keeps no
        session state, so it works through API gateways that buffer responses or spread
        requests across replicas. The SSE routes require a proxy that streams responses
        and routes the ``messages/`` POSTs to the same instance that holds the stream.
        """
        base_path = normalize_base_path(base_path)
        health_path = f"{base_path}/health"
        mcp_path = f"{base_path}/mcp"
        sse_path = f"{base_path}/sse"
        messages_path = f"{base_path}/messages/"

        mcp_app = self.app
        session_manager = StreamableHTTPSessionManager(app=mcp_app, json_response=True, stateless=True)

        # The SSE handshake advertises this path back to the client as the endpoint for
        # every subsequent JSON-RPC POST. It must be the path as seen by the client, so
        # any reverse-proxy prefix that is forwarded rather than stripped belongs here.
        sse = SseServerTransport(messages_path)

        async def health(_request):
            return PlainTextResponse("ok\n")

        # This server never initiates messages, so the optional server-to-client stream a
        # GET would open has nothing to carry. Refusing it keeps every request/response
        # bounded, which is what lets the endpoint work through a buffering gateway.
        no_server_stream = PlainTextResponse(
            "Method Not Allowed: this server does not offer a server-initiated stream\n",
            status_code=405,
            headers={"Allow": "POST"},
        )

        class StreamableHttpEndpoint:
            async def __call__(self, scope, receive, send):
                if scope["method"] == "GET":
                    await no_server_stream(scope, receive, send)
                    return
                await session_manager.handle_request(scope, receive, send)

        class SseEndpoint:
            async def __call__(self, scope, receive, send):
                async with sse.connect_sse(scope, receive, send) as streams:
                    await mcp_app.run(streams[0], streams[1], mcp_app.create_initialization_options())

        @contextlib.asynccontextmanager
        async def lifespan(_app):
            async with session_manager.run():
                yield

        starlette_app = Starlette(
            debug=debug,
            routes=[
                Route(health_path, endpoint=health),
                Route(mcp_path, endpoint=StreamableHttpEndpoint()),
                Route(sse_path, endpoint=SseEndpoint()),
                Mount(messages_path, app=sse.handle_post_message),
            ],
            lifespan=lifespan,
        )

        @starlette_app.middleware("http")
        async def authenticate_and_capture_credentials(request, call_next):
            if request.url.path != health_path:
                auth_error = _validate_inbound_api_key(request.headers)
                if auth_error:
                    return auth_error

            forwarded = _extract_forwarded_credentials(request.headers)
            if forwarded and not _forwarded_values_accepted():
                logger.warning(
                    "Ignored forwarded values (%s): set MCP_SERVER_API_KEY, or MCP_ACCEPT_FORWARDED_VALUES=true "
                    "when a gateway in front of this server authenticates every request",
                    ", ".join(sorted(forwarded)),
                )
                forwarded = {}
            token = set_request_credentials(forwarded)
            try:
                return await call_next(request)
            finally:
                reset_request_credentials(token)

        return starlette_app

    def run_http(self, port: int, debug: bool, base_path: str = "") -> None:
        app = self.build_http_app(base_path=base_path, debug=debug)
        uvicorn.run(app, host="0.0.0.0", port=port, log_level="debug" if debug else "info")


def normalize_base_path(base_path: str | None) -> str:
    """Return a base path as either "" or "/segment", tolerating missing or trailing slashes."""
    stripped = (base_path or "").strip().strip("/")
    return f"/{stripped}" if stripped else ""


def _is_error_result(result: list[TextContent]) -> bool:
    return bool(result) and getattr(result[0], "text", "").startswith("Error:")


def build_server() -> CustomMCPServer:
    return CustomMCPServer(
        server_name=SERVER_NAME,
        server_version=SERVER_VERSION,
        tools_provider=tools.get_tools,
        tool_handler=tools.handle_tool,
    )


def _validate_inbound_api_key(headers) -> PlainTextResponse | None:
    expected_key = os.environ.get("MCP_SERVER_API_KEY", "")
    if not expected_key:
        return None

    header_name = os.environ.get("MCP_AUTH_HEADER", "X-MCP-API-Key")
    provided = headers.get(header_name, "").encode()
    accepted = (expected_key.encode(), f"Bearer {expected_key}".encode())
    if any(secrets.compare_digest(provided, candidate) for candidate in accepted):
        return None

    return PlainTextResponse("Unauthorized MCP request\n", status_code=401)


def _forwarded_values_accepted() -> bool:
    """Whether ``X-NF-Credential-*`` headers may set this server's settings for a request.

    A forwarded value can point a tool at another database or API, so it is taken only from a
    caller this server has reason to trust: one that presented ``MCP_SERVER_API_KEY``, or any
    caller when the operator states that a gateway in front authenticates every request.
    """
    if os.environ.get("MCP_SERVER_API_KEY", ""):
        return True
    return os.environ.get("MCP_ACCEPT_FORWARDED_VALUES", "").strip().lower() in ("1", "true", "yes")


def _extract_forwarded_credentials(headers) -> dict[str, str]:
    credentials = {}
    for name, value in headers.items():
        normalized_name = name.lower()
        if not normalized_name.startswith(FORWARDED_CREDENTIAL_PREFIX) or not value:
            continue

        key = normalized_name.removeprefix(FORWARDED_CREDENTIAL_PREFIX).replace("-", "_").upper()
        credentials[key] = value

    return credentials


@click.command()
@click.option(
    "--transport",
    type=click.Choice(["stdio", "http", "sse"]),
    default="stdio",
    help="MCP transport to use. 'http' serves streamable HTTP at /mcp and legacy SSE at /sse; "
    "'sse' is an alias of 'http' kept for existing deployments.",
)
@click.option(
    "--port",
    default=DEFAULT_PORT,
    envvar="PORT",
    show_default=True,
    type=int,
    help="Port for the HTTP transports.",
)
@click.option(
    "--base-path",
    default="",
    envvar="MCP_BASE_PATH",
    show_default=True,
    help="Path prefix to serve under, e.g. /crm-mcp. Set this when a reverse proxy or API gateway "
    "forwards the prefix instead of stripping it.",
)
@click.option("--debug", is_flag=True, help="Enable debug logging.")
def main(transport: str, port: int, base_path: str, debug: bool) -> None:
    logging.basicConfig(level=logging.DEBUG if debug else logging.INFO)
    server = build_server()
    logger.info("Starting %s v%s with %s transport", SERVER_NAME, SERVER_VERSION, transport)

    try:
        if transport in ("http", "sse"):
            normalized = normalize_base_path(base_path)
            logger.info(
                "Serving streamable HTTP at %s/mcp, legacy SSE at %s/sse (messages at %s/messages/)",
                normalized,
                normalized,
                normalized,
            )
            if not os.environ.get("MCP_SERVER_API_KEY", ""):
                logger.warning(
                    "MCP_SERVER_API_KEY is not set: every caller that reaches port %s is accepted. "
                    "Set it unless the network or a gateway decides who reaches this server.",
                    port,
                )
            server.run_http(port=port, debug=debug, base_path=base_path)
        else:
            asyncio.run(server.run_stdio())
    except KeyboardInterrupt:
        logger.info("Server shutting down")
    except Exception:
        logger.exception("Server failed")
        sys.exit(1)


def run() -> None:
    """The command: read ``.env`` from the working directory, then start. What the environment
    already holds wins, so a container's own variables are never replaced by a file. The file is
    read before the options are, since the port and the path prefix can come from it."""
    load_dotenv(".env", override=False)
    main()


if __name__ == "__main__":
    run()
