# Custom MCP server template for Neural Factory

A small, complete MCP server to start from when you want agents in Neural Factory to work with a
system of your own: an internal API, a database, or both.

Clone it, give it a name, replace the two sample tools with yours, and deploy it. Everything
Neural Factory expects of a custom MCP server is already in place and tested.

- Repository: <https://github.com/neural-factory/template-mcp>
- The contract it implements:
  [Custom MCP servers](https://docs.neuralfactory.ai/user-guide/connections/custom-mcp-servers)
  in the Neural Factory documentation. That page says what Neural Factory sends and how it reads
  the answers; this README says how to build to it.
- Working with a coding agent? Point it at [`AGENTS.md`](AGENTS.md).

## Contents

1. [What you get](#what-you-get)
2. [Start in five minutes](#start-in-five-minutes)
3. [Build your tools](#build-your-tools)
4. [Settings](#settings)
5. [Who may call the server](#who-may-call-the-server)
6. [Run and deploy](#run-and-deploy)
7. [Connect it in Neural Factory](#connect-it-in-neural-factory)
8. [What your server receives](#what-your-server-receives)
9. [Before you go live](#before-you-go-live)
10. [When something does not work](#when-something-does-not-work)

## What you get

| | |
|---|---|
| Two sample tools | `sample_database_lookup` reads rows from a database, `sample_api_lookup` reads a record from an HTTP API. Keep the one that fits and make it yours |
| The check Neural Factory calls | `validate_credentials` tells Neural Factory whether the systems behind the server still accept its credentials |
| Failures the agent understands | Every failure carries a category (`not_found`, `permission`, ...) that Neural Factory reads |
| The person the agent works for | Read from each call, to return only that person's data and to write the audit log |
| Transports | Streamable HTTP at `/mcp` (what Neural Factory uses), legacy SSE at `/sse`, stdio for local tools |
| Protection | An optional key every request must carry, and a rule for which callers may forward settings |
| Operations | `/health`, one audit line per tool call, a Dockerfile, a path prefix for gateways |
| Ways to try it | `cli.py` calls the server as Neural Factory does; `check-mcp.sh` needs only `curl` |
| Tests | A suite that runs without a database, an API or a network |

The files, and how often you touch them:

| File | What it holds | You edit it |
|---|---|---|
| `src/template_mcp/database.py` | The database sample: its tool and its query | When you front a database |
| `src/template_mcp/http_api.py` | The API sample: its tool and its call | When you front an API |
| `src/template_mcp/tools.py` | The list of the files above, and `validate_credentials` | When you add or remove one |
| `src/template_mcp/config.py` | The settings the tools read | When a tool needs another setting |
| `.env.example` | Every setting, explained | When you add a setting |
| `tests/` | The tests of the above | With every tool |
| `src/template_mcp/results.py` | Text, JSON and table results | Rarely |
| `src/template_mcp/errors.py` | The failure categories | Rarely |
| `src/template_mcp/identity.py` | The person a call is for | Rarely |
| `src/template_mcp/server.py` | Transports, the key, forwarded values, the audit log | Rarely |
| `Dockerfile`, `cli.py`, `check-mcp.sh` | Packaging and trying it out | Rarely |

## Start in five minutes

You need Python 3.12 or newer.

```bash
git clone https://github.com/neural-factory/template-mcp.git crm-mcp
cd crm-mcp
python3 scripts/init_template.py --project-name crm-mcp --server-name "CRM MCP"

python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -q                      # everything passes before you change anything
```

`init_template.py` gives the project, the Python package and the command your name, in every
file including this one. Run it once, before anything else.

Run it and call it:

```bash
cp .env.example .env           # fill in what your tools reach
template-mcp --transport http  # reads .env, serves http://localhost:6510/mcp
```

The server reads `.env` from the directory it is started in. A variable that is already set in
the environment wins over the file. Write values in `.env` without quotes.

In another terminal:

```bash
python cli.py                                    # lists the tools
python cli.py --tool validate_credentials        # asks the systems behind the server
python cli.py --tool sample_api_lookup --arguments '{"item_id": "42"}'
```

`cli.py` exits with 1 when a call fails, and prints the failure as Neural Factory receives it.
With an empty `.env` the two calls fail with the category `configuration`, naming the setting
that is missing: that is the server working as it should.

## Build your tools

### 1. Keep the sample that fits

| Your server fronts | Keep | Remove |
|---|---|---|
| An internal API | `http_api.py`, `sample_api_lookup` | The database sample |
| A database | `database.py`, `sample_database_lookup` | The API sample |
| Both | Everything | Nothing |

Each sample is one file with its tool, the query or call behind it, and its check, plus one file
of tests.

To remove the **database** sample:

1. Delete `src/template_mcp/database.py` and `tests/test_database.py`.
2. In `tools.py`, take `database` out of the import and out of `SOURCES`.
3. In `config.py`, delete the `database_connection_string` field and its line in `load_settings`.
4. In `.env.example`, delete `DATABASE_CONNECTION_STRING` and its comment.
5. In `pyproject.toml`, delete `sqlalchemy` and `aioodbc`. In the `Dockerfile`, delete the `RUN`
   block that installs the ODBC driver.

To remove the **API** sample:

1. Delete `src/template_mcp/http_api.py` and `tests/test_http_api.py`.
2. In `tools.py`, take `http_api` out of the import and out of `SOURCES`.
3. In `config.py`, delete the `api_base_url` and `api_token` fields and their lines in
   `load_settings`.
4. In `.env.example`, delete `API_BASE_URL`, `API_TOKEN` and their comment. Leave `httpx` in
   `pyproject.toml`: the tests use it.

Run `pytest -q` and `ruff check .` afterwards: both pass.

For a second system, copy the file of the closest sample, give it its own `TOOLS`, `HANDLERS`
and `check`, and add it to `SOURCES`.

### 2. Write the tool for an agent

Rename the sample to the action it performs, such as `crm_find_customer` or `hr_list_absences`.
Neural Factory hands the agent the tool's name, description and parameters, and its text result,
and nothing else.

- **Name**: short, unique, 64 characters at most. A prefix for your system keeps tools apart when
  an agent has several connections.
- **Description**: what the tool returns and when to use it. It is all the agent has to decide.
- **Parameters**: flat. The agent is given each top-level parameter with its type, description,
  default and whether it is required. Nested objects and lists of allowed values are not passed
  on, so name the allowed values in the description.
- **Result**: text. JSON for records, a Markdown table for rows a person will read. A text over
  24,000 characters is saved as a file and the agent reads only its beginning and end: return
  pages or summaries. The sample returns at most `MAX_ROWS` rows and says when there were more.
- **One tool, one action.** A few precise tools serve an agent better than one that does
  everything through a `mode` parameter.

A tool is three things in its file: its `Tool` in `TOOLS`, its function, and its name in
`HANDLERS`. The function receives the settings and the arguments, checks the arguments itself,
and returns `text(...)` or `as_json(...)` from `results.py`.

- **A database**: fixed SQL with bound parameters (`:name`). Never accept SQL from a tool
  argument and never format a value into a query. Put the row limit in the SQL (`TOP`, `LIMIT`).
  Give the database account read access to exactly what the tools return.
- **An API**: a fixed path. A value that becomes part of the address is checked first, as
  `sample_api_lookup` checks `item_id`. Never let an argument choose the host.

### 3. Report failures by category

A tool that cannot do its work raises `ToolError` (`errors.py`):

```python
from template_mcp.errors import NOT_FOUND, ToolError

raise ToolError(NOT_FOUND, "No booking with id 4411.")
```

The server answers the call as failed (the MCP result carries `isError`) with one text block:

```json
{ "error": { "category": "not_found", "message": "No booking with id 4411.", "code": null } }
```

The agent is told what kind of failure it was, and the step shows as failed in the run's trace.

| Category | Use it when |
|---|---|
| `invalid_input` | The call was wrong: a missing or malformed argument |
| `not_found` | What was asked for doesn't exist |
| `permission` | The caller is known but may not do this |
| `service_error` | Anything else: the database or the API failed or timed out |
| `configuration` | The server lacks something it needs, such as an address or a token of its own |
| `authentication` | The credential Neural Factory presented **to this server** is refused |

- Use `authentication` only for a refused credential of the connection. Neural Factory takes it
  as the end of that account: nothing runs through the connection again until an Admin corrects
  it. When the API behind your server refuses the server's own token, that is `configuration`.
- Write the message for the agent and the person behind it. Keep secrets, connection strings,
  host names and a driver's or an API's own error text out of it.
- Never return an empty result for a request that could not be carried out.
- An exception a tool did not foresee is answered as `service_error` with a fixed text; its own
  text goes to the server's log only.

### 4. Answer for the right person

When the connection has **Send user email to server** on, each tool call names the person the
agent works for. Tool code reads it:

```python
from template_mcp.identity import current_caller, require_caller_email

email = current_caller().email  # None when Neural Factory sent nobody
email = require_caller_email()  # refuses the call when there is nobody
```

- Use `require_caller_email()` in a tool that must return only that person's data. Such a tool
  never falls back to everyone's data.
- Pass the email as a bound parameter of the query, or the way your API expects it.
- Neural Factory states the value on the person's behalf. Your server knows that Neural Factory
  signed in, and nothing proves to it that the person did. It is right for filtering and for the
  audit log. Where your system must check the person itself, connect through a gateway with
  **OAuth sign-in**: each person then signs in at your identity provider and the gateway receives
  that person's own token.

### 5. Tools that change something

- A call can arrive twice when a connection breaks mid-call. Make the tool safe to receive
  twice: check before you insert, or take an id from the caller and refuse a repeat.
- Name it for what it does (`booking_cancel`, not `booking_tool`). An Admin can set a tool to
  **Ask**, so that a person approves each call, or **Deny**.
- Set its `annotations` honestly: `readOnlyHint` false, `destructiveHint` true when it deletes.

### 6. Keep `validate_credentials` true

Neural Factory calls `validate_credentials` on **Test Connection**, on **Refresh Tools** and about
once an hour, and never offers it to agents. It must fail exactly when the systems behind the
server no longer accept its credentials. It asks the `check()` of every file in `SOURCES`. Keep
each check to one cheap call that fails without valid credentials: `database.check()` runs
`SELECT 1`, and `http_api.check()` asks `CHECK_PATH`, which you set to an address of your API
that answers `2xx` only with a valid token.

### 7. Test it

Every tool has tests of what it returns and of each failure, without a real database or API:
`tests/test_database.py` fakes the database engine and `tests/test_http_api.py` answers the API's
calls. Copy the closest test when you add a tool.

```bash
pytest -q
ruff check . && ruff format --check .
```

## Settings

The server reads its settings from the environment. `.env.example` explains each.

| Setting | What it is |
|---|---|
| `DATABASE_CONNECTION_STRING` | The database, as a SQLAlchemy URL |
| `API_BASE_URL`, `API_TOKEN` | The internal API and the token this server presents to it |
| `MCP_SERVER_API_KEY`, `MCP_AUTH_HEADER` | The key every request must carry, and its header (`X-MCP-API-Key`) |
| `MCP_ACCEPT_FORWARDED_VALUES` | `true` to take forwarded values without a key, behind a gateway that authenticates every request |
| `PORT` | The port of the HTTP transport. 8080 when unset; `.env.example` sets 6510, which the examples here use |
| `MCP_BASE_PATH` | A path prefix to serve under, such as `/crm-mcp` |

To add a setting, add a field to `AppSettings` in `config.py` and a line to `load_settings`, and
explain it in `.env.example`.

**The database.** The template targets SQL Server, on-premises or Azure SQL, through SQLAlchemy's
async engine and `aioodbc`. The host or the image needs the Microsoft ODBC Driver for SQL Server;
the `Dockerfile` installs version 17.

```text
mssql+aioodbc://USER:PASSWORD@SERVER/DATABASE?driver=ODBC+Driver+17+for+SQL+Server&Encrypt=yes
```

- `driver=` must match the installed driver.
- Add `TrustServerCertificate=yes` only for a server with a certificate of its own that the host
  does not trust.
- URL-encode a password that contains `@ : / # %`.
- For another database, replace `aioodbc` in `pyproject.toml` with the async driver SQLAlchemy
  uses for it, and remove the ODBC block from the `Dockerfile`.

**Forwarded values.** A setting can also live in Neural Factory, on the connection, under
**Values forwarded to the server**. Neural Factory sends each one with every request in a header
named `X-NF-Credential-` followed by the key, with every character that is not a letter or a
digit written as a hyphen: `DATABASE_CONNECTION_STRING` arrives as
`X-NF-Credential-DATABASE-CONNECTION-STRING`. A forwarded value replaces the environment's for
that request. Keep a setting in one place: on the server when it never changes, in Neural Factory
when the people who manage the connection should manage it.

An address and its credential travel together: when a request forwards `API_BASE_URL`, the token
is taken from that request too, never from the server's environment. Otherwise whoever sets the
address would be sent the server's own token. Keep that rule in `load_settings` for every address
you add.

## Who may call the server

Two sign-ins are involved, and they are separate.

**Neural Factory to your server.** Choose one:

| How | On the server | In Neural Factory |
|---|---|---|
| A key | `MCP_SERVER_API_KEY` | **API Key**, **Header Name** `X-MCP-API-Key`, the key as **API Key** |
| A gateway in front that validates a token | Nothing; the gateway holds the credentials | **OAuth2 Client Credentials** (one account for everyone) or **OAuth sign-in** (each person signs in) |
| The network alone | Nothing | **None** |

The server accepts the key with or without a `Bearer ` prefix, since Neural Factory always sends
one. `/health` is open in every case.

**Your server to the system behind it.** `DATABASE_CONNECTION_STRING`, `API_TOKEN` and the like:
the server's own credentials, from its environment or forwarded from the connection.

**Forwarded values are taken only from a caller you trust.** A forwarded value can point a tool
at another database or API, so the server takes them only from a request that carried
`MCP_SERVER_API_KEY`. Without a key they are ignored, with a warning in the log, unless you set
`MCP_ACCEPT_FORWARDED_VALUES=true`. Do that only behind a gateway that authenticates every
request and is the only way to reach the server.

## Run and deploy

### As a Python package

```bash
template-mcp --transport http
```

It reads `.env` from the directory it is started in and exits with 1 when it cannot start. To
keep it running after you close the terminal:

```bash
nohup template-mcp --transport http > mcp.log 2>&1 &
```

### With Docker

```bash
docker build -t template-mcp .
docker run -d --name template-mcp --restart unless-stopped \
  --env-file .env -p 6510:6510 template-mcp
docker logs -f template-mcp
```

`--env-file` passes every line as it is written, so values in `.env` carry no quotes.

Behind a corporate proxy, when the build cannot reach the internet, pass the proxy on:

```bash
DOCKER_BUILDKIT=0 docker build --network=host \
  --build-arg http_proxy="$http_proxy" --build-arg https_proxy="$https_proxy" \
  --build-arg HTTP_PROXY="$HTTP_PROXY" --build-arg HTTPS_PROXY="$HTTPS_PROXY" \
  --build-arg no_proxy="$no_proxy" --build-arg NO_PROXY="$NO_PROXY" \
  -t template-mcp .
```

`DOCKER_BUILDKIT=0` makes the build use the DNS of the Docker daemon, and `--network=host` lets
it reach an internal proxy. The proxy settings do not end up in the image.

While you develop, mount your code over the installed package and restart the container to apply
a change, without rebuilding:

```bash
docker run -d --name template-mcp --env-file .env -p 6510:6510 \
  -v "$(pwd)/src/template_mcp:/usr/local/lib/python3.12/site-packages/template_mcp" \
  template-mcp
docker restart template-mcp
```

Build the image again for the version you hand over.

### Behind an API gateway or a reverse proxy

- Publish `POST <prefix>/mcp` and `GET <prefix>/health`. `/sse` and `/messages/` are needed only
  for the legacy transport.
- `/mcp` answers every request with one complete JSON body and keeps no session, so it works
  through a gateway that buffers answers, enforces timeouts or spreads requests over replicas.
  `GET /mcp` answers `405` on purpose: the server never starts a message of its own.
- When the gateway passes the prefix on instead of removing it, set `MCP_BASE_PATH=/crm-mcp`; the
  server then serves `/crm-mcp/mcp`. Remove the prefix at the gateway or set the variable, never
  both.
- Let through the `Authorization` header or your key's header, and `X-NF-Credential-*` when you
  forward values.
- Leave room in rate limits for the requests listed under
  [What your server receives](#what-your-server-receives).

Check a deployment from where Neural Factory runs:

```bash
./check-mcp.sh https://gateway.example.com/crm-mcp               # needs only curl
MCP_BEARER=<token> ./check-mcp.sh https://gateway.example.com/crm-mcp
MCP_KEY=<key> ./check-mcp.sh https://gateway.example.com/crm-mcp  # MCP_KEY_HEADER for another header
python cli.py --url https://gateway.example.com/crm-mcp/mcp --bearer <token> --tool validate_credentials
```

## Connect it in Neural Factory

An Admin opens **Connections** > **Add connection** > **Custom MCP Server**:

1. **Address**: a name, the transport **Streamable HTTP**, and the URL ending in `/mcp`.
2. **Sign-in and identity**: under **Whose account**, **One shared account** for a server
   Neural Factory signs in to as itself, with the **Authentication Type** from the table above.
   Choose **Each person's own account** with **OAuth sign-in** when your gateway must know who is
   calling. **Send user email to server** and **Values forwarded to the server** are on this step.
3. **Review tools**: the tools the server listed, each set to **Allow**, **Ask** or **Deny**.
4. **Access**: who may use the connection.

**Test Connection** lists your tools and calls `validate_credentials`.

A server on your own network must be on the deployment's list of allowed hosts
(`CONNECTIONS_MCP_ALLOWLIST`, set by whoever operates Neural Factory). Otherwise only public
`https` addresses are accepted. Neural Factory connects over HTTP only: a stdio server cannot be
added as a connection.

## What your server receives

| When | What |
|---|---|
| An agent uses a tool | `initialize`, then `tools/call`. With **Send user email to server** on, the call's `_meta` carries `neuralfactory.ai/user_email` and `neuralfactory.ai/user_id` |
| Before each new connection | One plain `initialize`, to learn whether the sign-in is accepted |
| **Test Connection** and **Refresh Tools** | `tools/list` and `validate_credentials` |
| About once an hour, for a connection that runs as a shared account with a sign-in | The same. Every five minutes while the server refuses the sign-in. A connection with authentication **None** is not checked |
| Before a call on a connection idle for two minutes | A `ping` |

- Neural Factory waits ten seconds for the first answer and thirty seconds to open a connection,
  and runs up to eight calls at a time on one connection.
- An answer of `401` to the sign-in marks the connection's account as refused: runs that use it
  stop with a notice naming the connection, until the server accepts a sign-in again.
- Every tool call writes one JSON line to the `template-mcp.audit` logger: the tool, the person,
  the arguments, whether it succeeded and how long it took. Send it where you collect audit logs,
  and leave an argument out of it in `server.py` if it can hold what must not be logged.

## Before you go live

- [ ] The sample tools are renamed or removed, and every tool has a description written for an agent.
- [ ] Parameters are flat, and a value that reaches a query is bound, one that reaches an address is checked.
- [ ] Every failure raises `ToolError` with the right category; `authentication` is used only for a refused credential of the connection.
- [ ] No result or message carries a secret, a connection string or a system's own error text.
- [ ] A tool that answers per person uses `require_caller_email()`.
- [ ] A tool that changes something is safe to receive twice and named for what it does.
- [ ] `validate_credentials` asks what your tools depend on, with one cheap call each.
- [ ] `pytest -q` and `ruff check .` pass, without real credentials.
- [ ] `.env` is not in git, and the database or API account has only the rights the tools need.
- [ ] `MCP_SERVER_API_KEY` is set, or a gateway authenticates every request and is the only way to reach the server. Without a key the server accepts every caller that reaches its port, and says so in its log at startup.
- [ ] `check-mcp.sh` and `cli.py --tool validate_credentials` pass from where Neural Factory runs, through the gateway if there is one.
- [ ] **Test Connection** in Neural Factory lists your tools.

## When something does not work

| What you see | Likely cause |
|---|---|
| `check-mcp.sh`: health is `404` | The prefix. `MCP_BASE_PATH` must match what the gateway passes on |
| health is `401` | The gateway wants a token on every path: set `MCP_BEARER` |
| health is `503` or no answer | The gateway or a firewall does not reach the server |
| `initialize` is `401` | The key or token is not accepted. With a key, the header name must be `MCP_AUTH_HEADER` |
| A tool fails with `configuration` | A setting is missing, or the API refused the server's own token |
| A forwarded value has no effect | The server ignored it: see the warning in its log and [Who may call the server](#who-may-call-the-server) |
| `sample_database_lookup` fails with `service_error` | The connection string, the ODBC driver's name, or the account's rights. The driver's own message is in the server's log |
| Neural Factory refuses the address | The host is not on the deployment's allowed list, or the address is not `https` |
| The connection shows **Error** | The server answered `401`, or `validate_credentials` failed. Correct it, then **Test Connection** |
| A tool has no parameters in Neural Factory | They are nested. Make them top-level |
