"""The user a Neural Factory agent is acting for, as received on each tool call.

When the connection in Neural Factory has "Send user email to server" enabled, every
``tools/call`` carries the caller in the request's ``_meta``::

    "_meta": {
        "neuralfactory.ai/user_email": "ana@example.com",
        "neuralfactory.ai/user_id": "6f1c..."
    }

The server records it for the duration of the call; tool code reads it with
:func:`current_caller`. Use it to scope what a tool returns to that user, for
example as a bound parameter of a fixed query (never by formatting it into SQL).

The value is asserted by Neural Factory. The server knows the platform
authenticated itself (network, API key or a gateway's OAuth token); it does not
know the user did. Treat it as the platform's statement of who is asking.
"""

from collections.abc import Mapping
from contextvars import ContextVar, Token
from dataclasses import dataclass
from typing import Any

from template_mcp.errors import CONFIGURATION, ToolError

USER_EMAIL_META_KEY = "neuralfactory.ai/user_email"
USER_ID_META_KEY = "neuralfactory.ai/user_id"


@dataclass(frozen=True)
class Caller:
    email: str | None = None
    user_id: str | None = None


_NO_CALLER = Caller()
_caller: ContextVar[Caller | None] = ContextVar("caller", default=None)


def current_caller() -> Caller:
    """The caller of the tool call being handled; empty when the platform sent none."""
    return _caller.get() or _NO_CALLER


def require_caller_email() -> str:
    """The caller's email, for a tool that answers per person. Without one the call is refused:
    such a tool must never fall back to everyone's data."""
    email = current_caller().email
    if not email:
        raise ToolError(
            CONFIGURATION,
            "This tool answers for one person and received none. An administrator turns on "
            "'Send user email to server' on the connection in Neural Factory.",
        )
    return email


def caller_from_meta(meta: Any) -> Caller:
    """Read the caller from a request's ``_meta`` (the SDK's model, a mapping, or None)."""
    if meta is None:
        return Caller()
    values = meta if isinstance(meta, Mapping) else meta.model_dump()
    return Caller(email=_clean(values.get(USER_EMAIL_META_KEY)), user_id=_clean(values.get(USER_ID_META_KEY)))


def set_caller(caller: Caller) -> Token:
    return _caller.set(caller)


def reset_caller(token: Token) -> None:
    _caller.reset(token)


def _clean(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None
