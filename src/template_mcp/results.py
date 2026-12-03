"""What a tool returns: text an agent reads. JSON for records, a Markdown table for rows."""

import json
from typing import Any

from mcp.types import TextContent

ToolResult = list[TextContent]


def text(value: str) -> ToolResult:
    return [TextContent(type="text", text=value)]


def as_json(payload: Any) -> ToolResult:
    return text(json.dumps(payload, indent=2, ensure_ascii=False, default=str))


def markdown_table(rows: list[dict[str, Any]]) -> str:
    """Rows as a table, columns in the order of the first row."""
    columns = list(rows[0].keys())
    lines = [
        f"Returned {len(rows)} rows.",
        "",
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_cell(row.get(column)) for column in columns) + " |")
    return "\n".join(lines)


def _cell(value: Any) -> str:
    return "" if value is None else str(value).replace("|", "\\|").replace("\n", " ")
