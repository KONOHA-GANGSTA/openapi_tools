"""Generate JSON payload examples for all OpenAPI response codes of one endpoint.

The script accepts a spec file path, lets the user choose a path and method,
and writes one JSON file per response code next to the source spec.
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
    build_response_examples,
    choose_path_and_method,
    load_spec,
    write_json,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate JSON examples for responses.")
    parser.add_argument("spec_path", help="Path to OpenAPI spec (.yaml, .yml, .json)")
    args = parser.parse_args()

    spec = load_spec(args.spec_path)
    path_name, method = choose_path_and_method(spec)
    examples = build_response_examples(spec, path_name, method)
    output_paths = []
    for status, payload in examples:
        output_path = build_output_path(
            args.spec_path,
            path_name,
            method,
            f"response_{status}.json",
        )
        write_json(output_path, payload)
        output_paths.append(str(output_path))
    print("\n".join(output_paths))


if __name__ == "__main__":
    main()
