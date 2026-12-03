"""Try a running MCP server the way Neural Factory calls it, with the real MCP client.

    python cli.py --url http://localhost:6510/mcp                       # list the tools
    python cli.py --url http://localhost:6510/mcp --tool validate_credentials
    python cli.py --url http://localhost:6510/mcp --tool sample_api_lookup --arguments '{"item_id": "room-4"}'
    python cli.py --url https://gateway/prefix/mcp --bearer "$TOKEN"    # through a gateway that wants a token
    python cli.py --url http://localhost:6510/mcp --api-key "$KEY"      # MCP_SERVER_API_KEY
    python cli.py --url http://localhost:6510/sse                       # legacy SSE transport

The transport follows the address: a path ending in /sse uses SSE, anything else streamable HTTP.
The exit code is 1 when the call failed, so the command can be used in a deployment check.
"""

import argparse
import asyncio
import json
import sys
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


async def _run(url: str, headers: dict[str, str], tool: str, arguments: dict, meta: dict | None) -> bool:
    async with _connect(url, headers) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        listed = await session.list_tools()
        print("Tools:")
        for item in listed.tools:
            print(f"  {item.name}: {item.description}")
        if not tool:
            return True

        result = await session.call_tool(tool, arguments, meta=meta)
        print(f"\n{tool}: {'FAILED' if result.isError else 'ok'}")
        for item in result.content:
            try:
                print(json.dumps(json.loads(item.text), indent=2, ensure_ascii=False))
            except json.JSONDecodeError:
                print(item.text)
        return not result.isError


def main() -> None:
    parser = argparse.ArgumentParser(description="Try a running MCP server the way Neural Factory calls it.")
    parser.add_argument(
        "--url", default="http://localhost:6510/mcp", help="The server's address (/mcp, or legacy /sse)."
    )
    parser.add_argument("--bearer", default="", help="A token sent as 'Authorization: Bearer <token>'.")
    parser.add_argument("--api-key", default="", help="The server's MCP_SERVER_API_KEY.")
    parser.add_argument("--api-key-header", default="X-MCP-API-Key", help="The header of the key (MCP_AUTH_HEADER).")
    parser.add_argument(
        "--forward",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="A value forwarded to the server, as Neural Factory sends 'Values forwarded to the server'. Repeatable.",
    )
    parser.add_argument(
        "--user-email",
        default="",
        help="The person the call is for, as Neural Factory sends it with 'Send user email to server' on.",
    )
    parser.add_argument("--tool", default="", help="The tool to call. Without it the tools are only listed.")
    parser.add_argument("--arguments", default="{}", help="The tool's arguments, as a JSON object.")
    args = parser.parse_args()

    headers = {}
    if args.bearer:
        headers["Authorization"] = f"Bearer {args.bearer}"
    if args.api_key:
        headers[args.api_key_header] = args.api_key
    for pair in args.forward:
        name, _, value = pair.partition("=")
        # Neural Factory writes every character that is not a letter or a digit as a hyphen.
        headers["X-NF-Credential-" + "".join(c if c.isalnum() else "-" for c in name)] = value
    meta = {"neuralfactory.ai/user_email": args.user_email} if args.user_email else None

    try:
        arguments = json.loads(args.arguments)
    except json.JSONDecodeError as failure:
        parser.error(f"--arguments is not JSON: {failure}")
    try:
        ok = asyncio.run(_run(args.url, headers, args.tool, arguments, meta))
    except Exception as failure:
        # The MCP client wraps what went wrong in groups: show the cause, not the wrapping.
        while getattr(failure, "exceptions", None):
            failure = failure.exceptions[0]
        print(f"Could not talk to the server at {args.url}: {failure}")
        sys.exit(1)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
