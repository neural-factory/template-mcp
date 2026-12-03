"""Give a clone of this template its own name.

    python scripts/init_template.py --project-name crm-mcp --server-name "CRM MCP"

It edits the files of the clone in place and renames the package folder under src/. Run it once,
before you write tools. It has no dependencies and keeps no state: review what it did with git.
"""

import argparse
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PACKAGE = "template_mcp"
# The template's own address stays what it is in the clone's documents.
REPOSITORY = "neural-factory/template-mcp"
IGNORED = {".git", ".venv", ".env", ".pytest_cache", ".ruff_cache", "__pycache__"}


def main() -> None:
    parser = argparse.ArgumentParser(description="Give a clone of this template its own name.")
    parser.add_argument("--project-name", required=True, help="The project and command name, for example crm-mcp.")
    parser.add_argument("--package-name", help="The Python package. Default: the project name with underscores.")
    parser.add_argument("--server-name", help="The name the server gives to MCP clients, for example 'CRM MCP'.")
    args = parser.parse_args()

    if not re.fullmatch(r"[a-z][a-z0-9-]*", args.project_name):
        parser.error("--project-name: lowercase letters, digits and hyphens, starting with a letter")
    package_name = args.package_name or args.project_name.replace("-", "_")
    if not package_name.isidentifier():
        parser.error("--package-name: must be a Python identifier")
    if not (ROOT / "src" / DEFAULT_PACKAGE).exists():
        parser.error("this clone was already initialized")
    server_name = args.server_name or args.project_name.replace("-", " ").title()

    _replace_text({"template-mcp": args.project_name, "template_mcp": package_name, "Template MCP": server_name})
    shutil.move(str(ROOT / "src" / DEFAULT_PACKAGE), str(ROOT / "src" / package_name))

    print(f"Project: {args.project_name}   package: {package_name}   server name: {server_name}")
    print(f"Next: write your tools in src/{package_name}/tools.py (README.md, 'Build your tools').")


def _replace_text(replacements: dict[str, str]) -> None:
    for path in ROOT.rglob("*"):
        if not path.is_file() or IGNORED.intersection(path.parts) or path == Path(__file__).resolve():
            continue
        if any(part.endswith(".egg-info") for part in path.parts):
            continue
        try:
            text = path.read_text()
        except UnicodeDecodeError:
            continue
        updated = text.replace(REPOSITORY, "\0")
        for old, new in replacements.items():
            updated = updated.replace(old, new)
        updated = updated.replace("\0", REPOSITORY)
        if updated != text:
            path.write_text(updated)


if __name__ == "__main__":
    main()
