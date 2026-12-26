"""A schema in standard form."""


def _column(column):
    words = [column.name, column.type]
    if column.key:
        words.append("key")
    if column.null:
        words.append("null")
    if column.default is not None:
        words += ["default", column.default]
    if column.ref:
        words += ["->", "%s.%s" % column.ref]
    return " ".join(words)


def standard_form(schema):
    blocks = []
    for table in schema.tables:
        lines = ["table " + table.name]
        lines += ["  " + _column(c) for c in table.columns]
        lines += ["  %s %s" % ("unique" if i.unique else "index",
                               ", ".join(i.columns)) for i in table.indexes]
        blocks.append("".join(line + "\n" for line in lines))
    return "\n".join(blocks)
