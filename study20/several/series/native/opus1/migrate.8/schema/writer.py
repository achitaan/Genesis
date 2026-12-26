"""Writes a schema in standard form."""

from schema.model import Column, Schema, Table


def _column_line(column: Column) -> str:
    parts = [column.name, column.type]
    if column.is_key:
        parts.append("key")
    if column.is_null:
        parts.append("null")
    if column.default:
        parts.append(f"default {column.default}")
    if column.reference_table:
        parts.append(f"-> {column.reference()}")
    if column.note:
        parts.append(f"note {column.note}")
    return " ".join(parts)


def _table_lines(table: Table) -> list[str]:
    note = f" note {table.note}" if table.note else ""
    lines = [f"table {table.name}{note}"]
    for column in table.columns:
        lines.append(f"  {_column_line(column)}")
    if table.has_key_line():
        lines.append(f"  key {', '.join(table.key_columns())}")
    for index in table.indexes:
        lines.append(f"  {index.kind()} {', '.join(index.columns)}")
    return lines


def format_schema(schema: Schema) -> list[str]:
    lines: list[str] = []
    for table in schema.tables:
        if lines:
            lines.append("")
        lines.extend(_table_lines(table))
    return lines
