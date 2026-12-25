"""Reading the lines of a schema file."""

import re

from schema.model import Column, Reference, Schema, Table, Type

NAME = "[a-z][a-z0-9_]*"

_SIZE = "[1-9][0-9]*"
_NAME = re.compile(NAME)
_TABLE = re.compile(f"table +({NAME})(?: +was +({NAME}))?")
_INDEX = re.compile(r"(index|unique) +(.*)")
_COLUMN = re.compile(f"({NAME}) +([^ ]+)(.*)")
_TYPE = re.compile(rf"int|bigint|bool|text|date|timestamp|varchar\({_SIZE}\)|decimal\({_SIZE},(?:0|{_SIZE})\)")
_MODIFIER = re.compile(
    rf"""[ ]+(?:
        (?P<key>key)
      | (?P<null>null)
      | (?P<unique>unique)
      | default[ ]+(?P<default>-?[0-9]+(?:\.[0-9]+)?|true|false|'(?:[^']|'')*')
      | ->[ ]+(?P<reference>{NAME}\.{NAME})
      | was[ ]+(?P<was>{NAME})
    )(?=[ ]|\Z)""",
    re.VERBOSE,
)
_NEVER_A_COLUMN = ("table", "index", "unique")
MAX_VARCHAR = 9999
MAX_PRECISION = 38


class SchemaSyntaxError(Exception):
    def __init__(self, line):
        super().__init__(f"syntax error in line {line}")
        self.line = line


def parse_schema(text):
    """The schema of a text, checked only for the form of its lines."""
    schema = Schema()
    for number, line in enumerate(text.split("\n"), 1):
        line = line.replace("\t", " ").strip(" \r\f\v")
        if line and not line.startswith("#") and not _parse_line(schema, line, number):
            raise SchemaSyntaxError(number)
    return schema


def _parse_line(schema, line, number):
    """Add a line to the schema; False if it is wrong."""
    if match := _TABLE.fullmatch(line):
        schema.tables.append(Table(match[1], number, was=match[2]))
        return True
    if not schema.tables:
        return False
    table = schema.tables[-1]
    if match := _INDEX.fullmatch(line):
        return _parse_index(table, match[1] == "unique", match[2], number)
    return _parse_column(table, line, number)


def _parse_index(table, unique, text, number):
    names = [part.strip(" ") for part in text.split(",")]
    if len(set(names)) < len(names) or not all(_NAME.fullmatch(name) for name in names):
        return False
    table.add_index(unique, names, number)
    return True


def _parse_column(table, line, number):
    match = _COLUMN.fullmatch(line)
    if match is None or match[1] in _NEVER_A_COLUMN:
        return False
    column_type = _parse_type(match[2])
    modifiers = _parse_modifiers(match[3])
    if column_type is None or modifiers is None:
        return False
    is_key, null, unique = (word in modifiers for word in ("key", "null", "unique"))
    if is_key and (null or unique):
        return False
    reference = Reference(*modifiers["reference"].split(".")) if "reference" in modifiers else None
    table.columns.append(
        Column(
            name=match[1],
            type=column_type,
            line=number,
            is_key=is_key,
            null=null,
            default=modifiers.get("default"),
            reference=reference,
            was=modifiers.get("was"),
        )
    )
    if unique:
        table.add_index(True, [match[1]], number)
    return True


def _parse_type(text):
    if not _TYPE.fullmatch(text):
        return None
    name, _, sizes = text.rstrip(")").partition("(")
    if len(sizes) > len("38,38"):  # far too large, whatever the type
        return None
    sizes = tuple(int(size) for size in sizes.split(",")) if sizes else ()
    if name == "varchar" and sizes[0] > MAX_VARCHAR:
        return None
    if name == "decimal" and not sizes[1] <= sizes[0] <= MAX_PRECISION:
        return None
    return Type(name, sizes)


def _parse_modifiers(text):
    """The modifiers by kind, or None if they are wrong or one is given twice."""
    modifiers, position = {}, 0
    while position < len(text):
        match = _MODIFIER.match(text, position)
        if match is None or match.lastgroup in modifiers:
            return None
        modifiers[match.lastgroup] = match[match.lastgroup]
        position = match.end()
    return modifiers
