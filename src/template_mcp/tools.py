"""The tools this server offers: every tool of the modules listed in ``SOURCES``, and the check
Neural Factory calls.

Each module of ``SOURCES`` fronts one system and has three things:

    TOOLS      the tools it offers, as an agent sees them
    HANDLERS   the function behind each tool, by the tool's name
    check()    one cheap call that proves the system still accepts this server's credentials

The template comes with two: ``database`` (rows from a database) and ``http_api`` (a record from
an HTTP API). Keep the one that fits and delete the other, or add a module of your own in the same
shape and list it here.

What Neural Factory passes on to the agent, so write tools for it:

- The description is all the agent has to decide when to call the tool: say what it returns and
  when to use it.
- Each top-level parameter with its type, description, default and whether it is required.
  Nested objects and lists of allowed values are not passed on: keep parameters flat and name the
  allowed values in the description.
- Text results only (results.py). A text longer than 24,000 characters is saved as a file and the
  agent reads its beginning and end, so return pages or summaries of large data.
- A call can arrive twice when a connection breaks mid-call: a tool that changes something must
  be safe to receive twice.

Report every failure by raising ``ToolError`` with its category (errors.py). For a tool that
answers per person, take the person from ``require_caller_email()`` (identity.py).
"""

from collections.abc import Callable
from typing import Any

from mcp.types import Tool

from template_mcp import database, http_api
from template_mcp.config import AppSettings, load_settings
from template_mcp.errors import CONFIGURATION, INVALID_INPUT, ToolError
from template_mcp.results import ToolResult, text

SOURCES = [database, http_api]

SettingsProvider = Callable[[], AppSettings]

# Neural Factory calls this on Test Connection, on Refresh Tools and about once an hour, to learn
# whether the systems behind this server still accept its credentials. It is never offered to
# agents. Keep the name: it is how Neural Factory finds it.
VALIDATE_CREDENTIALS = Tool(
    name="validate_credentials",
    description="Check that the systems behind this server accept its credentials. Takes no arguments.",
    inputSchema={"type": "object", "properties": {}},
    annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
)


def get_tools() -> list[Tool]:
    return [tool for source in SOURCES for tool in source.TOOLS] + [VALIDATE_CREDENTIALS]


async def handle_tool(
    name: str,
    arguments: dict[str, Any] | None = None,
    settings_provider: SettingsProvider = load_settings,
) -> ToolResult:
    settings = settings_provider()
    if name == VALIDATE_CREDENTIALS.name:
        return await _validate_credentials(settings)
    for source in SOURCES:
        if name in source.HANDLERS:
            return await source.HANDLERS[name](settings, arguments or {})

    offered = ", ".join(tool.name for source in SOURCES for tool in source.TOOLS)
    raise ToolError(INVALID_INPUT, f"Unknown tool '{name}'. This server offers: {offered}.")


async def _validate_credentials(settings: AppSettings) -> ToolResult:
    """Ask every system this server is configured for. A system that refuses raises."""
    accepted = [answer for source in SOURCES if (answer := await source.check(settings))]
    if not accepted:
        raise ToolError(
            CONFIGURATION,
            "This server has no settings for the systems behind it. Set what its tools need in the "
            "server's environment, or forward it from the connection in Neural Factory.",
        )
    return text(f"Accepted by {' and '.join(accepted)}.")
