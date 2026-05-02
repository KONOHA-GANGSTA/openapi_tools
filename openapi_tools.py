"""Shared OpenAPI parsing helpers for CLI generators.

This module loads OpenAPI specs, resolves local references, flattens schemas
into markdown table rows, and builds synthetic JSON payload examples.
"""

from __future__ import annotations

import copy
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

try:
    import yaml
except ModuleNotFoundError:  # pragma: no cover - depends on local environment
    yaml = None


HTTP_METHODS = ("get", "post", "put", "patch", "delete", "options", "head", "trace")
JSON_TYPE_PRIORITY = {
    "string": 0,
    "number": 1,
    "integer": 2,
    "boolean": 3,
    "object": 4,
    "array": 5,
    "null": 6,
}


class OpenAPIError(Exception):
    """Raised when the spec cannot be processed safely."""


def load_spec(spec_path: str) -> Dict[str, Any]:
    path = Path(spec_path)
    raw_text = None
    for encoding in ("utf-8", "utf-8-sig", "cp1251"):
        try:
            raw_text = path.read_text(encoding=encoding)
            break
        except UnicodeDecodeError:
            continue

    if raw_text is None:
        raise OpenAPIError(f"Failed to decode spec: {path}")
    raw_text = raw_text.lstrip("\ufeff")

    suffix = path.suffix.lower()
    try:
        if suffix == ".json":
            data = json.loads(raw_text)
        else:
            if yaml is None:
                raise OpenAPIError(
                    "PyYAML is required to read YAML specs. Install dependencies from requirements.txt."
                )
            data = yaml.safe_load(raw_text)
    except Exception as exc:  # pragma: no cover - defensive parse error
        raise OpenAPIError(f"Failed to parse spec: {path}") from exc

    if not isinstance(data, dict):
        raise OpenAPIError("OpenAPI root must be an object")

    if "paths" not in data or not isinstance(data["paths"], dict):
        raise OpenAPIError("Spec does not contain OpenAPI paths")

    return data


def choose_path_and_method(spec: Dict[str, Any]) -> Tuple[str, str]:
    paths = list(spec.get("paths", {}).keys())
    if not paths:
        raise OpenAPIError("Spec does not contain any paths")

    chosen_path = choose_from_list("Choose endpoint URL", paths)
    operation_map = spec["paths"].get(chosen_path, {})
    methods = [name for name in HTTP_METHODS if name in operation_map]
    if not methods:
        raise OpenAPIError(f"No HTTP methods found for path {chosen_path}")

    chosen_method = choose_from_list("Choose HTTP method", [method.upper() for method in methods])
    return chosen_path, chosen_method.lower()


def choose_from_list(prompt: str, options: Sequence[str]) -> str:
    print(prompt)
    for index, option in enumerate(options, start=1):
        print(f"{index}. {option}")

    while True:
        raw = input("Enter number: ").strip()
        if raw.isdigit():
            index = int(raw)
            if 1 <= index <= len(options):
                return options[index - 1]
        print("Invalid selection. Try again.")


def get_operation(spec: Dict[str, Any], path_name: str, method: str) -> Dict[str, Any]:
    try:
        operation = spec["paths"][path_name][method]
    except KeyError as exc:
        raise OpenAPIError(f"Operation {method.upper()} {path_name} not found") from exc

    if not isinstance(operation, dict):
        raise OpenAPIError(f"Operation {method.upper()} {path_name} is invalid")
    return operation


def sanitize_path_for_file(path_name: str) -> str:
    sanitized = path_name.strip("/")
    sanitized = sanitized.replace("/", "__")
    sanitized = re.sub(r"\{([^}]+)\}", r"_\1_", sanitized)
    sanitized = re.sub(r"[^A-Za-z0-9._-]+", "_", sanitized)
    sanitized = sanitized.strip("_")
    return sanitized or "root"


def build_output_path(spec_path: str, path_name: str, method: str, suffix: str) -> Path:
    source = Path(spec_path)
    path_token = sanitize_path_for_file(path_name)
    filename = f"{source.stem}__{method}__{path_token}__{suffix}"
    return source.with_name(filename)


def resolve_local_ref(spec: Dict[str, Any], ref: str) -> Dict[str, Any]:
    if not ref.startswith("#/"):
        raise OpenAPIError(f"Only local refs are supported: {ref}")

    current: Any = spec
    for token in ref[2:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        if not isinstance(current, dict) or token not in current:
            raise OpenAPIError(f"Broken ref: {ref}")
        current = current[token]

    if not isinstance(current, dict):
        raise OpenAPIError(f"Ref target must be an object: {ref}")
    return current


def resolve_schema(spec: Dict[str, Any], schema: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not schema:
        return {}
    if "$ref" in schema:
        resolved = resolve_schema(spec, resolve_local_ref(spec, schema["$ref"]))
        merged = copy.deepcopy(resolved)
        for key, value in schema.items():
            if key != "$ref":
                merged[key] = value
        return merged
    return copy.deepcopy(schema)


def merge_object_schemas(base: Dict[str, Any], extra: Dict[str, Any]) -> Dict[str, Any]:
    result = copy.deepcopy(base)
    result.setdefault("properties", {})
    result.setdefault("required", [])

    result["properties"].update(copy.deepcopy(extra.get("properties", {})))
    result["required"] = sorted(set(result.get("required", [])) | set(extra.get("required", [])))

    for key in ("description", "type", "items", "example", "default", "enum", "nullable", "additionalProperties"):
        if key in extra and key not in result:
            result[key] = copy.deepcopy(extra[key])
    return result


def normalize_schema(spec: Dict[str, Any], schema: Optional[Dict[str, Any]], visited: Optional[set[str]] = None) -> Dict[str, Any]:
    if visited is None:
        visited = set()
    if not schema:
        return {}

    if "$ref" in schema:
        ref = schema["$ref"]
        if ref in visited:
            return {"type": "object"}
        resolved = copy.deepcopy(resolve_local_ref(spec, ref))
        merged = copy.deepcopy(schema)
        del merged["$ref"]
        merged = merge_object_schemas(resolved, merged) if any(key in merged for key in ("properties", "required")) else {**resolved, **merged}
        return normalize_schema(spec, merged, visited | {ref})

    normalized = copy.deepcopy(schema)

    if "allOf" in normalized:
        merged: Dict[str, Any] = {"type": "object", "properties": {}, "required": []}
        for part in normalized.get("allOf", []):
            merged = merge_object_schemas(merged, normalize_schema(spec, part, visited))
        for key, value in normalized.items():
            if key != "allOf":
                merged[key] = value
        normalized = merged

    for key in ("oneOf", "anyOf"):
        if key in normalized:
            normalized[key] = [normalize_schema(spec, option, visited) for option in normalized[key]]

    if "properties" in normalized:
        normalized["properties"] = {
            name: normalize_schema(spec, value, visited)
            for name, value in normalized.get("properties", {}).items()
        }
    if "items" in normalized and isinstance(normalized["items"], dict):
        normalized["items"] = normalize_schema(spec, normalized["items"], visited)
    if isinstance(normalized.get("additionalProperties"), dict):
        normalized["additionalProperties"] = normalize_schema(spec, normalized["additionalProperties"], visited)

    return normalized


def infer_json_type(schema: Dict[str, Any]) -> str:
    explicit = schema.get("type")
    if explicit in JSON_TYPE_PRIORITY:
        return explicit
    if "properties" in schema or "additionalProperties" in schema or "allOf" in schema:
        return "object"
    if "items" in schema:
        return "array"
    for key in ("oneOf", "anyOf"):
        options = schema.get(key, [])
        inferred = [infer_json_type(option) for option in options if infer_json_type(option)]
        unique = sorted(set(inferred), key=lambda item: JSON_TYPE_PRIORITY.get(item, 999))
        if len(unique) == 1:
            return unique[0]
        if unique:
            return unique[0]
    return ""


def multiplicity_token(is_required: bool, schema: Dict[str, Any]) -> str:
    is_array = infer_json_type(schema) == "array"
    if is_array and is_required:
        return "[1-N]"
    if is_array and not is_required:
        return "[0-N]"
    if is_required:
        return "[1]"
    return "[0-1]"


def collect_parameters(spec: Dict[str, Any], path_name: str, method: str) -> List[Dict[str, Any]]:
    path_item = spec.get("paths", {}).get(path_name, {})
    operation = get_operation(spec, path_name, method)
    combined: Dict[Tuple[str, str], Dict[str, Any]] = {}

    for group in (path_item.get("parameters", []), operation.get("parameters", [])):
        for param in group:
            resolved = resolve_schema(spec, param)
            if not isinstance(resolved, dict):
                continue
            key = (resolved.get("name", ""), resolved.get("in", ""))
            combined[key] = resolved

    return list(combined.values())


def get_request_body_schema(spec: Dict[str, Any], operation: Dict[str, Any]) -> Tuple[Dict[str, Any], Optional[str], bool]:
    body = operation.get("requestBody")
    if not body:
        return {}, None, False

    resolved_body = resolve_schema(spec, body)
    content_type, content_schema = pick_content_schema(spec, resolved_body.get("content", {}))
    required = bool(resolved_body.get("required"))
    return content_schema, content_type, required


def pick_content_schema(spec: Dict[str, Any], content: Dict[str, Any]) -> Tuple[Optional[str], Dict[str, Any]]:
    if not content:
        return None, {}

    preferred = None
    if "application/json" in content:
        preferred = "application/json"
    else:
        for content_type in content:
            if content_type.endswith("+json"):
                preferred = content_type
                break
    if preferred is None:
        preferred = next(iter(content))

    media = content.get(preferred, {})
    schema = resolve_schema(spec, media.get("schema"))
    return preferred, normalize_schema(spec, schema)


def get_response_schemas(spec: Dict[str, Any], operation: Dict[str, Any]) -> List[Tuple[str, Dict[str, Any], Optional[str]]]:
    responses = operation.get("responses", {})
    ordered_statuses = sort_response_codes(responses.keys())
    result: List[Tuple[str, Dict[str, Any], Optional[str]]] = []

    for status in ordered_statuses:
        response = resolve_schema(spec, responses.get(status))
        content_type, schema = pick_content_schema(spec, response.get("content", {}))
        result.append((status, schema, content_type))

    return result


def sort_response_codes(statuses: Iterable[str]) -> List[str]:
    def sort_key(value: str) -> Tuple[int, str]:
        if value.isdigit():
            return (int(value), value)
        if re.fullmatch(r"[1-5]XX", value.upper()):
            return (int(value[0]) * 100, value)
        return (9999, value)

    return sorted(statuses, key=sort_key)


def build_headers_rows(spec: Dict[str, Any], path_name: str, method: str) -> List[List[str]]:
    rows: List[List[str]] = []
    for parameter in collect_parameters(spec, path_name, method):
        if parameter.get("in") != "header":
            continue
        schema = normalize_schema(spec, resolve_schema(spec, parameter.get("schema")))
        token = multiplicity_token(bool(parameter.get("required")), schema)
        rows.append(
            [
                str(parameter.get("name", "")),
                infer_json_type(schema),
                token,
                str(parameter.get("description", "")),
                token,
            ]
        )
    return rows


def build_params_rows(spec: Dict[str, Any], path_name: str, method: str) -> List[List[str]]:
    rows: List[List[str]] = []
    operation = get_operation(spec, path_name, method)

    for parameter in collect_parameters(spec, path_name, method):
        if parameter.get("in") != "query":
            continue
        schema = normalize_schema(spec, resolve_schema(spec, parameter.get("schema")))
        token = multiplicity_token(bool(parameter.get("required")), schema)
        rows.append(
            [
                str(parameter.get("name", "")),
                infer_json_type(schema),
                token,
                str(parameter.get("description", "")),
                token,
            ]
        )

    body_schema, _, body_required = get_request_body_schema(spec, operation)
    if body_schema:
        rows.extend(
            flatten_schema_rows(
                spec,
                body_schema,
                body_required,
                first_column_name="Параметр",
                root_name="body",
            )
        )

    return rows


def build_response_tables(spec: Dict[str, Any], path_name: str, method: str) -> List[Tuple[str, List[List[str]]]]:
    operation = get_operation(spec, path_name, method)
    tables: List[Tuple[str, List[List[str]]]] = []

    for status, schema, _content_type in get_response_schemas(spec, operation):
        rows = (
            flatten_schema_rows(
                spec,
                schema,
                True,
                first_column_name="Элемент",
                include_examples=True,
                root_name="response",
            )
            if schema
            else []
        )
        tables.append((status, rows))
    return tables


def flatten_schema_rows(
    spec: Dict[str, Any],
    schema: Dict[str, Any],
    is_required: bool,
    first_column_name: str,
    include_examples: bool = False,
    path_prefix: str = "",
    root_name: str = "",
) -> List[List[str]]:
    normalized = normalize_schema(spec, schema)
    rows: List[List[str]] = []
    current_type = infer_json_type(normalized)
    current_name = path_prefix

    if current_name:
        rows.append(build_schema_row(current_name, normalized, is_required, include_examples))
    elif root_name and (
        current_type in ("array", "string", "number", "integer", "boolean", "null")
        or (current_type == "object" and not normalized.get("properties") and not normalized.get("additionalProperties"))
    ):
        rows.append(build_schema_row(root_name, normalized, is_required, include_examples))

    if current_type == "object":
        required_names = set(normalized.get("required", []))
        for prop_name, prop_schema in normalized.get("properties", {}).items():
            child_path = f"{path_prefix}.{prop_name}" if path_prefix else prop_name
            rows.extend(
                flatten_schema_rows(
                    spec,
                    prop_schema,
                    prop_name in required_names,
                    first_column_name,
                    include_examples=include_examples,
                    path_prefix=child_path,
                    root_name=root_name,
                )
            )
        additional = normalized.get("additionalProperties")
        if isinstance(additional, dict):
            child_path = f"{path_prefix}.{{key}}" if path_prefix else "{key}"
            rows.extend(
                flatten_schema_rows(
                    spec,
                    additional,
                    False,
                    first_column_name,
                    include_examples=include_examples,
                    path_prefix=child_path,
                    root_name=root_name,
                )
            )
        return rows

    if current_type == "array":
        items = normalized.get("items", {})
        item_path = f"{path_prefix}[]" if path_prefix else "[]"
        item_type = infer_json_type(items)
        if item_type in ("object", "array"):
            rows.extend(
                flatten_schema_rows(
                    spec,
                    items,
                    True,
                    first_column_name,
                    include_examples=include_examples,
                    path_prefix=item_path,
                    root_name=root_name,
                )
            )
        else:
            rows.append(build_schema_row(item_path, items, True, include_examples))
        return rows

    for key in ("oneOf", "anyOf"):
        options = normalized.get(key)
        if not options:
            continue
        chosen = options[0]
        rows.extend(
            flatten_schema_rows(
                spec,
                chosen,
                is_required,
                first_column_name,
                include_examples=include_examples,
                path_prefix=path_prefix,
                root_name=root_name,
            )
        )
        return deduplicate_rows(rows)

    return rows


def deduplicate_rows(rows: List[List[str]]) -> List[List[str]]:
    seen = set()
    unique_rows = []
    for row in rows:
        key = tuple(row)
        if key in seen:
            continue
        seen.add(key)
        unique_rows.append(row)
    return unique_rows


def build_schema_row(name: str, schema: Dict[str, Any], is_required: bool, include_examples: bool) -> List[str]:
    row = [
        name,
        infer_json_type(schema),
        multiplicity_token(is_required, schema),
        str(schema.get("description", "")),
    ]
    if include_examples:
        row.append(stringify_example(extract_example(schema)))
    else:
        row.append(multiplicity_token(is_required, schema))
    return row


def extract_example(schema: Dict[str, Any]) -> Any:
    if "example" in schema:
        return schema["example"]
    examples = schema.get("examples")
    if isinstance(examples, list) and examples:
        return examples[0]
    if isinstance(examples, dict) and examples:
        first = next(iter(examples.values()))
        if isinstance(first, dict) and "value" in first:
            return first["value"]
        return first
    if "default" in schema:
        return schema["default"]
    return synthetic_example(schema)


def synthetic_example(schema: Dict[str, Any]) -> Any:
    schema_type = infer_json_type(schema)

    if "enum" in schema and schema["enum"]:
        return schema["enum"][0]
    if schema_type == "string":
        fmt = schema.get("format")
        if fmt == "date-time":
            return "2026-01-01T00:00:00Z"
        if fmt == "date":
            return "2026-01-01"
        return "string"
    if schema_type == "integer":
        return 0
    if schema_type == "number":
        return 0.0
    if schema_type == "boolean":
        return True
    if schema_type == "null":
        return None
    if schema_type == "array":
        items = schema.get("items", {})
        return [synthetic_example(items)]
    if schema_type == "object":
        result: Dict[str, Any] = {}
        for name, prop_schema in schema.get("properties", {}).items():
            result[name] = extract_example(prop_schema)
        additional = schema.get("additionalProperties")
        if isinstance(additional, dict):
            result["additionalProp1"] = extract_example(additional)
        return result
    for key in ("oneOf", "anyOf"):
        options = schema.get(key)
        if options:
            return extract_example(options[0])
    return {}


def stringify_example(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=_json_default)
    return str(value)


def _json_default(value: Any) -> str:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def build_request_example(spec: Dict[str, Any], path_name: str, method: str) -> Any:
    operation = get_operation(spec, path_name, method)
    schema, _content_type, _required = get_request_body_schema(spec, operation)
    if not schema:
        return {}
    return extract_example(schema)


def build_response_examples(spec: Dict[str, Any], path_name: str, method: str) -> List[Tuple[str, Any]]:
    operation = get_operation(spec, path_name, method)
    examples: List[Tuple[str, Any]] = []
    for status, schema, _content_type in get_response_schemas(spec, operation):
        examples.append((status, extract_example(schema) if schema else None))
    return examples


def render_markdown_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    escaped_headers = [escape_markdown_cell(value) for value in headers]
    lines = [
        "| " + " | ".join(escaped_headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        escaped_row = [escape_markdown_cell(str(value)) for value in row]
        lines.append("| " + " | ".join(escaped_row) + " |")
    return "\n".join(lines)


def escape_markdown_cell(value: str) -> str:
    return value.replace("\n", "<br>").replace("|", "\\|")


def write_text(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default), encoding="utf-8")
