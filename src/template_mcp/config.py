import os
from contextvars import ContextVar
from dataclasses import dataclass

_request_credentials: ContextVar[dict[str, str] | None] = ContextVar("request_credentials", default=None)


@dataclass(frozen=True)
class AppSettings:
    """Runtime settings available to tool handlers.

    Add project-specific fields here when your tools need downstream service
    credentials or configuration.
    """

    database_connection_string: str

    @property
    def missing_fields(self) -> list[str]:
        missing = []
        if not self.database_connection_string:
            missing.append("DATABASE_CONNECTION_STRING")
        return missing


def load_settings() -> AppSettings:
    request_credentials = _request_credentials.get() or {}
    return AppSettings(
        database_connection_string=request_credentials.get("DATABASE_CONNECTION_STRING")
        or os.environ.get("DATABASE_CONNECTION_STRING", ""),
    )


def set_request_credentials(credentials: dict[str, str]):
    return _request_credentials.set(credentials)


def reset_request_credentials(token) -> None:
    _request_credentials.reset(token)

