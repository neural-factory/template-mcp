import asyncio
import logging
import os
import secrets
import sys
from collections.abc import Awaitable, Callable
from typing import Any

import click
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool
from starlette.responses import PlainTextResponse

from custom_mcp_template import tools
from custom_mcp_template.config import reset_request_credentials, set_request_credentials

SERVER_NAME = "Custom MCP Template"
SERVER_VERSION = "0.1.0"
DEFAULT_PORT = 8080
FORWARDED_CREDENTIAL_PREFIX = "x-nf-credential-"

logger = logging.getLogger("custom-mcp-template")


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

        @self.app.call_tool()
        async def call_tool(name: str, arguments: dict[str, Any] | None) -> list[TextContent]:
            return await tool_handler(name, arguments)

    async def run_stdio(self) -> None:
        async with stdio_server() as streams:
            await self.app.run(streams[0], streams[1], self.app.create_initialization_options())

    def run_sse(self, port: int, debug: bool) -> None:
        try:
            import uvicorn
            from mcp.server.sse import SseServerTransport
            from starlette.applications import Starlette
            from starlette.routing import Mount, Route
        except ImportError as exc:
            raise RuntimeError("SSE transport requires the 'sse' optional dependencies.") from exc

        sse = SseServerTransport("/messages/")

        async def health(_request):
            return PlainTextResponse("ok\n")

        mcp_app = self.app

        class SseEndpoint:
            async def __call__(self, scope, receive, send):
                async with sse.connect_sse(scope, receive, send) as streams:
                    await mcp_app.run(streams[0], streams[1], mcp_app.create_initialization_options())

        starlette_app = Starlette(
            debug=debug,
            routes=[
                Route("/health", endpoint=health),
                Route("/sse", endpoint=SseEndpoint()),
                Mount("/messages/", app=sse.handle_post_message),
            ],
        )

        @starlette_app.middleware("http")
        async def authenticate_and_capture_credentials(request, call_next):
            if request.url.path != "/health":
                auth_error = _validate_inbound_api_key(request.headers)
                if auth_error:
                    return auth_error

            token = set_request_credentials(_extract_forwarded_credentials(request.headers))
            try:
                return await call_next(request)
            finally:
                reset_request_credentials(token)

        uvicorn.run(starlette_app, host="0.0.0.0", port=port, log_level="debug" if debug else "info")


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
    provided = headers.get(header_name, "")
    if secrets.compare_digest(provided, expected_key) or secrets.compare_digest(provided, f"Bearer {expected_key}"):
        return None

    return PlainTextResponse("Unauthorized MCP request\n", status_code=401)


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
@click.option("--transport", type=click.Choice(["stdio", "sse"]), default="stdio", help="MCP transport to use.")
@click.option(
    "--port",
    default=DEFAULT_PORT,
    envvar="PORT",
    show_default=True,
    type=int,
    help="Port for SSE transport.",
)
@click.option("--debug", is_flag=True, help="Enable debug logging.")
def main(transport: str, port: int, debug: bool) -> int:
    logging.basicConfig(level=logging.DEBUG if debug else logging.INFO)
    server = build_server()
    logger.info("Starting %s v%s with %s transport", SERVER_NAME, SERVER_VERSION, transport)

    try:
        if transport == "sse":
            server.run_sse(port=port, debug=debug)
        else:
            asyncio.run(server.run_stdio())
    except KeyboardInterrupt:
        logger.info("Server shutting down")
        return 0
    except Exception:
        logger.exception("Server failed")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())

