"""Tool definitions and business logic.

This is the main file clients are expected to edit.

To create a real custom MCP server:
1. Rename `sample_database_lookup` to a service-specific tool name if needed.
2. Replace the fixed query in client.py with the client's real database query.
3. Keep response payloads small and agent-friendly.

``current_caller()`` returns the Neural Factory user the agent is acting for when
the connection sends it. Pass its ``email`` into queries that must only return that
user's data, and refuse the call when such a tool receives no caller.
"""

import json
from collections.abc import Callable
from typing import Any

from mcp.types import TextContent, Tool

from template_mcp import client
from template_mcp.config import AppSettings, load_settings
from template_mcp.identity import current_caller

ToolResult = list[TextContent]
SettingsProvider = Callable[[], AppSettings]


def get_tools() -> list[Tool]:
    return [
        Tool(
            name="sample_database_lookup",
            description="Run the template database lookup using the configured connection string.",
            inputSchema={
                "type": "object",
                "properties": {
                    "response_format": {
                        "type": "string",
                        "description": "Output format: 'markdown' or 'json'.",
                        "enum": ["markdown", "json"],
                    },
                },
            },
            annotations={
                "readOnlyHint": True,
                "destructiveHint": False,
                "idempotentHint": True,
                "openWorldHint": False,
            },
        ),
    ]


async def handle_tool(
    name: str,
    arguments: dict[str, Any] | None = None,
    settings_provider: SettingsProvider = load_settings,
) -> ToolResult:
    arguments = arguments or {}
    settings = settings_provider()

    missing_fields = settings.missing_fields
    if missing_fields:
        return _text(
            "Error: Missing required environment variables: "
            f"{', '.join(missing_fields)}. Set them in the environment before starting the server."
        )

    if name == "sample_database_lookup":
        return await _sample_database_lookup(settings, arguments)

    return _text("Error: Unknown tool. Available tool is sample_database_lookup.")


async def _sample_database_lookup(settings: AppSettings, arguments: dict[str, Any]) -> ToolResult:
    response_format = _response_format(arguments)

    try:
        rows = await client.fetch_sample_data(settings, user_email=current_caller().email)
    except RuntimeError as exc:
        return _text(f"Error: {exc}")

    payload = {"count": len(rows), "items": rows}
    if response_format == "json":
        return _json(payload)

    if not rows:
        return _text("Query returned no rows.")

    return _text(_markdown_table(rows))


def _response_format(arguments: dict[str, Any]) -> str:
    response_format = arguments.get("response_format", "markdown")
    if response_format not in {"markdown", "json"}:
        return "markdown"
    return response_format


def _json(payload: dict[str, Any]) -> ToolResult:
    return _text(json.dumps(payload, indent=2, ensure_ascii=False, default=str))


def _markdown_table(rows: list[dict[str, Any]]) -> str:
    columns = list(rows[0].keys())
    lines = [
        f"Returned {len(rows)} rows.",
        "",
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]

    for row in rows:
        values = [str(row.get(column, "")) for column in columns]
        lines.append("| " + " | ".join(values) + " |")

    return "\n".join(lines)


def _text(text: str) -> ToolResult:
    return [TextContent(type="text", text=text)]
