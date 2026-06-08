"""Lightweight project initializer for this template.

This intentionally avoids Cookiecutter. It performs a small, transparent rename
so clients can clone the repo and start implementing tools quickly.
"""

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PACKAGE = "custom_mcp_template"


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize this custom MCP template for a new project.")
    parser.add_argument("--project-name", required=True, help="Package/project name, for example crm-mcp.")
    parser.add_argument("--package-name", help="Python package name. Defaults to project name with dashes replaced.")
    parser.add_argument("--server-name", help="Human-readable MCP server name.")
    parser.add_argument("--tool-name", default="sample_database_lookup", help="Tool name to use in the template.")
    args = parser.parse_args()

    package_name = args.package_name or args.project_name.replace("-", "_")
    server_name = args.server_name or args.project_name.replace("-", " ").title()

    replacements = {
        "custom-mcp-template": args.project_name,
        "custom_mcp_template": package_name,
        "Custom MCP Template": server_name,
        "sample_database_lookup": args.tool_name,
    }

    _replace_text(replacements)
    _rename_package(package_name)

    print("Template initialized.")
    print(f"Project name: {args.project_name}")
    print(f"Package name: {package_name}")
    print(f"Server name: {server_name}")
    print(f"Tool name: {args.tool_name}")
    print("Next: edit client.py, config.py, .env.example, and the tool description if needed.")


def _replace_text(replacements: dict[str, str]) -> None:
    for path in ROOT.rglob("*"):
        if not path.is_file() or _skip_path(path):
            continue

        try:
            text = path.read_text()
        except UnicodeDecodeError:
            continue

        updated = text
        for old, new in replacements.items():
            updated = updated.replace(old, new)

        if updated != text:
            path.write_text(updated)


def _rename_package(package_name: str) -> None:
    source = ROOT / "src" / DEFAULT_PACKAGE
    target = ROOT / "src" / package_name
    if source.exists() and target != source:
        shutil.move(str(source), str(target))


def _skip_path(path: Path) -> bool:
    ignored_parts = {".git", ".venv", ".pytest_cache", ".ruff_cache", "__pycache__"}
    return bool(ignored_parts.intersection(path.parts))


if __name__ == "__main__":
    main()

