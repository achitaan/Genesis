"""Describes a schema for people and for other programs."""
from jsontext import json_bool, json_list, json_object, json_string
from schema.model import Column, Schema, Table, unquoted

HEADINGS = ["Column", "Type", "Key", "Null", "Default", "Refers to", "Note"]


def table_row(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |\n"


def or_dash(text: str) -> str:
    return text if text != "" else "-"


def yes_or_no(value: bool) -> str:
    return "yes" if value else "no"


def cell_text(text: str) -> str:
    return or_dash(text.replace("|", "\\|"))


def column_row(column: Column) -> str:
    return table_row([
        column.name,
        column.kind,
        yes_or_no(column.key),
        yes_or_no(column.null),
        cell_text(column.default),
        or_dash(column.reference()),
        cell_text(unquoted(column.note)),
    ])


def users_of(schema: Schema, name: str) -> list[str]:
    """The columns that refer to a table."""
    users: list[str] = []
    for table in schema.tables:
        for column in table.columns:
            if column.ref_table == name:
                users.append(table.name + "." + column.name)
    return users


def markdown_table(schema: Schema, table: Table) -> str:
    text = "\n## " + table.name + "\n\n"
    if table.note != "":
        text += unquoted(table.note) + "\n\n"
    text += table_row(HEADINGS) + table_row(["---" for heading in HEADINGS])
    for column in table.columns:
        text += column_row(column)
    if len(table.indexes) > 0:
        text += "\n"
    for index in table.indexes:
        word = "unique" if index.unique else "index"
        text += "- " + word + " " + index.name(table.name) + ": " + ", ".join(index.columns) + "\n"
    users = users_of(schema, table.name)
    if len(users) > 0:
        text += "\nUsed by " + ", ".join(users) + "\n"
    return text


def markdown_docs(schema: Schema) -> str:
    text = "# Schema: " + str(len(schema.tables)) + " tables\n"
    return text + "".join([markdown_table(schema, table) for table in schema.tables])


def json_column(column: Column) -> str:
    return json_object([
        ("name", json_string(column.name)),
        ("type", json_string(column.kind)),
        ("key", json_bool(column.key)),
        ("null", json_bool(column.null)),
        ("default", json_string(column.default)),
        ("reference", json_string(column.reference())),
        ("note", json_string(unquoted(column.note))),
    ])


def json_table(table: Table) -> str:
    indexes: list[str] = []
    for index in table.indexes:
        indexes.append(json_object([
            ("name", json_string(index.name(table.name))),
            ("unique", json_bool(index.unique)),
            ("columns", json_list([json_string(name) for name in index.columns])),
        ]))
    return json_object([
        ("name", json_string(table.name)),
        ("note", json_string(unquoted(table.note))),
        ("columns", json_list([json_column(column) for column in table.columns])),
        ("indexes", json_list(indexes)),
    ])


def json_docs(schema: Schema) -> str:
    return json_list([json_table(table) for table in schema.tables]) + "\n"
