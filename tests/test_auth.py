from starlette.datastructures import Headers

from template_mcp.config import reset_request_credentials, set_request_credentials, setting
from template_mcp.server import _extract_forwarded_credentials, _validate_inbound_api_key


def test_01_forwarded_credentials_override_environment(monkeypatch):
    monkeypatch.setenv("EXAMPLE_SETTING", "from-the-environment")
    assert setting("EXAMPLE_SETTING") == "from-the-environment"

    token = set_request_credentials(
        {
            "EXAMPLE_SETTING": "forwarded",
        }
    )
    try:
        value = setting("EXAMPLE_SETTING")
    finally:
        reset_request_credentials(token)

    assert value == "forwarded"


def test_02_extract_forwarded_credential_headers():
    credentials = _extract_forwarded_credentials(
        Headers(
            {
                "X-NF-Credential-Example-Api-Url": "https://header.example/api",
                "X-NF-Credential-Database-Connection-String": "driver://header-database",
            }
        )
    )

    assert credentials == {
        "EXAMPLE_API_URL": "https://header.example/api",
        "DATABASE_CONNECTION_STRING": "driver://header-database",
    }


def test_03_inbound_api_key_is_optional(monkeypatch):
    monkeypatch.delenv("MCP_SERVER_API_KEY", raising=False)

    assert _validate_inbound_api_key(Headers({})) is None


def test_04_inbound_api_key_rejects_missing_key(monkeypatch):
    monkeypatch.setenv("MCP_SERVER_API_KEY", "expected")
    monkeypatch.setenv("MCP_AUTH_HEADER", "X-MCP-API-Key")

    response = _validate_inbound_api_key(Headers({}))

    assert response is not None
    assert response.status_code == 401


def test_05_inbound_api_key_accepts_bearer_prefix(monkeypatch):
    monkeypatch.setenv("MCP_SERVER_API_KEY", "expected")
    monkeypatch.setenv("MCP_AUTH_HEADER", "Authorization")

    response = _validate_inbound_api_key(Headers({"Authorization": "Bearer expected"}))

    assert response is None


def test_91_a_key_header_that_is_not_plain_text_is_refused_not_an_error(monkeypatch):
    monkeypatch.setenv("MCP_SERVER_API_KEY", "expected")
    monkeypatch.setenv("MCP_AUTH_HEADER", "X-MCP-API-Key")

    response = _validate_inbound_api_key({"X-MCP-API-Key": "kl\u00fc\u010d"})

    assert response is not None and response.status_code == 401
