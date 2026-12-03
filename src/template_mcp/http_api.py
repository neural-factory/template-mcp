"""The API sample: one tool that reads a record from an internal HTTP API, and the call behind it.

Everything for an API is in this file. Fronting an API: rename the tool, write its description
and parameters for an agent, and replace the call. Not fronting one: delete this file and its
tests (README.md, "Keep the sample that fits").

Rules for calls: a fixed path per call. A value that becomes part of the address is checked
first, as ``item_id`` is here. Never take a host or a whole address from a tool argument.

``API_BASE_URL`` is the API's address and ``API_TOKEN`` the token this server presents to it, sent
as ``Authorization: Bearer <token>``. Change ``_headers`` if your API signs in another way (a key
in a header of its own, basic authentication).

What the API answers decides the category of a failure (errors.py), so that the agent can tell a
record that does not exist from a service that is down.
"""

import logging
import re
from typing import Any

import httpx
from mcp.types import Tool

from template_mcp.config import AppSettings
from template_mcp.errors import CONFIGURATION, INVALID_INPUT, NOT_FOUND, PERMISSION, SERVICE_ERROR, ToolError
from template_mcp.identity import current_caller
from template_mcp.results import ToolResult, as_json

logger = logging.getLogger("template-mcp.http_api")

# Seconds to wait for the API. Neural Factory waits minutes for a tool; a person does not.
TIMEOUT = 30.0
# The path ``validate_credentials`` asks to learn whether the API accepts this server's token.
# Point it at something cheap that answers 2xx only with a valid token.
CHECK_PATH = "/"

# Tests set this to answer without a network.
transport: httpx.AsyncBaseTransport | None = None

_ITEM_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")

TOOLS = [
    Tool(
        name="sample_api_lookup",
        description="Read one item from the internal API by its id. Returns the item as JSON.",
        inputSchema={
            "type": "object",
            "properties": {
                "item_id": {
                    "type": "string",
                    "description": "The id of the item: letters, digits, '-' and '_', 64 characters at most.",
                },
            },
            "required": ["item_id"],
        },
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    ),
]


async def sample_api_lookup(settings: AppSettings, arguments: dict[str, Any]) -> ToolResult:
    item_id = arguments.get("item_id")
    # The id becomes part of the address the API is asked at, so it is checked, never trusted.
    if not isinstance(item_id, str) or not _ITEM_ID.fullmatch(item_id):
        raise ToolError(INVALID_INPUT, "item_id is required: letters, digits, '-' and '_', 64 characters at most.")

    # The person the agent is acting for (identity.py), passed on the way this API expects it.
    email = current_caller().email
    response = await _get(settings, f"/items/{item_id}", params={"requested_by": email} if email else None)
    if response.status_code == 404:
        raise ToolError(NOT_FOUND, f"No item with id {item_id}.")
    _raise_for_status(response)
    try:
        return as_json(response.json())
    except ValueError as exc:
        raise ToolError(SERVICE_ERROR, "The API answered with something that is not JSON.") from exc


# The function behind each tool of this file, by the tool's name.
HANDLERS = {"sample_api_lookup": sample_api_lookup}


async def check(settings: AppSettings) -> str | None:
    """For ``validate_credentials``: one cheap call that proves the API accepts this server's
    token. Answers with what was asked, or None when no API is configured."""
    if not settings.api_base_url:
        return None
    _raise_for_status(await _get(settings, CHECK_PATH))
    return "the API"


async def _get(settings: AppSettings, path: str, params: dict[str, str] | None = None) -> httpx.Response:
    if not settings.api_base_url:
        raise ToolError(
            CONFIGURATION,
            "This server has no API_BASE_URL. Set it in the server's environment, "
            "or forward it from the connection in Neural Factory.",
        )
    try:
        async with httpx.AsyncClient(
            base_url=settings.api_base_url.rstrip("/"),
            headers=_headers(settings),
            timeout=TIMEOUT,
            transport=transport,
        ) as client:
            return await client.get(path, params=params)
    except httpx.TimeoutException as exc:
        raise ToolError(SERVICE_ERROR, f"The API did not answer within {TIMEOUT:.0f} seconds.") from exc
    except httpx.HTTPError as exc:
        logger.warning("The API could not be reached: %s", type(exc).__name__)
        raise ToolError(SERVICE_ERROR, "The API could not be reached.") from exc


def _headers(settings: AppSettings) -> dict[str, str]:
    return {"Authorization": f"Bearer {settings.api_token}"} if settings.api_token else {}


def _raise_for_status(response: httpx.Response) -> None:
    """Anything but a 2xx answer as the failure the agent or the administrator should read. The
    API's own error body is not passed on: it may hold internal detail."""
    status = response.status_code
    if 200 <= status < 300:
        return
    logger.warning("The API answered %s to %s %s", status, response.request.method, response.request.url.path)
    if status == 401:
        # This server's own token, not the credential Neural Factory signs in to this server with:
        # ``authentication`` would tell Neural Factory that its own sign-in is refused.
        raise ToolError(CONFIGURATION, "The API refused this server's token. Correct API_TOKEN.")
    if status == 403:
        raise ToolError(PERMISSION, "The API does not allow this server to do that.")
    if status == 404:
        raise ToolError(NOT_FOUND, "The API has nothing at that address.")
    if status < 400:
        # A redirect is not followed: it usually leads to a sign-in page, which is no answer.
        raise ToolError(SERVICE_ERROR, "The API redirected the request. Check API_BASE_URL and the token.")
    raise ToolError(SERVICE_ERROR, f"The API failed with status {status}.", code=str(status))
