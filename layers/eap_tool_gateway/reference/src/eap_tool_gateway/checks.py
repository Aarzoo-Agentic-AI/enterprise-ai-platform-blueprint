"""Argument checks: the tool's JSON Schema, then the tool's own rules.

A failed check gives the name of what failed, such as `schema.required` or `to.hosts`, never
the value: arguments are model output and can hold anything, including personal data.
"""

from __future__ import annotations

import copy
import math
import posixpath
import re
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from eap_tool_gateway.config import ArgumentRule

_EMAIL = re.compile(r"[^@\s,;<>\"'()\[\]\\]+@([A-Za-z0-9.-]+)")
# Where object schemas are defined: these are closed. Combinators such as `allOf` and `anyOf`
# only narrow what their object allows, so closing their branches would refuse everything.
_DEFINED_MAP = ("properties", "$defs", "definitions")
_DEFINED_ONE = ("items", "additionalItems")
_DEFINED_MANY = ("prefixItems",)


class SchemaRefused(ValueError):
    """A tool's input schema the gateway won't use. Raised at startup, never per call."""


def closed_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """A copy of the schema in which every object it defines refuses properties it doesn't list.

    Objects are closed where they are defined: the schema itself, and the schemas under
    `properties`, `items`, `prefixItems` and `$defs`. `additionalProperties` set to anything but
    `false` is refused there, and so is a `$ref` outside the schema anywhere: references are
    never fetched.
    """
    if schema.get("type") != "object":
        raise SchemaRefused("an input schema must describe an object")
    closed = copy.deepcopy(schema)
    _local_refs_only(closed)
    _close(closed)
    try:
        Draft202012Validator.check_schema(closed)
    except SchemaError as error:
        raise SchemaRefused(f"not a valid JSON Schema ({error.validator})") from None
    return closed


def _local_refs_only(node: Any) -> None:
    if isinstance(node, list):
        for item in node:
            _local_refs_only(item)
    elif isinstance(node, dict):
        for key in ("$ref", "$dynamicRef"):
            if key in node and not (isinstance(node[key], str) and node[key].startswith("#")):
                raise SchemaRefused("a schema may refer only to its own parts")
        for value in node.values():
            _local_refs_only(value)


def _close(node: Any) -> None:
    if not isinstance(node, dict):
        return
    if node.get("type") == "object" or "properties" in node:
        if node.setdefault("additionalProperties", False) is not False:
            raise SchemaRefused("additionalProperties must be false or absent")
        if node.get("unevaluatedProperties", False) is not False:
            raise SchemaRefused("unevaluatedProperties must be false or absent")
    for key in _DEFINED_MAP:
        children = node.get(key)
        if isinstance(children, dict):
            for child in children.values():
                _close(child)
    for key in _DEFINED_ONE:
        _close(node.get(key))
    for key in _DEFINED_MANY:
        children = node.get(key)
        if isinstance(children, list):
            for child in children:
                _close(child)


class ArgumentChecks:
    """Checks one tool's arguments. Built once per tool, at startup."""

    def __init__(self, schema: dict[str, Any], rules: dict[str, ArgumentRule]) -> None:
        properties = schema.get("properties", {})
        for name in rules:
            if name not in properties:
                raise SchemaRefused(f"a rule names an argument the schema doesn't have: {name}")
        self._validator = Draft202012Validator(closed_schema(schema))
        self._rules = [
            (name, kind, check) for name, rule in rules.items() for kind, check in _checks(rule)
        ]

    def failure(self, arguments: dict[str, Any]) -> str | None:
        """The name of the first check that fails, or None if all pass."""
        errors = sorted(self._validator.iter_errors(arguments), key=lambda e: list(e.path))
        if errors:
            return f"schema.{errors[0].validator}"
        for name, kind, check in self._rules:
            if name in arguments and not _every(arguments[name], check):
                return f"{name}.{kind}"
        return None


def _every(value: Any, check: Callable[[Any], bool]) -> bool:
    # A rule on a list argument applies to each item.
    if isinstance(value, list):
        return all(check(item) for item in value)
    return check(value)


def _checks(rule: ArgumentRule) -> list[tuple[str, Callable[[Any], bool]]]:
    checks: list[tuple[str, Callable[[Any], bool]]] = []
    if rule.hosts is not None:
        hosts = frozenset(rule.hosts)
        checks.append(("hosts", lambda value: host_of(value) in hosts))
    if rule.paths is not None:
        prefixes = rule.paths
        checks.append(("paths", lambda value: under(value, prefixes)))
    if rule.min is not None:
        low = rule.min
        checks.append(("min", lambda value: _number(value) and value >= low))
    if rule.max is not None:
        high = rule.max
        checks.append(("max", lambda value: _number(value) and value <= high))
    if rule.pattern is not None:
        pattern = re.compile(rule.pattern)
        checks.append(
            ("pattern", lambda value: isinstance(value, str) and bool(pattern.fullmatch(value)))
        )
    return checks


def _number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def host_of(value: Any) -> str | None:
    """The host of an `http`/`https` URL, or the domain of one email address; else None."""
    if not isinstance(value, str) or "\\" in value or any(c.isspace() for c in value):
        return None
    if "://" not in value:
        match = _EMAIL.fullmatch(value)
        return match.group(1).lower().rstrip(".") if match else None
    try:
        parts = urlsplit(value)
        host = parts.hostname
        parts.port  # noqa: B018 - raises on a port that isn't a number
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not host or "@" in parts.netloc:
        return None  # a user part, as in `https://example.com@other.example`, is refused
    return host.rstrip(".")


def under(value: Any, prefixes: tuple[str, ...]) -> bool:
    """True if the path, with `..` resolved, is one of the prefixes or inside one."""
    if not isinstance(value, str) or not value.startswith("/") or "\\" in value or "\x00" in value:
        return False
    path = posixpath.normpath(value)
    if path.startswith("//"):
        return False
    for prefix in prefixes:
        root = posixpath.normpath(prefix)
        if path == root or path.startswith(root.rstrip("/") + "/"):
            return True
    return False
