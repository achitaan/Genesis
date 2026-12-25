"""Describes a schema for people and for other programs."""
from jsontext import json_bool, json_list, json_object, json_string
from schema.model import Column, Schema, Table, enum_words, unquoted

HEADINGS = ["Column", "Type", "Key", "Null", "Default", "Refers to", "Note"]


def table_row(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |\n"


def or_dash(text: str) -> str:
    return text if text != "" else "-"


def yes_or_no(value: bool) -> str:
    return "yes" if value else "no"


def cell_text(text: str) -> str:
    return or_dash(text.replace("|", "\\|"))


def column_row(column: Column, in_key: bool) -> str:
    return table_row([
        column.name,
        column.kind,
        yes_or_no(in_key),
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


def value_list(table: Table) -> str:
    """The words of the columns with an enum; empty if there is none."""
    lines: list[str] = []
    for column in table.columns:
        words = enum_words(column.kind)
        if len(words) > 0:
            lines.append("- " + column.name + " is one of " + ", ".join(words) + "\n")
    return "\n" + "".join(lines) if len(lines) > 0 else ""


def markdown_table(schema: Schema, table: Table) -> str:
    text = "\n## " + table.name + "\n\n"
    if table.note != "":
        text += unquoted(table.note) + "\n\n"
    text += table_row(HEADINGS) + table_row(["---" for heading in HEADINGS])
    keys = table.key_columns()
    for column in table.columns:
        text += column_row(column, column.name in keys)
    text += value_list(table)
    if len(table.indexes) + len(table.key_lines) > 0:
        text += "\n"
    for key_line in table.key_lines:
        text += "- key: " + ", ".join(key_line.columns) + "\n"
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


def json_names(names: list[str]) -> str:
    return json_list([json_string(name) for name in names])


def json_column(column: Column, in_key: bool) -> str:
    return json_object([
        ("name", json_string(column.name)),
        ("type", json_string(column.kind)),
        ("values", json_names(enum_words(column.kind))),
        ("key", json_bool(in_key)),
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
            ("columns", json_names(index.columns)),
        ]))
    keys = table.key_columns()
    columns = [json_column(column, column.name in keys) for column in table.columns]
    return json_object([
        ("name", json_string(table.name)),
        ("note", json_string(unquoted(table.note))),
        ("key", json_names(keys)),
        ("columns", json_list(columns)),
        ("indexes", json_list(indexes)),
    ])


def json_docs(schema: Schema) -> str:
    return json_list([json_table(table) for table in schema.tables]) + "\n"
