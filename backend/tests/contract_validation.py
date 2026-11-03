"""Minimal JSON Schema validator for the shared contract tests.

The environment intentionally has no ``jsonschema`` package installed, so this
module implements only the keyword subset used by the RESQNET contracts:
``$ref`` (file + JSON pointer), ``type``, ``enum``, ``const``, ``required``,
``properties``, ``additionalProperties``, ``items``, ``minItems``,
``minLength``, ``maxLength``, ``pattern``, ``minimum``, and ``maximum``.

It is not a general-purpose validator and does not implement ``format``
assertions; timestamps are separately checked in the API tests.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


CONTRACTS_DIR = Path(__file__).resolve().parents[2] / "shared" / "contracts"

_CACHE: dict[Path, dict[str, Any]] = {}


def load_contract(name: str) -> dict[str, Any]:
    path = CONTRACTS_DIR / name
    if path not in _CACHE:
        _CACHE[path] = json.loads(path.read_text(encoding="utf-8"))
    return _CACHE[path]


def validate(instance: Any, schema_name: str) -> None:
    schema = load_contract(schema_name)
    _validate(instance, schema, CONTRACTS_DIR / schema_name, "")


def _validate(instance: Any, schema: dict[str, Any], base: Path, path: str) -> None:
    if "$ref" in schema:
        target_schema, target_base = _resolve_ref(schema["$ref"], base)
        _validate(instance, target_schema, target_base, path)
        return

    if "type" in schema:
        expected = schema["type"]
        allowed = expected if isinstance(expected, list) else [expected]
        if not any(_matches_type(instance, name) for name in allowed):
            _fail(path, f"expected type {allowed!r}, got {type(instance).__name__}")

    if "const" in schema and instance != schema["const"]:
        _fail(path, f"expected constant {schema['const']!r}, got {instance!r}")

    if "enum" in schema and instance not in schema["enum"]:
        _fail(path, f"value {instance!r} is not one of {schema['enum']!r}")

    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                _fail(path, f"missing required property {key!r}")
        properties = schema.get("properties", {})
        for key, value in instance.items():
            if key in properties:
                _validate(value, properties[key], base, f"{path}.{key}")
                continue
            additional = schema.get("additionalProperties", True)
            if additional is False:
                _fail(path, f"unexpected property {key!r}")
            elif isinstance(additional, dict):
                _validate(value, additional, base, f"{path}.{key}")

    if isinstance(instance, list):
        if len(instance) < schema.get("minItems", 0):
            _fail(path, f"expected at least {schema['minItems']} items")
        if "items" in schema:
            for index, value in enumerate(instance):
                _validate(value, schema["items"], base, f"{path}[{index}]")

    if isinstance(instance, str):
        if len(instance) < schema.get("minLength", 0):
            _fail(path, f"string shorter than {schema['minLength']}")
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            _fail(path, f"string longer than {schema['maxLength']}")
        if "pattern" in schema and re.search(schema["pattern"], instance) is None:
            _fail(path, f"string does not match {schema['pattern']!r}")

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            _fail(path, f"number below minimum {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            _fail(path, f"number above maximum {schema['maximum']}")


def _resolve_ref(ref: str, base: Path) -> tuple[dict[str, Any], Path]:
    file_part, _, fragment = ref.partition("#")
    target_path = (base.parent / file_part).resolve() if file_part else base
    target = load_contract(target_path.name) if target_path.name else json.loads(base.read_text())
    if fragment:
        node: Any = target
        for part in fragment.lstrip("/").split("/"):
            if not part:
                continue
            node = node[part]
        if not isinstance(node, dict):
            raise AssertionError(f"$ref {ref!r} does not point to a schema object")
        return node, target_path
    return target, target_path


def _matches_type(value: Any, name: str) -> bool:
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "string":
        return isinstance(value, str)
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if name == "boolean":
        return isinstance(value, bool)
    if name == "null":
        return value is None
    raise AssertionError(f"unsupported JSON Schema type {name!r}")


def _fail(path: str, message: str) -> None:
    raise AssertionError(f"{path or '$'}: {message}")
