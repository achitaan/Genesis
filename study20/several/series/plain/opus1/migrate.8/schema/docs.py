"""Describes a schema for its readers, in markdown and JSON."""

import json

from schema.model import Column, Index, Schema, Table
from schema.words import enum_words, unquoted

HEADINGS = ["Column", "Type", "Key", "Null", "Default", "Refers to", "Note"]
NOTHING = "-"


def _note(quoted: str) -> str:
    return unquoted(quoted) if quoted else ""


def _row(cells: list[str]) -> str:
    return f"| {' | '.join(cells)} |"


def _yes_or_no(condition: bool) -> str:
    return "yes" if condition else "no"


def _escaped(text: str) -> str:
    return text.replace("|", "\\|")


def _column_row(table: Table, column: Column) -> str:
    return _row(
        [
            column.name,
            column.type,
            _yes_or_no(column.name in table.key()),
            _yes_or_no(column.is_null),
            _escaped(column.default) or NOTHING,
            column.reference() or NOTHING,
            _escaped(_note(column.note)) or NOTHING,
        ]
    )


def _index_line(index: Index) -> str:
    kind = "unique" if index.is_unique else "index"
    return f"- {kind} {index.name()}: {', '.join(index.columns)}"


def _users(schema: Schema, name: str) -> list[str]:
    """The columns that refer to the table of this name, as T.C."""
    return [
        f"{table.name}.{column.name}"
        for table in schema.tables
        for column in table.columns
        if column.reference_table == name
    ]


def _table_section(schema: Schema, table: Table) -> list[str]:
    lines = ["", f"## {table.name}", ""]
    if table.note:
        lines.extend([_note(table.note), ""])
    lines.append(_row(HEADINGS))
    lines.append(_row(["---"] * len(HEADINGS)))
    lines.extend([_column_row(table, column) for column in table.columns])
    enums = [column for column in table.columns if enum_words(column.type)]
    if enums:
        lines.append("")
        lines.extend(
            [f"- {column.name} is one of {', '.join(enum_words(column.type))}" for column in enums]
        )
    items = [f"- key: {', '.join(key.columns)}" for key in table.key_lines]
    items.extend([_index_line(index) for index in table.indexes])
    if items:
        lines.extend(["", *items])
    users = _users(schema, table.name)
    if users:
        lines.extend(["", f"Used by {', '.join(users)}"])
    return lines


def schema_as_markdown(schema: Schema) -> list[str]:
    lines = [f"# Schema: {len(schema.tables)} tables"]
    for table in schema.tables:
        lines.extend(_table_section(schema, table))
    return lines


def _column_object(table: Table, column: Column) -> dict[str, object]:
    return {
        "name": column.name,
        "type": column.type,
        "values": enum_words(column.type),
        "key": column.name in table.key(),
        "null": column.is_null,
        "default": column.default,
        "reference": column.reference(),
        "note": _note(column.note),
    }


def _index_object(index: Index) -> dict[str, object]:
    return {"name": index.name(), "unique": index.is_unique, "columns": index.columns}


def schema_as_json(schema: Schema) -> list[str]:
    items = [
        {
            "name": table.name,
            "note": _note(table.note),
            "key": table.key(),
            "columns": [_column_object(table, column) for column in table.columns],
            "indexes": [_index_object(index) for index in table.indexes],
        }
        for table in schema.tables
    ]
    return [json.dumps(items, indent=2, ensure_ascii=False)]
