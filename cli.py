"""Smoke test a running custom MCP server."""

import argparse
import asyncio
import json

from mcp.client.session import ClientSession
from mcp.client.sse import sse_client


async def _run(url: str, tool: str, arguments: dict) -> None:
    async with sse_client(url) as streams, ClientSession(*streams) as session:
        await session.initialize()
        tools = await session.list_tools()
        tool_names = [item.name for item in tools.tools]
        print(f"Discovered tools: {', '.join(tool_names)}")

        result = await session.call_tool(tool, arguments)
        for item in result.content:
            try:
                print(json.dumps(json.loads(item.text), indent=2, ensure_ascii=False))
            except json.JSONDecodeError:
                print(item.text)


def main() -> None:
    parser = argparse.ArgumentParser(description="Smoke test a running custom MCP server.")
    parser.add_argument("--url", default="http://localhost:6510/sse", help="MCP SSE URL.")
    parser.add_argument("--tool", default="sample_database_lookup", help="Tool name to call.")
    parser.add_argument(
        "--arguments",
        default='{"response_format": "json"}',
        help="JSON object with tool arguments.",
    )
    args = parser.parse_args()

    asyncio.run(_run(args.url, args.tool, json.loads(args.arguments)))


if __name__ == "__main__":
    main()

