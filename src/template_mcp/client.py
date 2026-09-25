"""Database access for the template tool.

This is the main file you edit. Replace SAMPLE_QUERY with one real query and
point DATABASE_CONNECTION_STRING at your SQL Server database.

This template targets on-prem / Azure SQL Server using SQLAlchemy's async
engine with the ``aioodbc`` driver (which uses ``pyodbc`` underneath). The
host or Docker image must have the Microsoft ODBC Driver for SQL Server
installed (see the Dockerfile).

Connection string form (no manual odbc_connect encoding needed)::

    mssql+aioodbc://USER:PASSWORD@SERVER/DATABASE?driver=ODBC+Driver+17+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes

If the password contains characters like ``@``, ``:`` or ``/``, URL-encode it
(``urllib.parse.quote_plus``) before putting it in the connection string.
"""

from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine

from template_mcp.config import AppSettings

# Bound parameters, never string formatting. ``:user_email`` is the Neural Factory user
# the agent is acting for (see identity.py); it is NULL when the platform sent none.
# A real per-user query looks like:
#   SELECT account_no, balance FROM dbo.accounts WHERE owner_email = :user_email
SAMPLE_QUERY = "SELECT 1 AS sample_value, :user_email AS requested_by"


async def fetch_sample_data(settings: AppSettings, user_email: str | None = None) -> list[dict[str, Any]]:
    """Run the template database query.

    Keep the query inside this function. Do not accept raw SQL from tool
    arguments.

    Note: this builds and disposes an engine per call so a per-request
    connection string (forwarded from Neural Factory) is honored. For a
    real high-traffic server, build one engine at startup and reuse it.
    """
    if not settings.database_connection_string:
        raise RuntimeError("Database connection string is not configured.")

    engine = create_async_engine(settings.database_connection_string)
    try:
        async with engine.connect() as connection:
            result = await connection.execute(text(SAMPLE_QUERY), {"user_email": user_email})
            rows = result.mappings().fetchall()
            return [dict(row) for row in rows]
    except SQLAlchemyError as exc:
        raise RuntimeError(_database_error_message(exc)) from exc
    finally:
        await engine.dispose()


def _database_error_message(_exc: SQLAlchemyError) -> str:
    return "Database query failed. Check the connection string, query, and database permissions."
