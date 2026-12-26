"""The description of a schema that `docs` prints."""
from jsontext import json_text
from schema.model import Column, Index, Schema, Table, enum_values, quoted_content

HEADINGS = ["Column", "Type", "Key", "Null", "Default", "Refers to", "Note"]


def markdown_docs(schema: Schema) -> str:
    lines = ["# Schema: " + str(len(schema.tables)) + " tables"]
    for table in schema.tables:
        lines += ["", "## " + table.name, ""]
        if table.note != "":
            lines += [quoted_content(table.note), ""]
        lines.append(markdown_row(HEADINGS))
        lines.append(markdown_row(["---"] * len(HEADINGS)))
        lines += [markdown_row(column_cells(table, column)) for column in table.columns]
        limited = [values_line(column) for column in table.columns if enum_values(column.kind)]
        if len(limited) > 0:
            lines += [""] + limited
        details = ["- key: " + ", ".join(key.columns) for key in table.key_lines]
        details += [index_line(table, index) for index in table.indexes]
        if len(details) > 0:
            lines += [""] + details
        users = referring_columns(schema, table)
        if len(users) > 0:
            lines += ["", "Used by " + ", ".join(users)]
    return "".join([line + "\n" for line in lines])


def markdown_row(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def column_cells(table: Table, column: Column) -> list[str]:
    return [
        column.name,
        column.kind,
        "yes" if column.name in table.key_columns() else "no",
        "yes" if column.null else "no",
        cell(column.default),
        cell(column.reference()),
        cell(quoted_content(column.note)),
    ]


def cell(text: str) -> str:
    return text.replace("|", "\\|") if text != "" else "-"


def values_line(column: Column) -> str:
    return "- " + column.name + " is one of " + ", ".join(enum_values(column.kind))


def index_line(table: Table, index: Index) -> str:
    word = "unique" if index.unique else "index"
    return "- " + word + " " + index.name(table.name) + ": " + ", ".join(index.columns)


def referring_columns(schema: Schema, target: Table) -> list[str]:
    return [table.name + "." + column.name
            for table in schema.tables
            for column in table.columns if column.ref_table == target.name]


def json_docs(schema: Schema) -> str:
    return json_text([
        {
            "name": table.name,
            "note": quoted_content(table.note),
            "key": table.key_columns(),
            "columns": [
                {
                    "name": column.name,
                    "type": column.kind,
                    "values": enum_values(column.kind),
                    "key": column.name in table.key_columns(),
                    "null": column.null,
                    "default": column.default,
                    "reference": column.reference(),
                    "note": quoted_content(column.note),
                }
                for column in table.columns
            ],
            "indexes": [
                {
                    "name": index.name(table.name),
                    "unique": index.unique,
                    "columns": index.columns,
                }
                for index in table.indexes
            ],
        }
        for table in schema.tables
    ])
