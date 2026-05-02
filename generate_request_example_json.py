"""Generate a JSON payload example for one OpenAPI request body.

The script accepts a spec file path, lets the user choose a path and method,
and writes one JSON file with only the request payload example.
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
    build_request_example,
    choose_path_and_method,
    load_spec,
    write_json,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate JSON example for request body.")
    parser.add_argument("spec_path", help="Path to OpenAPI spec (.yaml, .yml, .json)")
    args = parser.parse_args()

    spec = load_spec(args.spec_path)
    path_name, method = choose_path_and_method(spec)
    payload = build_request_example(spec, path_name, method)
    output_path = build_output_path(args.spec_path, path_name, method, "request_example.json")
    write_json(output_path, payload)
    print(output_path)


if __name__ == "__main__":
    main()
