"""The description of a schema, as `docs` prints it."""

HEADING = "| Column | Type | Key | Null | Default | Refers to | Note |"
RULE = "| --- | --- | --- | --- | --- | --- | --- |"


def plain_note(note):
    """The text of a note without its quotes; empty if there is none."""
    return "" if note is None else note[1:-1].replace("''", "'")


def column_entry(table, column):
    """What the description says about a column; missing things are empty."""
    return {
        "name": column.name,
        "type": column.ctype.text(),
        "values": column.ctype.words,
        "key": column.name in table.key_columns(),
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
            "key": table.key_columns(),
            "columns": [column_entry(table, column) for column in table.columns],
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


def column_row(table, column):
    entry = column_entry(table, column)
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


def enum_items(table):
    """The list of the words that enum columns can have."""
    return [
        "- " + column.name + " is one of " + ", ".join(column.ctype.words)
        for column in table.columns
        if column.ctype.base == "enum"
    ]


def key_and_index_items(table):
    """The list below the table of columns."""
    items = ["- key: " + ", ".join(key_line.columns) for key_line in table.key_lines]
    for index in table.indexes:
        kind = "unique" if index.unique else "index"
        items.append("- " + kind + " " + index.name() + ": " + ", ".join(index.columns))
    return items


def table_lines(schema, table):
    lines = ["", "## " + table.name, ""]
    if table.note is not None:
        lines.extend([plain_note(table.note), ""])
    lines.extend([HEADING, RULE])
    lines.extend([column_row(table, column) for column in table.columns])
    for items in (enum_items(table), key_and_index_items(table)):
        if items:
            lines.append("")
            lines.extend(items)
    users = users_of(schema, table.name)
    if users:
        lines.extend(["", "Used by " + ", ".join(users)])
    return lines


def markdown_lines(schema):
    lines = ["# Schema: " + str(len(schema.tables)) + " tables"]
    for table in schema.tables:
        lines.extend(table_lines(schema, table))
    return lines
