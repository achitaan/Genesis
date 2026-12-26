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
        found.append((table.line, "duplicate table " + table.name))
    names.add(table.name)
    if len(table.columns) == 0:
        found.append((table.line, "table " + table.name + " has no columns"))
    else:
        keys = len([column for column in table.columns if column.key]) + len(table.key_lines)
        if keys != 1:
            found.append((table.line, "table " + table.name + " needs one key"))
    if is_circular(schema, table.name):
        found.append((table.line, "circular reference " + table.name))


def column_problems(schema, table, found):
    seen = set()
    for column in table.columns:
        label = table.name + "." + column.name
        if column.name in seen:
            found.append((column.line, "duplicate column " + label))
        seen.add(column.name)
        if column.default is not None and not default_fits(column):
            found.append((column.line, "bad default " + label))
        if column.ref is not None:
            message = reference_problem(schema, table, column)
            if message is not None:
                found.append((column.line, message))


def key_line_problems(table, key_line, found):
    for name in key_line.columns:
        if table.column(name) is None:
            found.append((key_line.line, "unknown column " + table.name + "." + name))
    for name in key_line.columns:
        column = table.column(name)
        if column is not None and column.null:
            found.append((key_line.line, "key column " + table.name + "." + name + " may be empty"))


def index_problems(table, index, names, found):
    for name in index.columns:
        if table.column(name) is None:
            found.append((index.line, "unknown column " + table.name + "." + name))
    if index.name() in names:
        found.append((index.line, "duplicate index " + index.name()))
    names.add(index.name())


def problems(schema):
    """(file, line, text) triples, sorted by file, line and the order of the checks.

    The file is given by its position among the files of the schema.
    """
    found = []
    table_names = set()
    index_names = set()
    for table in schema.tables:
        of_table = []  # (line, text)
        table_problems(schema, table, table_names, of_table)
        column_problems(schema, table, of_table)
        for key_line in table.key_lines:
            key_line_problems(table, key_line, of_table)
        for index in table.indexes:
            index_problems(table, index, index_names, of_table)
        found.extend([(table.source, line, text) for line, text in of_table])
    # Sorting keeps the order of the checks within a line.
    return sorted(found, key=lambda problem: problem[:2])
