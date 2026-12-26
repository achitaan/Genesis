"""The standard form of a schema."""


def format_schema(schema):
    """The lines of the standard form."""
    lines = []
    for table in schema.tables:
        if lines:
            lines.append("")
        lines.append(f"table {table.name}")
        lines += [f"  {_column_line(column)}" for column in table.columns]
        lines += [f"  {_index_line(index)}" for index in table.indexes]
    return lines


def _column_line(column):
    words = [column.name, str(column.type)]
    if column.is_key:
        words.append("key")
    if column.null:
        words.append("null")
    if column.default is not None:
        words.append(f"default {column.default}")
    if column.reference:
        words.append(f"-> {column.reference}")
    return " ".join(words)


def _index_line(index):
    return f"{'unique' if index.unique else 'index'} {', '.join(index.columns)}"
