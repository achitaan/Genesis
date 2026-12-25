"""The description of a schema, as `docs` prints it."""

HEADING = "| Column | Type | Key | Null | Default | Refers to | Note |"
RULE = "| --- | --- | --- | --- | --- | --- | --- |"


def plain_note(note):
    """The text of a note without its quotes; empty if there is none."""
    return "" if note is None else note[1:-1].replace("''", "'")


def column_entry(column):
    """What the description says about a column; missing things are empty."""
    return {
        "name": column.name,
        "type": column.ctype.text(),
        "key": column.key,
        "null": column.null,
        "default": "" if column.default is None else column.default,
        "reference": "" if column.ref is None else column.ref.text(),
        "note": plain_note(column.note),
    }


def description(schema):
    """The schema as the values that the JSON form shows."""
    return [
        {
            "name": table.name,
            "note": plain_note(table.note),
            "columns": [column_entry(column) for column in table.columns],
            "indexes": [
                {"name": index.name(), "unique": index.unique, "columns": index.columns}
                for index in table.indexes
            ],
        }
        for table in schema.tables
    ]


def users_of(schema, name):
    """The columns that refer to the table, in the order of the file."""
    return [
        table.name + "." + column.name
        for table in schema.tables
        for column in table.columns
        if column.ref is not None and column.ref.table == name
    ]


def cell(text):
    return text.replace("|", "\\|") if text != "" else "-"


def yes_no(value):
    return "yes" if value else "no"


def column_row(column):
    entry = column_entry(column)
    cells = [
        entry["name"],
        entry["type"],
        yes_no(entry["key"]),
        yes_no(entry["null"]),
        cell(entry["default"]),
        cell(entry["reference"]),
        cell(entry["note"]),
    ]
    return "| " + " | ".join(cells) + " |"


def table_lines(schema, table):
    lines = ["", "## " + table.name, ""]
    if table.note is not None:
        lines.extend([plain_note(table.note), ""])
    lines.extend([HEADING, RULE])
    lines.extend([column_row(column) for column in table.columns])
    if table.indexes:
        lines.append("")
        for index in table.indexes:
            kind = "unique" if index.unique else "index"
            lines.append("- " + kind + " " + index.name() + ": " + ", ".join(index.columns))
    users = users_of(schema, table.name)
    if users:
        lines.extend(["", "Used by " + ", ".join(users)])
    return lines


def markdown_lines(schema):
    lines = ["# Schema: " + str(len(schema.tables)) + " tables"]
    for table in schema.tables:
        lines.extend(table_lines(schema, table))
    return lines
