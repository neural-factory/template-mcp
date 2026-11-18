# Implementing A Custom MCP Server

This guide explains how to turn this template into a client-specific MCP server.

The goal is simple: keep MCP transport, authentication, Docker, and testing plumbing stable, and focus implementation work in `client.py`.

## 1. Initialize The Project

Run the lightweight initializer after cloning:

```bash
python scripts/init_template.py \
  --project-name crm-mcp \
  --server-name "CRM MCP" \
  --tool-name crm_lookup_customer
```

This replaces the template names and renames the Python package folder. It gives us the useful part of Cookiecutter without adding a templating dependency.

You can also rename manually by updating:

- `pyproject.toml`
- package folder under `src/`
- imports in `server.py`, `tools.py`, and tests
- Docker image name in deployment docs

Use clear names such as:

```text
bank-branch-locator-mcp
core-banking-mcp
claims-status-mcp
```

For Python imports, use underscores:

```text
bank_branch_locator_mcp
core_banking_mcp
claims_status_mcp
```

## 2. Keep One Tool

Edit `src/<your_package>/tools.py`.

The template intentionally has one tool:

```text
sample_database_lookup
```

This is enough for most first client implementations: connect to a database with a connection string, run one known query in code, and return data. Rename it to the business action it performs, for example `crm_lookup_customer`.

## 3. Implement The Downstream Client

Edit `src/<your_package>/client.py`.

The template uses SQLAlchemy's async engine so database calls do not block the MCP server event loop.

Clients should add the async database driver their database requires, then replace `SAMPLE_QUERY` in `client.py` with one real query. The tool should not accept arbitrary SQL from the model.

## 4. Add Downstream Configuration

Edit `src/<your_package>/config.py`.

The default configuration is:

```text
DATABASE_CONNECTION_STRING=<client-database-connection-string>
```

Load database credentials from forwarded request credentials first, with environment fallback:

```python
request_credentials = _request_credentials.get() or {}
connection_string = request_credentials.get("DATABASE_CONNECTION_STRING") or os.environ.get(
    "DATABASE_CONNECTION_STRING", ""
)
```

This allows two deployment models:

- Credentials live on the VM where the MCP runs.
- Credentials are configured in Neural Factory and forwarded per request.

Sanitize errors before returning them to the model. Do not expose secrets, access tokens, stack traces, raw driver errors, or full connection strings.

## 5. Preserve Authentication Plumbing

The server already supports:

- `MCP_SERVER_API_KEY` for protecting the MCP server.
- `MCP_AUTH_HEADER` for choosing the inbound auth header.
- `X-NF-Credential-*` headers for forwarded downstream credentials.

You usually do not need to change `server.py`.

### Per-user data

When a tool must answer for the user the agent is acting for, read
`template_mcp.identity.current_caller().email` and bind it as a parameter of the fixed
query (`WHERE owner_email = :user_email`). Neural Factory sends it only when
**Send user email to server** is enabled on the connection; refuse the call when it is
missing rather than returning everyone's data.

## 6. Test With Mocked Data First

Tests should prove the tool contract without live credentials:

```bash
pytest tests -q
ruff check .
```

Good tests cover:

- Tool discovery.
- Happy-path tool output.
- Database call success/failure.
- Auth and credential forwarding behavior if changed.

Live downstream tests can be added later, but they should be opt-in and skipped by default.

## 7. Run Locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
PORT=6510 template-mcp --transport http
```

Smoke test:

```bash
python cli.py --url http://localhost:6510/mcp
```

Call a specific tool:

```bash
python cli.py \
  --url http://localhost:6510/mcp \
  --tool sample_database_lookup \
  --arguments '{"response_format": "json"}'
```

## 8. Run In Docker

```bash
docker build -t template-mcp .
docker run --rm --env-file .env -e PORT=6510 -p 6510:6510 template-mcp
```

Use a port that is opened by the client network team.

Serve MCP over **streamable HTTP in stateless mode with JSON responses** (`/mcp`, the default here). Each
call is an ordinary `POST` with a complete response, which is the only shape that reliably passes through
API gateways: they buffer responses, enforce per-request timeouts, and spread requests across replicas, all
of which break the long-lived stream the SSE transport depends on. When the server sits behind a gateway or
a proxy that forwards a path prefix, set `MCP_BASE_PATH` to that prefix and publish `POST <prefix>/mcp`
plus `GET <prefix>/health`.

## 9. Connect From Neural Factory

Use:

```text
Transport: Streamable HTTP
URL: http://<server-ip>:<port>/mcp   (or the gateway route: https://<gateway>/<prefix>/mcp)
```

If `MCP_SERVER_API_KEY` is configured:

```text
Authentication Type: API Key
Header Name: X-MCP-API-Key
Prefix: empty
API Key: same value as MCP_SERVER_API_KEY
```

Add `DATABASE_CONNECTION_STRING` under **Values forwarded to the server** (Advanced, on the sign-in step) only when the MCP server should receive the database connection string from Neural Factory. Otherwise store it in the MCP server `.env`.

## 10. Keep The Template Simple

Do not add extra tools, frameworks, queues, or complex abstractions unless the real service requires them.

Most client MCP servers should stay close to this shape:

```text
server.py   reusable MCP/auth transport
config.py   database connection string and forwarded credentials
tools.py    one MCP tool schema and response formatting
client.py   database driver/query implementation
tests/      mocked contract tests
```

