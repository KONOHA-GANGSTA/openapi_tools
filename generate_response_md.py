"""Generate markdown tables with response payload fields for one endpoint.

The script accepts a spec file path, lets the user choose a path and method,
and writes one markdown file with one table per response code.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from openapi_tools import (
    build_output_path,
    build_response_tables,
    choose_path_and_method,
    load_spec,
    render_markdown_table,
    write_text,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate markdown tables for responses.")
    parser.add_argument("spec_path", help="Path to OpenAPI spec (.yaml, .yml, .json)")
    args = parser.parse_args()

    spec = load_spec(args.spec_path)
    path_name, method = choose_path_and_method(spec)
    tables = build_response_tables(spec, path_name, method)
    rendered_tables = [
        render_markdown_table(
            ["Элемент", "Тип", "Обязательность", "Описание", "Пример заполнения"],
            rows,
        )
        for _status, rows in tables
    ]
    output_path = build_output_path(args.spec_path, path_name, method, "response.md")
    write_text(output_path, "\n\n".join(rendered_tables) + "\n")
    print(output_path)


if __name__ == "__main__":
    main()
