"""How a tool reports that it could not do its work.

Raise :class:`ToolError` from tool code. The server answers the call as failed (the MCP result
carries ``isError``) with one text block holding::

    {"error": {"category": "<category>", "message": "<text>", "code": null}}

Neural Factory reads the category: the agent is told what kind of failure it was and can correct
its call or tell the person, and the step shows as failed in the run's trace.

Choose the category by what went wrong:

    invalid_input    the call was wrong: a missing or malformed argument
    not_found        what was asked for does not exist
    permission       the caller is known but may not do this
    service_error    anything else: the database or service behind this server failed or timed out
    configuration    this server lacks something it needs, such as a connection string
    authentication   the credential Neural Factory presented to this server is refused

Use ``authentication`` only for a refused credential. Neural Factory takes it as the end of that
account: no run uses the connection again until an administrator corrects its credentials. For a
person who is known but not allowed, use ``permission``.

Keep messages free of secrets, connection strings, stack traces and raw driver errors.
"""

import json

INVALID_INPUT = "invalid_input"
NOT_FOUND = "not_found"
PERMISSION = "permission"
SERVICE_ERROR = "service_error"
CONFIGURATION = "configuration"
AUTHENTICATION = "authentication"

CATEGORIES = frozenset({INVALID_INPUT, NOT_FOUND, PERMISSION, SERVICE_ERROR, CONFIGURATION, AUTHENTICATION})


class ToolError(Exception):
    """A tool call that did not succeed, with the kind of failure and a message for the agent."""

    def __init__(self, category: str, message: str, code: str | None = None):
        if category not in CATEGORIES:
            raise ValueError(f"Unknown error category: {category}")
        super().__init__(message)
        self.category = category
        self.message = message
        self.code = code

    def as_text(self) -> str:
        """The one text block Neural Factory reads the failure from."""
        return json.dumps(
            {"error": {"category": self.category, "message": self.message, "code": self.code}},
            ensure_ascii=False,
        )
