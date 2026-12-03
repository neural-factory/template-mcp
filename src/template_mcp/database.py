"""The database sample: one tool that reads rows, and the query behind it.

Everything for a database is in this file. Fronting a database: rename the tool, write its
description and parameters for an agent, and replace the query. Not fronting one: delete this
file and its tests (README.md, "Keep the sample that fits").

Rules for queries: fixed SQL with bound parameters (``:name``). Never accept SQL from a tool
argument, never format a value into a query, and put the row limit in the SQL (``TOP``,
``LIMIT``) so that the database does not produce what the tool will not return.

The template targets SQL Server (on-premises or Azure SQL) through SQLAlchemy's async engine and
the ``aioodbc`` driver, which needs the Microsoft ODBC Driver for SQL Server on the host or in the
image (the Dockerfile installs it). Any database SQLAlchemy has an async driver for works the same
way: change the dependency in pyproject.toml and the connection string.

``DATABASE_CONNECTION_STRING`` is a SQLAlchemy URL::

    mssql+aioodbc://USER:PASSWORD@SERVER/DATABASE?driver=ODBC+Driver+17+for+SQL+Server&Encrypt=yes

URL-encode a password that contains ``@``, ``:``, ``/``, ``#`` or ``%``
(``urllib.parse.quote_plus``). Give the account read access to exactly what the tools return.
"""

import logging
from typing import Any

from mcp.types import Tool
from sqlalchemy import text as sql
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine

from template_mcp.config import AppSettings
from template_mcp.errors import CONFIGURATION, INVALID_INPUT, SERVICE_ERROR, ToolError
from template_mcp.identity import current_caller
from template_mcp.results import ToolResult, as_json, markdown_table, text

logger = logging.getLogger("template-mcp.database")

# The most rows one call returns. An agent reads every row it is given: a large result costs
# tokens and the platform cuts it short anyway. Narrow the query, or add paging, before raising it.
MAX_ROWS = 200

# ``:user_email`` is the Neural Factory user the agent is acting for (identity.py), NULL when the
# platform sent none. A real query that returns only that person's rows looks like:
#   SELECT TOP (:limit) account_no, balance FROM dbo.accounts WHERE owner_email = :user_email
SAMPLE_QUERY = "SELECT 1 AS sample_value, :user_email AS requested_by"

TOOLS = [
    Tool(
        name="sample_database_lookup",
        description=(
            "Read the sample rows from the database. Use it to check that the server reaches "
            f"its database. Returns at most {MAX_ROWS} rows and says so when there were more."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "response_format": {
                    "type": "string",
                    "description": "How to return the rows: 'markdown' (default) or 'json'.",
                },
            },
        },
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    ),
]


async def sample_database_lookup(settings: AppSettings, arguments: dict[str, Any]) -> ToolResult:
    response_format = arguments.get("response_format") or "markdown"
    if response_format not in ("markdown", "json"):
        raise ToolError(INVALID_INPUT, "response_format must be 'markdown' or 'json'.")

    # One row more than is returned, to know whether there were more.
    rows = await _rows(settings, SAMPLE_QUERY, {"user_email": current_caller().email}, MAX_ROWS + 1)
    truncated = len(rows) > MAX_ROWS
    rows = rows[:MAX_ROWS]

    if response_format == "json":
        return as_json({"count": len(rows), "truncated": truncated, "items": rows})
    if not rows:
        return text("The query returned no rows.")
    table = markdown_table(rows)
    if truncated:
        table += f"\n\nOnly the first {MAX_ROWS} rows are shown; there are more."
    return text(table)


# The function behind each tool of this file, by the tool's name.
HANDLERS = {"sample_database_lookup": sample_database_lookup}


async def check(settings: AppSettings) -> str | None:
    """For ``validate_credentials``: one cheap query that proves the database accepts the
    connection string. Answers with what was asked, or None when no database is configured."""
    if not settings.database_connection_string:
        return None
    await _rows(settings, "SELECT 1", {}, 1)
    return "the database"


async def _rows(settings: AppSettings, query: str, params: dict[str, Any], limit: int) -> list[dict]:
    if not settings.database_connection_string:
        raise ToolError(
            CONFIGURATION,
            "This server has no DATABASE_CONNECTION_STRING. Set it in the server's environment, "
            "or forward it from the connection in Neural Factory.",
        )

    # An engine per call, so that a connection string forwarded with the request is the one used.
    # A server with one fixed connection string and many calls builds its engine once at startup.
    try:
        engine = create_async_engine(settings.database_connection_string)
    except (SQLAlchemyError, ImportError) as exc:
        # A connection string SQLAlchemy cannot read, or a driver that is not installed.
        logger.exception("The database engine could not be created")
        raise ToolError(
            CONFIGURATION, "The database cannot be opened: check DATABASE_CONNECTION_STRING and the installed driver."
        ) from exc
    try:
        async with engine.connect() as connection:
            result = await connection.execute(sql(query), params)
            return [dict(row) for row in result.mappings().fetchmany(limit)]
    except SQLAlchemyError as exc:
        # The driver's own message can name hosts, users and the query: it stays in this server.
        logger.exception("The database query failed")
        raise ToolError(
            SERVICE_ERROR, "The database query failed. Check the connection string, the query and the account's rights."
        ) from exc
    finally:
        await engine.dispose()
