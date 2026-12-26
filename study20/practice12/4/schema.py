"""Schema-driven JSON validator.

Commands (one per line, read from stdin; lines starting with '#' are ignored):

    schema NAME JSON     register a schema under NAME
    data NAME JSON       register a document under NAME
    validate SCHEMA DOC  validate a registered document
    check SCHEMA JSON    validate an inline JSON value
    show NAME            pretty print a registered schema
    drop NAME            remove a schema
    list                 list schemas and documents

Schemas are a subset of JSON Schema: type, enum, const, minimum, maximum,
multipleOf, minLength, maxLength, pattern, items, minItems, maxItems,
uniqueItems, properties, required, additionalProperties, anyOf, allOf, not,
and {"$ref": "#NAME"} for referring to another registered schema.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

MAX_DEPTH = 50

TYPE_CHECKS: dict[str, Callable[[Any], bool]] = {
    "null": lambda v: v is None,
    "boolean": lambda v: isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "string": lambda v: isinstance(v, str),
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
}


class SchemaError(Exception):
    """Raised when a schema itself is malformed."""


class CommandError(Exception):
    """Raised for a command that cannot be carried out."""


@dataclass(frozen=True)
class Violation:
    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}: {self.message}"


def type_name(value: Any) -> str:
    for name in ("null", "boolean", "integer", "number", "string", "array", "object"):
        if TYPE_CHECKS[name](value):
            return name
    return type(value).__name__


def canonical(value: Any) -> str:
    """Stable encoding used for equality that distinguishes 1 from true."""
    return json.dumps(value, sort_keys=True)


KeywordCheck = Callable[["Validator", Any, Any, dict, str, int], Iterator[Violation]]
KEYWORDS: dict[str, tuple[type | tuple[type, ...], KeywordCheck]] = {}


def keyword(
    name: str, argument_type: type | tuple[type, ...]
) -> Callable[[KeywordCheck], KeywordCheck]:
    """Register a keyword along with the Python type its argument must have."""

    def register(func: KeywordCheck) -> KeywordCheck:
        KEYWORDS[name] = (argument_type, func)
        return func

    return register


class Validator:
    def __init__(self, registry: dict[str, dict]) -> None:
        self.registry = registry

    def validate(
        self, value: Any, schema: Any, path: str = "$", depth: int = 0
    ) -> Iterator[Violation]:
        if depth > MAX_DEPTH:
            raise SchemaError("schema recursion is too deep")
        if not isinstance(schema, dict):
            raise SchemaError(f"schema at {path} must be an object")
        if "$ref" in schema:
            yield from self.validate(value, self.resolve(schema["$ref"]), path, depth + 1)
            return
        for name, argument in schema.items():
            if name not in KEYWORDS:
                raise SchemaError(f"unknown keyword '{name}'")
            argument_type, check = KEYWORDS[name]
            if not isinstance(argument, argument_type):
                raise SchemaError(f"wrong kind of argument for '{name}'")
            yield from check(self, value, argument, schema, path, depth)

    def resolve(self, ref: Any) -> dict:
        if not isinstance(ref, str) or not ref.startswith("#"):
            raise SchemaError("$ref must look like '#NAME'")
        try:
            return self.registry[ref[1:]]
        except KeyError:
            raise SchemaError(f"unresolved reference '{ref}'") from None

    def accepts(self, value: Any, schema: Any, depth: int) -> bool:
        return next(self.validate(value, schema, depth=depth + 1), None) is None


@keyword("type", (str, list))
def check_type(validator, value, expected, schema, path, depth):
    names = expected if isinstance(expected, list) else [expected]
    unknown = [n for n in names if not isinstance(n, str) or n not in TYPE_CHECKS]
    if unknown:
        raise SchemaError(f"unknown type '{unknown[0]}'")
    if not any(TYPE_CHECKS[n](value) for n in names):
        yield Violation(path, f"expected {' or '.join(names)}, got {type_name(value)}")


@keyword("enum", list)
def check_enum(validator, value, options, schema, path, depth):
    if canonical(value) not in {canonical(o) for o in options}:
        listed = ", ".join(json.dumps(o) for o in options)
        yield Violation(path, f"value must be one of {listed}")


@keyword("const", object)
def check_const(validator, value, expected, schema, path, depth):
    if canonical(value) != canonical(expected):
        yield Violation(path, f"value must equal {json.dumps(expected)}")


@keyword("minimum", (int, float))
def check_minimum(validator, value, bound, schema, path, depth):
    if TYPE_CHECKS["number"](value) and value < bound:
        yield Violation(path, f"{value} is below the minimum {bound}")


@keyword("maximum", (int, float))
def check_maximum(validator, value, bound, schema, path, depth):
    if TYPE_CHECKS["number"](value) and value > bound:
        yield Violation(path, f"{value} is above the maximum {bound}")


@keyword("multipleOf", (int, float))
def check_multiple(validator, value, step, schema, path, depth):
    if not TYPE_CHECKS["number"](step) or step <= 0:
        raise SchemaError("multipleOf must be a positive number")
    if TYPE_CHECKS["number"](value):
        quotient = value / step
        if abs(quotient - round(quotient)) > 1e-9:
            yield Violation(path, f"{value} is not a multiple of {step}")


@keyword("minLength", int)
def check_min_length(validator, value, bound, schema, path, depth):
    if isinstance(value, str) and len(value) < bound:
        yield Violation(path, f"string is shorter than {bound}")


@keyword("maxLength", int)
def check_max_length(validator, value, bound, schema, path, depth):
    if isinstance(value, str) and len(value) > bound:
        yield Violation(path, f"string is longer than {bound}")


@keyword("pattern", str)
def check_pattern(validator, value, pattern, schema, path, depth):
    try:
        regex = re.compile(pattern)
    except (re.error, TypeError) as exc:
        raise SchemaError(f"bad pattern: {exc}") from None
    if isinstance(value, str) and not regex.search(value):
        yield Violation(path, f"string does not match /{pattern}/")


@keyword("items", dict)
def check_items(validator, value, item_schema, schema, path, depth):
    if isinstance(value, list):
        for index, item in enumerate(value):
            yield from validator.validate(item, item_schema, f"{path}[{index}]", depth + 1)


@keyword("minItems", int)
def check_min_items(validator, value, bound, schema, path, depth):
    if isinstance(value, list) and len(value) < bound:
        yield Violation(path, f"needs at least {bound} items, has {len(value)}")


@keyword("maxItems", int)
def check_max_items(validator, value, bound, schema, path, depth):
    if isinstance(value, list) and len(value) > bound:
        yield Violation(path, f"allows at most {bound} items, has {len(value)}")


@keyword("uniqueItems", bool)
def check_unique(validator, value, required, schema, path, depth):
    if not required or not isinstance(value, list):
        return
    seen: dict[str, int] = {}
    for index, item in enumerate(value):
        key = canonical(item)
        if key in seen:
            yield Violation(f"{path}[{index}]", f"duplicates item {seen[key]}")
        else:
            seen[key] = index


@keyword("properties", dict)
def check_properties(validator, value, properties, schema, path, depth):
    if isinstance(value, dict):
        for name, subschema in properties.items():
            if name in value:
                yield from validator.validate(value[name], subschema, f"{path}.{name}", depth + 1)


@keyword("required", list)
def check_required(validator, value, names, schema, path, depth):
    if isinstance(value, dict):
        for name in names:
            if not isinstance(name, str):
                raise SchemaError("required names must be strings")
            if name not in value:
                yield Violation(path, f"missing required property '{name}'")


@keyword("additionalProperties", (bool, dict))
def check_additional(validator, value, rule, schema, path, depth):
    if not isinstance(value, dict):
        return
    extras = [k for k in value if k not in schema.get("properties", {})]
    for name in extras:
        if rule is False:
            yield Violation(path, f"unexpected property '{name}'")
        elif isinstance(rule, dict):
            yield from validator.validate(value[name], rule, f"{path}.{name}", depth + 1)


@keyword("anyOf", list)
def check_any_of(validator, value, options, schema, path, depth):
    if not any(validator.accepts(value, o, depth) for o in options):
        yield Violation(path, f"matches none of the {len(options)} alternatives")


@keyword("allOf", list)
def check_all_of(validator, value, parts, schema, path, depth):
    for part in parts:
        yield from validator.validate(value, part, path, depth + 1)


@keyword("not", dict)
def check_not(validator, value, forbidden, schema, path, depth):
    if validator.accepts(value, forbidden, depth):
        yield Violation(path, "value matches a forbidden schema")


def parse_json(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise CommandError(f"invalid JSON at column {exc.colno}: {exc.msg}") from None


class Session:
    def __init__(self) -> None:
        self.schemas: dict[str, dict] = {}
        self.documents: dict[str, Any] = {}
        self.validator = Validator(self.schemas)
        self.passed = 0
        self.failed = 0

    def execute(self, line: str) -> list[str]:
        command, _, rest = line.partition(" ")
        rest = rest.strip()
        handler = getattr(self, f"cmd_{command}", None)
        if handler is None:
            raise CommandError(f"unknown command '{command}'")
        return handler(rest)

    @staticmethod
    def split_name(rest: str) -> tuple[str, str]:
        name, _, body = rest.partition(" ")
        if not name or not body.strip():
            raise CommandError("expected a name followed by a value")
        return name, body.strip()

    def lookup(self, table: dict[str, Any], kind: str, name: str) -> Any:
        if name not in table:
            raise CommandError(f"no {kind} named '{name}'")
        return table[name]

    def cmd_schema(self, rest: str) -> list[str]:
        name, body = self.split_name(rest)
        schema = parse_json(body)
        if not isinstance(schema, dict):
            raise CommandError("a schema must be a JSON object")
        verb = "replaced" if name in self.schemas else "defined"
        self.schemas[name] = schema
        return [f"{verb} schema {name}"]

    def cmd_data(self, rest: str) -> list[str]:
        name, body = self.split_name(rest)
        self.documents[name] = parse_json(body)
        return [f"stored {type_name(self.documents[name])} {name}"]

    def cmd_validate(self, rest: str) -> list[str]:
        parts = rest.split()
        if len(parts) != 2:
            raise CommandError("usage: validate SCHEMA DOC")
        schema = self.lookup(self.schemas, "schema", parts[0])
        document = self.lookup(self.documents, "document", parts[1])
        return self.report(f"{parts[1]} against {parts[0]}", document, schema)

    def cmd_check(self, rest: str) -> list[str]:
        name, body = self.split_name(rest)
        schema = self.lookup(self.schemas, "schema", name)
        return self.report(f"inline against {name}", parse_json(body), schema)

    def report(self, label: str, value: Any, schema: dict) -> list[str]:
        violations = list(self.validator.validate(value, schema))
        if not violations:
            self.passed += 1
            return [f"{label}: valid"]
        self.failed += 1
        header = f"{label}: {len(violations)} violation(s)"
        return [header, *(f"  {v}" for v in violations)]

    def cmd_show(self, rest: str) -> list[str]:
        schema = self.lookup(self.schemas, "schema", rest)
        return json.dumps(schema, indent=2, sort_keys=True).splitlines()

    def cmd_drop(self, rest: str) -> list[str]:
        self.lookup(self.schemas, "schema", rest)
        del self.schemas[rest]
        return [f"dropped schema {rest}"]

    def cmd_list(self, rest: str) -> list[str]:
        return [
            "schemas: " + (", ".join(sorted(self.schemas)) or "(none)"),
            "documents: " + (", ".join(sorted(self.documents)) or "(none)"),
        ]


def main() -> None:
    session = Session()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            output = session.execute(line)
        except CommandError as exc:
            output = [f"line {number}: error: {exc}"]
        except SchemaError as exc:
            output = [f"line {number}: schema error: {exc}"]
        print("\n".join(output))
    print(f"summary: {session.passed} valid, {session.failed} invalid")


if __name__ == "__main__":
    main()
