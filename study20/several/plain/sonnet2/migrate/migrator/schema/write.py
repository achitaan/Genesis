"""The standard form of a schema."""


def _column_line(column):
    words = [column.name, column.type]
    if column.key:
        words.append("key")
    if column.null:
        words.append("null")
    if column.default is not None:
        words += ["default", column.default]
    if column.reference:
        words += ["->", str(column.reference)]
    return "  " + " ".join(words)


def _table_block(table):
    lines = [f"table {table.name}"]
    lines += [_column_line(column) for column in table.columns]
    lines += [f"  {'unique' if index.unique else 'index'} {', '.join(index.columns)}"
              for index in table.indexes]
    return "".join(line + "\n" for line in lines)


def standard_form(schema):
    return "\n".join(_table_block(table) for table in schema.tables)
