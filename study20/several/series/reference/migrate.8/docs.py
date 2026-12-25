"""Describing a schema for people and for programs."""

import json

HEADING = ["Column", "Type", "Key", "Null", "Default", "Refers to", "Note"]


def _note(item):
    """The text of a note, without the quotes of the schema language."""
    return item.note[1:-1].replace("''", "'") if item.note else ""


def _reference(column):
    return ".".join(column.reference) if column.reference else ""


def _row(cells):
    return f"| {' | '.join(cells)} |"


def _column_row(table, column):
    return _row([column.name, str(column.type), "yes" if column.name in table.key() else "no",
                 "yes" if column.null else "no", (column.default or "-").replace("|", "\\|"),
                 _reference(column) or "-", (_note(column) or "-").replace("|", "\\|")])


def _users(schema, table):
    return [f"{other.name}.{column.name}" for other in schema.tables for column in other.columns
            if column.reference and column.reference[0] == table.name]


def markdown(schema):
    lines = [f"# Schema: {len(schema.tables)} tables"]
    for table in schema.tables:
        lines += ["", f"## {table.name}", ""]
        lines += [_note(table), ""] if table.note else []
        lines += [_row(HEADING), _row(["---"] * len(HEADING))]
        lines += [_column_row(table, column) for column in table.columns]
        words = {column.name: column.type.words for column in table.columns if column.type.words}
        lines += [""] if words else []
        lines += [f"- {name} is one of {', '.join(found)}" for name, found in words.items()]
        lines += [""] if table.key_lines or table.indexes else []
        lines += [f"- key: {', '.join(key.columns)}" for key in table.key_lines]
        lines += [f"- {'unique' if index.unique else 'index'} {index.name}: "
                  + ", ".join(index.columns) for index in table.indexes]
        users = _users(schema, table)
        lines += ["", f"Used by {', '.join(users)}"] if users else []
    return lines


def _column_data(table, column):
    return {"name": column.name, "type": str(column.type), "values": list(column.type.words),
            "key": column.name in table.key(), "null": column.null, "default": column.default or "",
            "reference": _reference(column), "note": _note(column)}


def _table_data(table):
    indexes = [{"name": index.name, "unique": index.unique, "columns": index.columns}
               for index in table.indexes]
    return {"name": table.name, "note": _note(table), "key": table.key(),
            "columns": [_column_data(table, column) for column in table.columns], "indexes": indexes}


def json_list(schema):
    return json.dumps([_table_data(table) for table in schema.tables], indent=2).split("\n")


FORMATS = {"markdown": markdown, "json": json_list}
