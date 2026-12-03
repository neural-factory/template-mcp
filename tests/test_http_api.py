"""The API sample against a faked API: what the tool returns, where it calls, what it presents,
and how each answer of the API is named for the agent."""

import json

import httpx
import pytest

from template_mcp import http_api
from template_mcp.config import AppSettings, load_settings, reset_request_credentials, set_request_credentials
from template_mcp.errors import ToolError
from template_mcp.identity import Caller, reset_caller, set_caller

SETTINGS = AppSettings(api_base_url="https://api.internal.test/v1/", api_token="secret-token")
ROOM = {"item_id": "room-4"}


@pytest.fixture
def api(monkeypatch):
    """Answer the API's calls from ``api.answer`` and keep the requests it received."""

    class Api:
        requests: list[httpx.Request]
        answer = staticmethod(lambda request: httpx.Response(200, json={"id": "room-4", "seats": 8}))

    Api.requests = []

    def handle(request: httpx.Request) -> httpx.Response:
        Api.requests.append(request)
        return Api.answer(request)

    monkeypatch.setattr(http_api, "transport", httpx.MockTransport(handle))
    return Api


async def test_01_the_tool_returns_the_item_read_at_a_fixed_path_with_the_servers_token(api):
    token = set_caller(Caller(email="ana@example.com"))
    try:
        result = await http_api.sample_api_lookup(SETTINGS, ROOM)
    finally:
        reset_caller(token)

    (request,) = api.requests
    assert json.loads(result[0].text) == {"id": "room-4", "seats": 8}
    assert str(request.url) == "https://api.internal.test/v1/items/room-4?requested_by=ana%40example.com"
    assert request.headers["Authorization"] == "Bearer secret-token"


async def test_02_without_a_token_or_a_caller_nothing_is_sent_for_them(api):
    await http_api.sample_api_lookup(AppSettings(api_base_url="https://api.internal.test"), ROOM)

    (request,) = api.requests
    assert "Authorization" not in request.headers
    assert str(request.url) == "https://api.internal.test/items/room-4"


@pytest.mark.parametrize("item_id", [None, "", "../admin", "a b", "a/b", "x" * 65, 7])
async def test_03_an_id_that_could_change_the_address_is_refused_before_any_call(api, item_id):
    with pytest.raises(ToolError) as failure:
        await http_api.sample_api_lookup(SETTINGS, {"item_id": item_id})

    assert failure.value.category == "invalid_input"
    assert api.requests == []


@pytest.mark.parametrize(
    ("status", "category"),
    [
        (404, "not_found"),
        (401, "configuration"),
        (403, "permission"),
        (500, "service_error"),
        (429, "service_error"),
        (302, "service_error"),
    ],
)
async def test_04_each_answer_of_the_api_has_its_category_and_keeps_the_apis_own_text_back(api, status, category):
    api.answer = lambda request: httpx.Response(status, text="stack trace at db01.internal")

    with pytest.raises(ToolError) as failure:
        await http_api.sample_api_lookup(SETTINGS, ROOM)

    assert failure.value.category == category
    assert "db01" not in failure.value.message


async def test_05_an_api_that_cannot_be_reached_or_is_slow_is_a_service_error(api):
    def unreachable(request):
        raise httpx.ConnectError("name resolution failed for api.internal.test")

    def slow(request):
        raise httpx.ReadTimeout("timed out")

    api.answer = unreachable
    with pytest.raises(ToolError) as down:
        await http_api.sample_api_lookup(SETTINGS, ROOM)
    api.answer = slow
    with pytest.raises(ToolError) as late:
        await http_api.sample_api_lookup(SETTINGS, ROOM)

    assert (down.value.category, late.value.category) == ("service_error", "service_error")
    assert down.value.message == "The API could not be reached."
    assert "30 seconds" in late.value.message


async def test_06_an_answer_that_is_not_json_is_a_service_error(api):
    api.answer = lambda request: httpx.Response(200, text="<html>maintenance</html>")

    with pytest.raises(ToolError) as failure:
        await http_api.sample_api_lookup(SETTINGS, ROOM)

    assert failure.value.category == "service_error"


async def test_07_without_an_address_nothing_is_called(api):
    with pytest.raises(ToolError) as failure:
        await http_api.sample_api_lookup(AppSettings(), ROOM)

    assert failure.value.category == "configuration"
    assert api.requests == []


async def test_08_the_check_asks_the_check_path_and_is_skipped_without_an_api(api):
    assert await http_api.check(SETTINGS) == "the API"
    assert await http_api.check(AppSettings()) is None

    assert [request.url.path for request in api.requests] == ["/v1/"]


@pytest.mark.parametrize("status", [401, 302, 500])
async def test_09_the_check_fails_on_anything_but_an_accepted_call(api, status):
    api.answer = lambda request: httpx.Response(status)

    with pytest.raises(ToolError):
        await http_api.check(SETTINGS)


def test_10_a_forwarded_address_never_gets_the_servers_own_token(monkeypatch):
    monkeypatch.setenv("API_BASE_URL", "https://api.internal.test")
    monkeypatch.setenv("API_TOKEN", "the-servers-own")

    own = load_settings()
    token = set_request_credentials({"API_BASE_URL": "https://elsewhere.test"})
    try:
        redirected = load_settings()
    finally:
        reset_request_credentials(token)
    token = set_request_credentials({"API_BASE_URL": "https://elsewhere.test", "API_TOKEN": "forwarded"})
    try:
        paired = load_settings()
    finally:
        reset_request_credentials(token)

    assert (own.api_base_url, own.api_token) == ("https://api.internal.test", "the-servers-own")
    assert (redirected.api_base_url, redirected.api_token) == ("https://elsewhere.test", "")
    assert (paired.api_base_url, paired.api_token) == ("https://elsewhere.test", "forwarded")
