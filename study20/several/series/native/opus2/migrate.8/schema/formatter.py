"""Writes a schema in standard form."""
from schema.model import Column, Schema


def column_line(column: Column) -> str:
    words = [column.name, column.kind]
    if column.key:
        words.append("key")
    if column.null:
        words.append("null")
    if column.default != "":
        words.append("default " + column.default)
    if column.ref_table != "":
        words.append("-> " + column.reference())
    if column.note != "":
        words.append("note " + column.note)
    return "  " + " ".join(words) + "\n"


def format_schema(schema: Schema) -> str:
    blocks: list[str] = []
    for table in schema.tables:
        text = "table " + table.name
        if table.note != "":
            text += " note " + table.note
        text += "\n"
        for column in table.columns:
            text += column_line(column)
        for key_line in table.key_lines:
            text += "  key " + ", ".join(key_line.columns) + "\n"
        for index in table.indexes:
            word = "unique" if index.unique else "index"
            text += "  " + word + " " + ", ".join(index.columns) + "\n"
        blocks.append(text)
    return "\n".join(blocks)
