"""Does a reply match the JSON schema the application asked for?

A small part of JSON Schema, with no extra dependency: `type`, `properties`, `required`,
`additionalProperties` (true or false), `items`, and `enum`, plus `title`, `description`, and
`$schema`, which change nothing. A schema with any other keyword is refused at startup, so a
rule can't be ignored without anyone noticing. For full JSON Schema, add a check that uses
a library such as `jsonschema`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

SCHEMA_MISMATCH = "schema_mismatch"

_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "null": (type(None),),
}
_KEYWORDS = {
    "type",
    "properties",
    "required",
    "additionalProperties",
    "items",
    "enum",
    "title",
    "description",
    "$schema",
}
_FENCE = re.compile(r"\A```(?:json)?[ \t]*\n(?P<body>.*)\n```\Z", re.DOTALL)


def check_schema(schema: Any, where: str = "schema") -> None:
    """Raise ValueError if `schema` uses anything this module doesn't check."""
    if not isinstance(schema, dict):
        raise ValueError(f"{where} must be a mapping")
    unknown = sorted(set(schema) - _KEYWORDS)
    if unknown:
        raise ValueError(f"{where}: keywords not supported: {', '.join(unknown)}")
    kinds = schema.get("type")
    names = [kinds] if isinstance(kinds, str) else kinds
    if kinds is not None and (
        not isinstance(names, list) or not names or not all(n in _TYPES for n in names)
    ):
        raise ValueError(f"{where}: type must be one of {sorted(_TYPES)}, or a list of them")
    properties = schema.get("properties", {})
    if not isinstance(properties, dict):
        raise ValueError(f"{where}: properties must be a mapping")
    for name, part in properties.items():
        check_schema(part, f"{where}.{name}")
    required = schema.get("required", [])
    if not isinstance(required, list) or not all(isinstance(n, str) for n in required):
        raise ValueError(f"{where}: required must list names")
    if not isinstance(schema.get("additionalProperties", True), bool):
        raise ValueError(f"{where}: additionalProperties must be true or false")
    if "items" in schema:
        check_schema(schema["items"], f"{where}[]")
    if "enum" in schema and (not isinstance(schema["enum"], list) or not schema["enum"]):
        raise ValueError(f"{where}: enum must list values")


def reply_matches(text: str, schema: Mapping[str, Any]) -> bool:
    """True if the whole reply is JSON that matches. One ```json fence around it is allowed."""
    fenced = _FENCE.match(text.strip())
    try:
        value = json.loads(fenced["body"] if fenced else text, parse_constant=_no_constant)
    except (ValueError, RecursionError):
        return False
    return matches(value, schema)


def matches(value: Any, schema: Mapping[str, Any]) -> bool:
    kinds = schema.get("type")
    if kinds is not None:
        names = [kinds] if isinstance(kinds, str) else kinds
        if not any(_is(value, name) for name in names):
            return False
    if "enum" in schema and not any(_same(value, option) for option in schema["enum"]):
        return False
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        if any(name not in value for name in schema.get("required", [])):
            return False
        if schema.get("additionalProperties", True) is False and set(value) - set(properties):
            return False
        if not all(
            matches(value[name], part) for name, part in properties.items() if name in value
        ):
            return False
    if isinstance(value, list) and "items" in schema:
        return all(matches(item, schema["items"]) for item in value)
    return True


def _is(value: Any, name: str) -> bool:
    # In JSON, true is not a number, and 1.0 is not an integer here.
    if isinstance(value, bool):
        return name == "boolean"
    return isinstance(value, _TYPES[name])


def _same(value: Any, option: Any) -> bool:
    numbers = (int, float)
    if isinstance(value, numbers) and isinstance(option, numbers):
        return isinstance(value, bool) == isinstance(option, bool) and value == option
    return type(value) is type(option) and value == option


def _no_constant(name: str) -> Any:
    raise ValueError(f"{name} is not JSON")
