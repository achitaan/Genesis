"""Writes a schema in standard form."""


def schema_lines(schema):
    lines = []
    for table in schema.tables:
        if lines:
            lines.append("")
        lines.append(f"table {table.name}")
        lines += [f"  {_column(column)}" for column in table.columns]
        lines += [f"  {_index(index)}" for index in table.indexes]
    return lines


def _column(column):
    words = [column.name, str(column.type)]
    if column.key:
        words.append("key")
    if column.null:
        words.append("null")
    if column.default is not None:
        words.append(f"default {column.default}")
    if column.reference:
        words.append(f"-> {column.reference}")
    return " ".join(words)


def _index(index):
    kind = "unique" if index.unique else "index"
    return f"{kind} {', '.join(index.columns)}"
