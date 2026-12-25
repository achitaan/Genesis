"""The problems of a schema that was parsed."""


def is_circular(schema, name):
    """Whether references from `name` to other tables lead back to it."""
    seen = set()
    todo = [name]
    while len(todo) > 0:
        current = todo.pop()
        for column in schema.by_name[current].columns:
            if column.ref is None:
                continue
            target = column.ref.table
            if target == current or target not in schema.by_name:
                continue
            if target == name:
                return True
            if target not in seen:
                seen.add(target)
                todo.append(target)
    return False


def default_fits(column):
    value = column.default
    base = column.ctype.base
    is_text = value.startswith("'")
    is_bool = value == "true" or value == "false"
    if base == "bool":
        return is_bool
    if base == "int" or base == "bigint":
        return not is_text and not is_bool and "." not in value
    if base == "decimal":
        return not is_text and not is_bool
    if not is_text:
        return False
    if base == "enum":
        return value[1:-1] in column.ctype.words
    if base == "varchar":
        return len(value[1:-1].replace("''", "'")) <= column.ctype.size
    return True


def reference_problem(schema, table, column):
    """The message for a wrong reference, or None."""
    ref = column.ref
    target = None
    if ref.table in schema.by_name:
        target = schema.by_name[ref.table].column(ref.column)
    if target is None:
        return "unknown reference " + ref.text()
    if not target.key:
        return ref.text() + " is not a key"
    if target.ctype.text() != column.ctype.text():
        return "type of " + table.name + "." + column.name + " differs from " + ref.text()
    return None


def table_problems(schema, table, names, found):
    if table.name in names:
        found.append((table.place, "duplicate table " + table.name))
    names.add(table.name)
    if len(table.columns) == 0:
        found.append((table.place, "table " + table.name + " has no columns"))
    else:
        keys = len([column for column in table.columns if column.key]) + len(table.key_lines)
        if keys != 1:
            found.append((table.place, "table " + table.name + " needs one key"))
    if is_circular(schema, table.name):
        found.append((table.place, "circular reference " + table.name))


def column_problems(schema, table, found):
    seen = set()
    for column in table.columns:
        label = table.name + "." + column.name
        if column.name in seen:
            found.append((column.place, "duplicate column " + label))
        seen.add(column.name)
        if column.default is not None and not default_fits(column):
            found.append((column.place, "bad default " + label))
        if column.ref is not None:
            message = reference_problem(schema, table, column)
            if message is not None:
                found.append((column.place, message))


def index_problems(table, index, names, found):
    for name in index.columns:
        if table.column(name) is None:
            found.append((index.place, "unknown column " + table.name + "." + name))
    if index.name() in names:
        found.append((index.place, "duplicate index " + index.name()))
    names.add(index.name())


def key_line_problems(table, key_line, found):
    empty = []
    for name in key_line.columns:
        column = table.column(name)
        if column is None:
            found.append((key_line.place, "unknown column " + table.name + "." + name))
        elif column.null:
            empty.append(name)
    for name in empty:
        found.append((key_line.place, "key column " + table.name + "." + name + " may be empty"))


def problems(schema):
    """(place, text) pairs, sorted by file, line and the order of the checks."""
    found = []
    table_names = set()
    index_names = set()
    for table in schema.tables:
        table_problems(schema, table, table_names, found)
        column_problems(schema, table, found)
        for key_line in table.key_lines:
            key_line_problems(table, key_line, found)
        for index in table.indexes:
            index_problems(table, index, index_names, found)
    ordered = sorted([(found[position][0].file, found[position][0].line, position)
                      for position in range(len(found))])
    return [found[position] for _, _, position in ordered]
