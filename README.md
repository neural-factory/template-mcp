# Custom MCP Server Template

This repository is a minimal template for building a custom MCP server that can be connected to Neural Factory.

It includes:

- Streamable HTTP (`/mcp`), legacy SSE (`/sse`) and stdio MCP transports.
- A public `/health` endpoint.
- Optional API-key protection for Neural Factory -> MCP server traffic.
- Optional credential forwarding from Neural Factory to the MCP server.
- Docker packaging.
- A root `cli.py` smoke test client and a `check-mcp.sh` curl-only smoke test.
- One `sample_database_lookup` tool.
- Focused tests for database query behavior and authentication plumbing.

## What You Usually Edit

You usually only need to edit these files:

- `src/template_mcp/client.py` — adapt database access for your database.
- `src/template_mcp/tools.py` — rename or adjust the single tool schema if needed.
- `src/template_mcp/config.py` — add database-specific settings if needed.
- `.env.example` — document the runtime settings you require.
- `pyproject.toml` — rename the package and CLI command.
- `README.md` — replace these template instructions with your deployment notes.

You can leave the reusable server/auth/Docker plumbing unchanged.

## Included Tool

The template exposes one tool:

```text
sample_database_lookup
```

It reads `DATABASE_CONNECTION_STRING`, calls `fetch_sample_data()` in `client.py`, and returns rows as JSON or Markdown. Replace the query in `client.py` with your real database query.

Keep one tool unless you have a clear second use case. Rename it to the business action it performs, for example `crm_lookup_customer` or `core_banking_get_accounts`.

## Database Connection (SQL Server)

This template connects to SQL Server (on-prem or Azure SQL) using SQLAlchemy's async engine with the `aioodbc` driver. `aioodbc` uses `pyodbc` underneath, so the host or Docker image must also have the **Microsoft ODBC Driver for SQL Server** installed. The provided `Dockerfile` installs `ODBC Driver 17`.

Set `DATABASE_CONNECTION_STRING` to a SQLAlchemy URL:

```text
mssql+aioodbc://USER:PASSWORD@SERVER/DATABASE?driver=ODBC+Driver+17+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes
```

Notes:

- Match `driver=` to the version installed on the host (e.g. `ODBC Driver 17 for SQL Server`).
- `Encrypt=yes` is recommended; `TrustServerCertificate=yes` is common on-prem when the server uses a self-signed certificate.
- If the password contains special characters (`@ : / # %`), URL-encode it before putting it in the string.
- The sample query (`SELECT 1`) will fail until the ODBC driver is installed and the connection string is valid.

## Initialize A New Project

Clone the template, then run the initializer **inside the clone**. It edits files in place and renames the `src/` package directory; it does not generate a new folder. Run it once, before you start implementing.

```bash
git clone <template-repo-url> crm-mcp
cd crm-mcp
python scripts/init_template.py \
  --project-name crm-mcp \
  --server-name "CRM MCP" \
  --tool-name crm_lookup_customer
```

This updates package names, CLI names, docs, and the tool name in place. It is intentionally simpler than Cookiecutter: no extra dependency, no generated hidden state, and easy to review in git.

Then implement the real logic in:

```text
src/<your_package>/client.py
src/<your_package>/tools.py
src/<your_package>/config.py
```

## Configuration

Create `.env` from the template:

```bash
cp .env.example .env
```

Default variables:

```text
MCP_SERVER_API_KEY=
MCP_AUTH_HEADER=X-MCP-API-Key
DATABASE_CONNECTION_STRING=mssql+aioodbc://USER:PASSWORD@SERVER/DATABASE?driver=ODBC+Driver+17+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes
```

## Transports

The container serves two MCP transports on the same port:

| Path | Transport | Use |
|---|---|---|
| `/mcp` | Streamable HTTP, stateless, JSON responses | **Recommended.** Every call is a single `POST` with a complete JSON response. Works through API gateways and reverse proxies that buffer responses, enforce request timeouts, or load-balance across replicas. Nothing needs to stream and no session header needs forwarding. |
| `/sse` (+ `/messages/`) | SSE (legacy) | Direct connections only. Requires a proxy that streams responses without buffering and routes `/messages/` POSTs to the same instance. Kept for existing deployments. |

Both are protected by the same inbound authentication (see below). `GET /mcp` returns `405` on purpose: this
server never initiates messages, so it offers no server-to-client stream.

When publishing the server through an API gateway, expose `POST <prefix>/mcp` and `GET <prefix>/health`. The
`/sse` and `/messages/` paths do not need to be published.

### Serve Under A Path Prefix (Reverse Proxy / API Gateway)

When a proxy routes a path prefix to the server **without stripping it** (the default for an OpenShift Route
and for most API gateways), set `MCP_BASE_PATH` so the server serves that prefix itself:

```bash
docker run --rm --env-file .env -e MCP_BASE_PATH=/crm-mcp -p 8080:8080 template-mcp
```

The server then serves `/crm-mcp/mcp`, `/crm-mcp/health`, `/crm-mcp/sse` and `/crm-mcp/messages/`. The
alternative is to strip the prefix at the proxy and leave `MCP_BASE_PATH` empty. Use one approach, never both.

## Authentication Model

There are two separate authentication layers.

### Layer 1: Neural Factory To MCP Server

If `MCP_SERVER_API_KEY` is empty, the MCP server accepts requests without an API key. This is common when private networking and firewall rules already protect the server, or when an API gateway in front of it validates an OAuth2 token before forwarding the request (the gateway then holds the credentials, not this server).

Warning: when the API key is empty, any caller that can reach this server can also override `DATABASE_CONNECTION_STRING` through a forwarded `X-NF-Credential-*` header. If you forward credentials from Neural Factory, set `MCP_SERVER_API_KEY` as well.

If `MCP_SERVER_API_KEY` is set, configure Neural Factory:

```text
Authentication Type: API Key
Header Name: X-MCP-API-Key
Prefix: leave empty
API Key: <shared-access-key>
```

### Layer 2: MCP Server To Downstream Service

Database credentials can be:

- Stored on the MCP server in `.env`.
- Stored in Neural Factory under **Values forwarded to the server** (Advanced, on the connection's sign-in step) and forwarded as `X-NF-Credential-*` headers. Only these values are forwarded: the key or token Neural Factory signs in with is sent as that sign-in alone.

For example, a forwarded value named `DATABASE_CONNECTION_STRING` is forwarded as:

```text
X-NF-Credential-DATABASE-CONNECTION-STRING
```

The server prefers forwarded credentials for the current request and falls back to `.env`.

## User Identity From Neural Factory

When the connection in Neural Factory has **Send user email to server** enabled, every tool
call carries the user the agent is acting for in the MCP request metadata (`_meta`):

```json
"_meta": {
  "neuralfactory.ai/user_email": "ana.petrovic@bank.rs",
  "neuralfactory.ai/user_id": "6f1c..."
}
```

The server records it for the duration of the call (`identity.py`), and tool code reads it:

```python
from template_mcp.identity import current_caller

email = current_caller().email   # None when the platform sent no caller
```

Use it to return only that user's data, always as a **bound parameter** of a fixed query,
never formatted into SQL. The template's sample query binds it as `:user_email`:

```python
SAMPLE_QUERY = "SELECT account_no, balance FROM dbo.accounts WHERE owner_email = :user_email"
rows = await client.fetch_sample_data(settings, user_email=current_caller().email)
```

A tool that must only answer per user should refuse the call when `current_caller().email`
is `None`, with an error that tells the administrator to enable the switch on the connection.

The value is asserted by Neural Factory. The server knows the platform authenticated itself
(network, API key, or a gateway's OAuth token), not that the user did. It is right for
scoping and audit; per-user authorization needs the bank's identity provider.

Every tool call also writes one JSON line to the `template-mcp.audit` logger: tool, user
email and id, arguments, status, duration. Route it to the client's log collection.

Test locally the way the platform calls it:

```bash
python cli.py --url http://localhost:6510/mcp --user-email ana.petrovic@bank.rs
```

## Run As A Python Package

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

Before you start the server, make sure your environment variables are set. The command below does not read `.env` automatically, so export it first:

```bash
set -a && . ./.env && set +a
PORT=6510 template-mcp --transport http
```

In another terminal:

```bash
python cli.py --url http://localhost:6510/mcp
```

### Run In The Background

Use `nohup` so the process keeps running after you close the terminal, and send the logs to a file:

```bash
set -a && . ./.env && set +a
nohup env PORT=6510 template-mcp --transport http > mcp.log 2>&1 &
```

Stop it later with `pkill -f template-mcp` (or `kill <pid>`).

## Run With Docker

```bash
docker build -t template-mcp .
docker run --rm --env-file .env -e PORT=6510 -p 6510:6510 template-mcp
```

### Build Behind A Corporate Proxy

On locked-down servers the Docker build cannot reach the internet directly and must go through a proxy. If a plain `docker build` fails at `pip install` with `Temporary failure in name resolution` or `Cannot connect to proxy`, pass your proxy settings as build arguments.

First confirm your proxy variables are set in the shell:

```bash
env | grep -i proxy
```

Then build, forwarding the proxy to the build (this exact command is what we used in production):

```bash
DOCKER_BUILDKIT=0 docker build --network=host \
  --build-arg http_proxy="$http_proxy" \
  --build-arg https_proxy="$https_proxy" \
  --build-arg HTTP_PROXY="$HTTP_PROXY" \
  --build-arg HTTPS_PROXY="$HTTPS_PROXY" \
  --build-arg no_proxy="$no_proxy" \
  --build-arg NO_PROXY="$NO_PROXY" \
  -t template-mcp .
```

Notes:

- `DOCKER_BUILDKIT=0` uses the legacy builder, which honors the Docker daemon DNS (`/etc/docker/daemon.json`). The default BuildKit builder ignores it.
- `--network=host` lets the build resolve and reach the internal proxy.
- The proxy build args are not baked into the final image.
- If the build still cannot resolve the proxy hostname, use the proxy IP instead. Resolve it once with `getent hosts <proxy-host>` and pass `--build-arg https_proxy=http://<PROXY_IP>:<PORT>` (and `http_proxy`).

### Run In The Background

Use `-d` (detached) and a restart policy so the container survives reboots:

```bash
docker run -d --name template-mcp --restart unless-stopped \
  --env-file .env -e PORT=6510 -p 6510:6510 template-mcp
```

View logs with `docker logs -f template-mcp` and stop it with `docker stop template-mcp`.

Check health:

```bash
curl -v http://localhost:6510/health
```

### Develop Without Rebuilding (Mount Your Code)

While iterating on your query or tool logic, you do not need to rebuild the image every time. Bind-mount your local source over the installed package inside the container, then just restart the container to apply changes.

The package is installed at `/usr/local/lib/python3.12/site-packages/<your_package>` (the path uses `python3.12` because the base image is `python:3.12-slim`). Mount your local `src/<your_package>` over it. For this template the package is `template_mcp`:

```bash
docker run -d --name template-mcp \
  --env-file .env -e PORT=6510 -p 6510:6510 \
  -v "$(pwd)/src/template_mcp:/usr/local/lib/python3.12/site-packages/template_mcp" \
  template-mcp
```

Edit, then apply and re-test:

```bash
# 1. Edit src/template_mcp/client.py (e.g. change the query) on the host
# 2. Restart to reload the Python process (the server does not hot-reload)
docker restart template-mcp
# 3. Re-test
python cli.py --url http://localhost:6510/mcp
```

Notes:

- Mount the package directory, not `src/`: the left side is `src/<your_package>` and the right side ends in `/<your_package>`.
- After renaming the project with `init_template.py`, substitute your package name on both sides of the `-v` mount.
- This is a development convenience. For the final handover, rebuild the image so the code is baked in and there is no host dependency.

## Test With The CLI

The repo ships a `cli.py` smoke-test client. Use it to verify the server end to end **before** connecting Neural Factory. The recommended order is: deploy with the default sample query, confirm the tool works, then change the query in `client.py` to the real one.

After the server is running (package or Docker), call the tool:

```bash
# List discovered tools and call the default tool with JSON output
python cli.py --url http://localhost:6510/mcp

# Target a remote host/port
python cli.py --url http://<vm-ip-or-hostname>:6510/mcp

# Through an OAuth-protected API gateway route
python cli.py --url https://<gateway>/<prefix>/mcp --bearer <oauth-access-token>

# Call a specific tool and choose the output format
python cli.py --url http://localhost:6510/mcp \
  --tool sample_database_lookup \
  --arguments '{"response_format": "json"}'
```

`check-mcp.sh` does the protocol handshake with plain `curl`, useful on hosts without Python packages:

```bash
./check-mcp.sh http://<vm-ip-or-hostname>:6510
MCP_BEARER=<oauth-access-token> ./check-mcp.sh https://<gateway>/<prefix>
./check-mcp.sh --sse http://<vm-ip-or-hostname>:6510          # legacy SSE transport
```

The CLI needs the `mcp` package available. If you are testing from a separate shell, install it first (`pip install -e ".[dev]"` in this repo, or `pip install mcp`).

What to expect:

- A successful run prints `Discovered tools: sample_database_lookup` followed by the query result.
- With the default `SELECT 1` query you should see a single row (`sample_value = 1`). That confirms the server, auth, and database connection all work.
- Once that passes, edit `SAMPLE_QUERY` in `src/template_mcp/client.py` to your real query and re-run the CLI to verify the real data.

## Connect From Neural Factory

Create a custom MCP connection:

```text
Transport: Streamable HTTP
URL: http://<vm-ip-or-hostname>:6510/mcp   (or the gateway route: https://<gateway>/<prefix>/mcp)
Authentication: None, API Key when MCP_SERVER_API_KEY is set, or OAuth2 client credentials when an
                API gateway in front of the server issues and validates tokens
```

In Neural Factory this is **Connections** > **Add connection** > **Custom MCP Server**, in four steps:

1. **Address**: the name, the transport and the URL above.
2. **Sign-in and identity**: under **Whose account** choose **One shared account** for a server the
   platform signs in to as itself (no key, one API key, or the gateway's OAuth2 client credentials),
   then the **Authentication Type**. **Send user email to server** and **Values forwarded to the
   server** (Advanced) are on the same step.
3. **Review tools**: the tools the server listed, each set to Allow, Ask or Deny.
4. **Access**: who may use the connection.

A server on your own network must be on the deployment's list of allowed hosts
(`CONNECTIONS_MCP_ALLOWLIST`, set by whoever operates Neural Factory); otherwise only public
`https` addresses are accepted.

When the server or the gateway answers `401`, Neural Factory treats the connection's account as
refused: the agent's run stops with a notice naming the connection, and nothing runs through it
again until an Admin enters credentials the server accepts.

The legacy SSE transport remains available at `/sse` for direct connections that predate `/mcp`.

Enable **Send user email to server** on the connection when your tools need to know which user is asking (see User Identity From Neural Factory).

If the database connection string should be managed in Neural Factory, add `DATABASE_CONNECTION_STRING` under **Values forwarded to the server**. Otherwise store it in the MCP server `.env`.

## Tool Failures

A tool that cannot do its work returns a text that starts with `Error:`. The server reports such
a call to Neural Factory as failed (the MCP result carries `isError`), with that text. The agent is
then told the call failed, and the step shows as failed in the run's trace, instead of the text
being read as the tool's answer. Keep the `Error:` prefix on every failure a tool returns, and never
return an empty result for a request that could not be carried out.

## Tests

```bash
pip install -e ".[dev]"
pytest tests -q
ruff check .
```

## Delivery Checklist

Before you go live with your custom MCP server, confirm that:

- You renamed `sample_database_lookup` to a service-specific tool name.
- You documented and tested `DATABASE_CONNECTION_STRING`.
- Your `.env` is ignored by git.
- `/health` is reachable from the Neural Factory environment.
- `python cli.py --url http://<host>:<port>/mcp` succeeds from the Neural Factory environment (through the gateway if one is used).
- Your mocked tests pass without real credentials.
- Your tool responses do not expose secrets or raw internal errors.
- Per-user tools read `current_caller().email`, bind it as a query parameter, and refuse the call when it is missing.

