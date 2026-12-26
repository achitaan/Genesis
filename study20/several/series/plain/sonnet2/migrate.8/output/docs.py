"""Describes a schema, as Markdown or as JSON."""

from output.jsontext import json_bool, json_list, json_object, json_string
from schema.model import Column, Index, Schema, Table
from schema.words import enum_words, unquote

HEADING = [
    "| Column | Type | Key | Null | Default | Refers to | Note |",
    "| --- | --- | --- | --- | --- | --- | --- |",
]


def referred_name(column: Column) -> str:
    """The `TABLE.COLUMN` that a column refers to, or an empty text."""
    if column.reference is None:
        return ""
    return column.reference.table + "." + column.reference.column


def docs_as_markdown(schema: Schema) -> str:
    lines = [f"# Schema: {len(schema.tables)} tables"]
    for table in schema.tables:
        lines += describe_table(schema, table)
    return "".join([line + "\n" for line in lines])


def describe_table(schema: Schema, table: Table) -> list[str]:
    lines = ["", "## " + table.name, ""]
    if table.note != "":
        lines += [unquote(table.note), ""]
    lines += HEADING + [describe_column(table, column) for column in table.columns]
    enums = [
        f"- {column.name} is one of {', '.join(enum_words(column.type))}"
        for column in table.columns
        if enum_words(column.type)
    ]
    if enums:
        lines += [""] + enums
    items = ["- key: " + ", ".join(key_line.columns) for key_line in table.key_lines]
    items += [describe_index(index) for index in table.indexes]
    if items:
        lines += [""] + items
    users = [
        user.name + "." + column.name
        for user in schema.tables
        for column in user.columns
        if column.reference is not None and column.reference.table == table.name
    ]
    if users:
        lines += ["", "Used by " + ", ".join(users)]
    return lines


def cell(text: str) -> str:
    return text.replace("|", "\\|") if text != "" else "-"


def describe_column(table: Table, column: Column) -> str:
    cells = [
        column.name,
        column.type,
        "yes" if column.name in table.key_names() else "no",
        "yes" if column.null else "no",
        cell(column.default),
        cell(referred_name(column)),
        cell(unquote(column.note)),
    ]
    return "| " + " | ".join(cells) + " |"


def describe_index(index: Index) -> str:
    kind = "unique" if index.unique else "index"
    return f"- {kind} {index.name()}: {', '.join(index.columns)}"


def docs_as_json(schema: Schema) -> str:
    return json_list([table_object(table) for table in schema.tables]) + "\n"


def table_object(table: Table) -> str:
    return json_object([
        ("name", json_string(table.name)),
        ("note", json_string(unquote(table.note))),
        ("key", json_list([json_string(name) for name in table.key_names()])),
        ("columns", json_list([column_object(table, column) for column in table.columns])),
        ("indexes", json_list([index_object(index) for index in table.indexes])),
    ])


def column_object(table: Table, column: Column) -> str:
    return json_object([
        ("name", json_string(column.name)),
        ("type", json_string(column.type)),
        ("values", json_list([json_string(word) for word in enum_words(column.type)])),
        ("key", json_bool(column.name in table.key_names())),
        ("null", json_bool(column.null)),
        ("default", json_string(column.default)),
        ("reference", json_string(referred_name(column))),
        ("note", json_string(unquote(column.note))),
    ])


def index_object(index: Index) -> str:
    return json_object([
        ("name", json_string(index.name())),
        ("unique", json_bool(index.unique)),
        ("columns", json_list([json_string(name) for name in index.columns])),
    ])
