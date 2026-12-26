"""The description of a schema that `docs` prints."""
import json

from migratelib.schema import note_text

HEADING = "| Column | Type | Key | Null | Default | Refers to | Note |"
RULE = "| --- | --- | --- | --- | --- | --- | --- |"


def yes_no(flag):
    return "yes" if flag else "no"


def cell(text):
    """A text of the column table; a dash for a missing one."""
    if text == "":
        return "-"
    return text.replace("|", "\\|")


def default_of(column):
    return "" if column.default is None else column.default


def reference_of(column):
    return "" if column.ref is None else column.ref.text()


def column_row(table, column):
    cells = [column.name, column.ctype.text(), yes_no(table.in_key(column)), yes_no(column.null),
             cell(default_of(column)), cell(reference_of(column)), cell(note_text(column.note))]
    return "| " + " | ".join(cells) + " |"


def users_of(schema, name):
    """The columns that refer to this table, in the order of the file."""
    result = []
    for table in schema.tables:
        for column in table.columns:
            if column.ref is not None and column.ref.table == name:
                result.append(table.name + "." + column.name)
    return result


def enum_lines(table):
    """The list of the columns with an enum, with an empty line before it."""
    lines = ["- " + column.name + " is one of " + ", ".join(column.ctype.words)
             for column in table.columns if column.ctype.base == "enum"]
    if len(lines) > 0:
        return [""] + lines
    return lines


def table_section(schema, table):
    lines = ["", "## " + table.name, ""]
    if table.note != "":
        lines.extend([note_text(table.note), ""])
    lines.extend([HEADING, RULE])
    lines.extend([column_row(table, column) for column in table.columns])
    lines.extend(enum_lines(table))
    items = []
    for key_line in table.key_lines:
        items.append("- key: " + ", ".join(key_line.columns))
    for index in table.indexes:
        kind = "unique" if index.unique else "index"
        items.append("- " + kind + " " + index.name() + ": " + ", ".join(index.columns))
    if len(items) > 0:
        lines.append("")
        lines.extend(items)
    users = users_of(schema, table.name)
    if len(users) > 0:
        lines.extend(["", "Used by " + ", ".join(users)])
    return lines


def markdown_lines(schema):
    lines = ["# Schema: " + str(len(schema.tables)) + " tables"]
    for table in schema.tables:
        lines.extend(table_section(schema, table))
    return lines


def column_entry(table, column):
    return {"name": column.name, "type": column.ctype.text(), "values": column.ctype.words,
            "key": table.in_key(column),
            "null": column.null, "default": default_of(column),
            "reference": reference_of(column), "note": note_text(column.note)}


def index_entry(index):
    return {"name": index.name(), "unique": index.unique, "columns": index.columns}


def table_entry(table):
    return {"name": table.name, "note": note_text(table.note),
            "key": table.key_names(),
            "columns": [column_entry(table, column) for column in table.columns],
            "indexes": [index_entry(index) for index in table.indexes]}


def docs_json_lines(schema):
    return [json.dumps([table_entry(table) for table in schema.tables], indent=2)]
