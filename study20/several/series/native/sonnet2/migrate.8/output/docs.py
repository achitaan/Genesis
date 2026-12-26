"""Describes a schema as Markdown or as JSON."""

from output.jsontext import json_list, json_object, json_string
from schema.model import Column, Index, Schema, Table
from schema.words import enum_words, unquote


def docs_as_markdown(schema: Schema) -> str:
    lines = [f"# Schema: {len(schema.tables)} tables"]
    for table in schema.tables:
        lines.extend(table_section(schema, table))
    return "".join([line + "\n" for line in lines])


def table_section(schema: Schema, table: Table) -> list[str]:
    lines = ["", "## " + table.name, ""]
    if table.note != "":
        lines.append(unquote(table.note))
        lines.append("")
    lines.append("| Column | Type | Key | Null | Default | Refers to | Note |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    key = table.key_columns()
    for column in table.columns:
        lines.append(column_row(column, column.name in key))
    enums = [column for column in table.columns if enum_words(column.type)]
    if enums:
        lines.append("")
        for column in enums:
            lines.append(f"- {column.name} is one of {', '.join(enum_words(column.type))}")
    entries: list[str] = []
    for key_line in table.key_lines:
        entries.append("- key: " + ", ".join(key_line.columns))
    for index in table.indexes:
        entries.append(index_line(index))
    if entries:
        lines.append("")
        lines.extend(entries)
    users = referring_columns(schema, table.name)
    if users:
        lines.append("")
        lines.append("Used by " + ", ".join(users))
    return lines


def column_row(column: Column, in_key: bool) -> str:
    note = unquote(column.note) if column.note != "" else ""
    cells = [
        column.name,
        column.type,
        "yes" if in_key else "no",
        "yes" if column.null else "no",
        cell(column.default),
        cell(target_of(column)),
        cell(note),
    ]
    return "| " + " | ".join(cells) + " |"


def cell(text: str) -> str:
    """A text in the table of the columns; `-` stands for nothing."""
    if text == "":
        return "-"
    return text.replace("|", "\\|")


def target_of(column: Column) -> str:
    reference = column.reference
    if reference is None:
        return ""
    return reference.table + "." + reference.column


def index_line(index: Index) -> str:
    keyword = "unique" if index.unique else "index"
    return f"- {keyword} {index.name()}: {', '.join(index.columns)}"


def referring_columns(schema: Schema, name: str) -> list[str]:
    """The columns, as `TABLE.COLUMN`, that refer to the table of this name."""
    found: list[str] = []
    for table in schema.tables:
        for column in table.columns:
            reference = column.reference
            if reference is not None and reference.table == name:
                found.append(table.name + "." + column.name)
    return found


def docs_as_json(schema: Schema) -> str:
    return json_list([table_object(table) for table in schema.tables]) + "\n"


def table_object(table: Table) -> str:
    note = unquote(table.note) if table.note != "" else ""
    key = table.key_columns()
    columns = [column_object(column, column.name in key) for column in table.columns]
    return json_object([
        ("name", json_string(table.name)),
        ("note", json_string(note)),
        ("key", json_list([json_string(name) for name in key])),
        ("columns", json_list(columns)),
        ("indexes", json_list([index_object(index) for index in table.indexes])),
    ])


def json_bool(value: bool) -> str:
    return "true" if value else "false"


def column_object(column: Column, in_key: bool) -> str:
    note = unquote(column.note) if column.note != "" else ""
    return json_object([
        ("name", json_string(column.name)),
        ("type", json_string(column.type)),
        ("values", json_list([json_string(word) for word in enum_words(column.type)])),
        ("key", json_bool(in_key)),
        ("null", json_bool(column.null)),
        ("default", json_string(column.default)),
        ("reference", json_string(target_of(column))),
        ("note", json_string(note)),
    ])


def index_object(index: Index) -> str:
    return json_object([
        ("name", json_string(index.name())),
        ("unique", json_bool(index.unique)),
        ("columns", json_list([json_string(name) for name in index.columns])),
    ])
