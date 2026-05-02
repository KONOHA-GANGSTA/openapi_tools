"""Generate a markdown table with request headers for one OpenAPI endpoint.

The script accepts a spec file path, lets the user choose a path and method,
and writes a single markdown table next to the source spec.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from openapi_tools import (
    build_headers_rows,
    build_output_path,
    choose_path_and_method,
    load_spec,
    render_markdown_table,
    write_text,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate markdown table for request headers.")
    parser.add_argument("spec_path", help="Path to OpenAPI spec (.yaml, .yml, .json)")
    args = parser.parse_args()

    spec = load_spec(args.spec_path)
    path_name, method = choose_path_and_method(spec)
    rows = build_headers_rows(spec, path_name, method)
    table = render_markdown_table(
        ["Параметр", "Тип", "Кратность", "Описание", "Правило заполнения"],
        rows,
    )
    output_path = build_output_path(args.spec_path, path_name, method, "headers.md")
    write_text(output_path, table + "\n")
    print(output_path)


if __name__ == "__main__":
    main()
