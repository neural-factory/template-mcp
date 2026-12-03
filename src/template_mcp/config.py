"""The settings tool code reads.

Each setting comes from the request first and the environment second:

- a value forwarded by Neural Factory for this request (the connection's "Values forwarded to the
  server"), which arrives as an ``X-NF-Credential-<NAME>`` header and is read by server.py;
- otherwise the server's own environment (``.env``, loaded at startup).

To add a setting: a field in ``AppSettings``, a line in ``load_settings``, and its explanation in
.env.example.

An address and the credential presented at it travel together. When a request forwards the
address of a system, the credential for it is taken from that request too, never from the
environment: otherwise whoever can set the address would be sent this server's own credential.
``load_settings`` shows it for the API; keep the rule for every address you add.
"""

import os
from contextvars import ContextVar
from dataclasses import dataclass

_request_credentials: ContextVar[dict[str, str] | None] = ContextVar("request_credentials", default=None)


@dataclass(frozen=True)
class AppSettings:
    """What the tools need to reach the systems behind this server. A tool checks only the
    settings it uses, so a server that fronts a database alone needs no API settings."""

    database_connection_string: str = ""
    api_base_url: str = ""
    api_token: str = ""


def load_settings() -> AppSettings:
    return AppSettings(
        database_connection_string=setting("DATABASE_CONNECTION_STRING"),
        api_base_url=setting("API_BASE_URL"),
        api_token=forwarded("API_TOKEN") if forwarded("API_BASE_URL") else setting("API_TOKEN"),
    )


def setting(name: str) -> str:
    """One setting by its name: the value forwarded with this request, else the environment's."""
    return forwarded(name) or os.environ.get(name, "")


def forwarded(name: str) -> str:
    """The value forwarded with this request under that name, or an empty text."""
    return (_request_credentials.get() or {}).get(name, "")


def set_request_credentials(credentials: dict[str, str]):
    return _request_credentials.set(credentials)


def reset_request_credentials(token) -> None:
    _request_credentials.reset(token)
