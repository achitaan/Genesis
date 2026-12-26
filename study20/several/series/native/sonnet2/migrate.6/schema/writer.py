"""Writes a schema in standard form."""

from schema.model import Column, Index, Schema, Table


def format_schema(schema: Schema) -> str:
    return "\n".join([format_table(table) for table in schema.tables])


def format_table(table: Table) -> str:
    first = "table " + table.name
    if table.note != "":
        first += " note " + table.note
    lines = [first]
    for column in table.columns:
        lines.append("  " + format_column(column))
    for key_line in table.key_lines:
        lines.append("  key " + ", ".join(key_line.columns))
    for index in table.indexes:
        lines.append("  " + format_index(index))
    return "\n".join(lines) + "\n"


def format_column(column: Column) -> str:
    words = [column.name, column.type]
    if column.key:
        words.append("key")
    if column.null:
        words.append("null")
    if column.default != "":
        words.append("default " + column.default)
    if column.reference is not None:
        words.append("-> " + column.reference.table + "." + column.reference.column)
    if column.note != "":
        words.append("note " + column.note)
    return " ".join(words)


def format_index(index: Index) -> str:
    keyword = "unique " if index.unique else "index "
    return keyword + ", ".join(index.columns)
