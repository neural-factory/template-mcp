"""Smoke test a running custom MCP server with the real MCP client.

    python cli.py --url http://localhost:6510/mcp
    python cli.py --url https://gateway/prefix/mcp --bearer "$TOKEN"   # through an OAuth-protected gateway
    python cli.py --url http://localhost:6510/sse                       # legacy SSE transport

The transport is chosen from the URL: a path ending in /sse uses SSE, anything else streamable HTTP.
"""

import argparse
import asyncio
import json
from contextlib import asynccontextmanager

from mcp.client.session import ClientSession
from mcp.client.sse import sse_client
from mcp.client.streamable_http import streamablehttp_client


@asynccontextmanager
async def _connect(url: str, headers: dict[str, str]):
    if url.rstrip("/").endswith("/sse"):
        async with sse_client(url, headers=headers) as (read, write):
            yield read, write
    else:
        async with streamablehttp_client(url, headers=headers) as (read, write, _):
            yield read, write


async def _run(url: str, headers: dict[str, str], tool: str, arguments: dict, meta: dict | None) -> None:
    async with _connect(url, headers) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()
        tool_names = [item.name for item in tools.tools]
        print(f"Discovered tools: {', '.join(tool_names)}")

        result = await session.call_tool(tool, arguments, meta=meta)
        for item in result.content:
            try:
                print(json.dumps(json.loads(item.text), indent=2, ensure_ascii=False))
            except json.JSONDecodeError:
                print(item.text)


def _caller_meta(email: str) -> dict | None:
    return {"neuralfactory.ai/user_email": email} if email else None


def main() -> None:
    parser = argparse.ArgumentParser(description="Smoke test a running custom MCP server.")
    parser.add_argument("--url", default="http://localhost:6510/mcp", help="MCP endpoint URL (/mcp or legacy /sse).")
    parser.add_argument("--bearer", default="", help="Value for 'Authorization: Bearer <token>' (e.g. gateway OAuth).")
    parser.add_argument("--api-key", default="", help="Value for the X-MCP-API-Key header (MCP_SERVER_API_KEY).")
    parser.add_argument(
        "--user-email",
        default="",
        help="Send this as the calling user in the tool call's _meta, as Neural Factory does when "
        "'Send user email to server' is enabled on the connection.",
    )
    parser.add_argument("--tool", default="sample_database_lookup", help="Tool name to call.")
    parser.add_argument(
        "--arguments",
        default='{"response_format": "json"}',
        help="JSON object with tool arguments.",
    )
    args = parser.parse_args()

    headers = {}
    if args.bearer:
        headers["Authorization"] = f"Bearer {args.bearer}"
    if args.api_key:
        headers["X-MCP-API-Key"] = args.api_key

    asyncio.run(_run(args.url, headers, args.tool, json.loads(args.arguments), _caller_meta(args.user_email)))


if __name__ == "__main__":
    main()
