"""Describes a whole schema for its readers, as Markdown or JSON."""

import json

from schema.model import Column, Schema, Table
from schema.words import enum_words, unquoted

COLUMN_HEADINGS = ["Column", "Type", "Key", "Null", "Default", "Refers to", "Note"]


def _table_row(cells: list[str]) -> str:
    return f"| {' | '.join(cells)} |"


def _yes_or_no(value: bool) -> str:
    return "yes" if value else "no"


def _optional_cell(text: str) -> str:
    return text.replace("|", "\\|") if text else "-"


def _column_row(column: Column, key: list[str]) -> str:
    return _table_row(
        [
            column.name,
            column.type,
            _yes_or_no(column.name in key),
            _yes_or_no(column.is_null),
            _optional_cell(column.default),
            _optional_cell(column.reference()),
            _optional_cell(unquoted(column.note)),
        ]
    )


def _users_of(schema: Schema, name: str) -> list[str]:
    """The columns that refer to the table, as TABLE.COLUMN."""
    users: list[str] = []
    for table in schema.tables:
        for column in table.columns:
            if column.reference_table == name:
                users.append(f"{table.name}.{column.name}")
    return users


def _table_section(schema: Schema, table: Table) -> list[str]:
    lines = ["", f"## {table.name}", ""]
    if table.note:
        lines.extend([unquoted(table.note), ""])
    lines.append(_table_row(COLUMN_HEADINGS))
    lines.append(_table_row(["---" for _ in COLUMN_HEADINGS]))
    for column in table.columns:
        lines.append(_column_row(column, table.key_columns()))
    enum_columns = [column for column in table.columns if enum_words(column.type)]
    if enum_columns:
        lines.append("")
    for column in enum_columns:
        lines.append(f"- {column.name} is one of {', '.join(enum_words(column.type))}")
    if table.has_key_line() or table.indexes:
        lines.append("")
    if table.has_key_line():
        lines.append(f"- key: {', '.join(table.key_columns())}")
    for index in table.indexes:
        lines.append(f"- {index.kind()} {index.name()}: {', '.join(index.columns)}")
    users = _users_of(schema, table.name)
    if users:
        lines.extend(["", f"Used by {', '.join(users)}"])
    return lines


def schema_as_markdown(schema: Schema) -> list[str]:
    lines = [f"# Schema: {len(schema.tables)} tables"]
    for table in schema.tables:
        lines.extend(_table_section(schema, table))
    return lines


def schema_as_json(schema: Schema) -> list[str]:
    items = [
        {
            "name": table.name,
            "note": unquoted(table.note),
            "key": table.key_columns(),
            "columns": [
                {
                    "name": column.name,
                    "type": column.type,
                    "values": enum_words(column.type),
                    "key": column.name in table.key_columns(),
                    "null": column.is_null,
                    "default": column.default,
                    "reference": column.reference(),
                    "note": unquoted(column.note),
                }
                for column in table.columns
            ],
            "indexes": [
                {"name": index.name(), "unique": index.is_unique, "columns": index.columns}
                for index in table.indexes
            ],
        }
        for table in schema.tables
    ]
    return [json.dumps(items, indent=2, ensure_ascii=False)]
