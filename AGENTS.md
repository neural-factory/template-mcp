# Instructions for coding agents

This repository is a template for a custom MCP server that Neural Factory connects to. Your task
in a clone of it is usually: replace the sample tools with tools for one internal API or database.
`README.md` is the full reference; read its section **Build your tools** before you write code.
What Neural Factory sends and how it reads the answers is at
<https://docs.neuralfactory.ai/user-guide/connections/custom-mcp-servers>.

## Where things are

| File | Holds |
|---|---|
| `src/template_mcp/database.py` | The database sample: `TOOLS`, the tool's function, `HANDLERS`, `check`, the query |
| `src/template_mcp/http_api.py` | The API sample, in the same shape |
| `src/template_mcp/tools.py` | `SOURCES`, the list of the modules above, and `validate_credentials` |
| `src/template_mcp/results.py` | `text`, `as_json`, `markdown_table` |
| `src/template_mcp/config.py` | Settings (`AppSettings`, `load_settings`) |
| `src/template_mcp/errors.py` | `ToolError` and the failure categories |
| `src/template_mcp/identity.py` | `current_caller()`, `require_caller_email()` |
| `src/template_mcp/server.py` | Transports, authentication, audit log. Do not change it for a new tool |
| `tests/` | `test_database.py` and `test_http_api.py` for the samples; the rest tests the server itself |

## Steps

1. In a fresh clone that still carries the template's own name, run
   `python scripts/init_template.py --project-name <name> --server-name "<Name>"` once. It renames
   the project, the package under `src/` and the command in every file.
2. Ask what the server fronts if it is not stated: an API, a database, or both. Remove the sample
   that is not needed, exactly as README **Keep the sample that fits** lists.
3. For each tool, in the module of its system: add its `Tool` to `TOOLS`, write its function
   `async def name(settings, arguments) -> ToolResult`, and add it to `HANDLERS`. The function
   checks its own arguments. For another system, add a module in the same shape and list it in
   `SOURCES` in `tools.py`.
4. Add each new setting to `AppSettings`, `load_settings` and `.env.example`. An address and the
   credential presented at it are read as `API_BASE_URL` and `API_TOKEN` are in `load_settings`.
5. Make each module's `check` one cheap call that fails without valid credentials (`CHECK_PATH`
   for an API).
6. Write tests beside the existing ones: the result of each tool and each of its failures.
7. Run the checks below until they pass.

## Rules

- A tool's description says what it returns and when to use it. Parameters are top-level and
  have a type and a description; no nested objects, and allowed values are named in the
  description, not in an `enum`.
- Results are text: JSON for records, a Markdown table for rows. Cap what a tool returns
  (`MAX_ROWS`) and say when there was more.
- Every failure raises `ToolError(category, message)`. Categories: `invalid_input`, `not_found`,
  `permission`, `service_error`, `configuration`, `authentication`. Use `authentication` only when
  the credential Neural Factory presented to this server is refused; when the system behind the
  server refuses the server's own credential, use `configuration`.
- Never put a secret, a connection string, a host name, or the database's or API's own error text
  in a result or a message.
- SQL is fixed text with bound parameters, with its row limit in the SQL. Never build SQL from an
  argument.
- An API path is fixed. Validate any argument that becomes part of it, as `_ITEM_ID` does. Never
  take a host or a full URL from an argument.
- A tool that returns one person's data calls `require_caller_email()` and passes the email as a
  bound parameter or as the API expects it. It never falls back to everyone's data.
- A tool that changes something must be safe to receive twice, and its `annotations` say that it
  is not read-only.
- Keep `validate_credentials`, with that name and no arguments.
- Do not read or commit `.env`. Do not add dependencies the tools do not need.
- Log messages are plain ASCII.

## Checks

```bash
pip install -e ".[dev]"
pytest -q
ruff check . && ruff format --check .
```

To try the server for real (it reads `.env` from the working directory; `PORT=6510` there matches
`cli.py`'s default address, and without it the server listens on 8080):

```bash
template-mcp --transport http &
python cli.py --tool validate_credentials
python cli.py --tool <your_tool> --arguments '{"<name>": "<value>"}' --user-email someone@example.com
```

`cli.py` exits with 1 when the call failed and prints the failure as Neural Factory receives it.

## Done when

- The sample tools are gone or renamed, and `pytest -q` and `ruff check .` pass.
- Each tool has a test of its result and of each failure it can report.
- `.env.example` names every setting the tools read.
- README's **Before you go live** list holds for everything that can be checked from the code.
