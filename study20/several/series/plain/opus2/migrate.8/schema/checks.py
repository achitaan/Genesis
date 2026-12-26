"""Finds what is wrong with a schema whose lines are all well formed."""
from schema.model import Column, Index, KeyLine, Schema, Table, enum_values, quoted_content


class Problem:
    """`file` is the place of the file in the files of the schema."""

    def __init__(self, file: int, line: int, text: str):
        self.file = file
        self.line = line
        self.text = text


def is_circular(schema: Schema, table: Table) -> bool:
    """Whether references to other tables lead back to the table."""
    waiting: list[str] = []
    for column in table.columns:
        if column.ref_table != table.name:
            waiting.append(column.ref_table)
    seen: set[str] = set()
    while len(waiting) > 0:
        name = waiting.pop()
        if name == table.name:
            return True
        if name in seen or name not in schema.by_name:
            continue
        seen.add(name)
        for column in schema.by_name[name].columns:
            waiting.append(column.ref_table)
    return False


def default_fits(column: Column) -> bool:
    value = column.default
    kind = column.kind
    if value == "":
        return True
    quoted = value.startswith("'")
    boolean = value == "true" or value == "false"
    number = not quoted and not boolean
    if kind == "int" or kind == "bigint":
        return number and "." not in value
    if kind.startswith("decimal"):
        return number
    if kind == "bool":
        return boolean
    if not quoted:
        return False
    if kind.startswith("enum"):
        return quoted_content(value) in enum_values(kind)
    if kind.startswith("varchar"):
        return len(quoted_content(value)) <= int(kind[8:-1])
    return True


def check_table(schema: Schema, table: Table, names: set[str],
                problems: list[Problem]) -> None:
    line = table.line
    if table.name in names:
        problems.append(Problem(table.file, line, "duplicate table " + table.name))
    names.add(table.name)
    if len(table.columns) == 0:
        problems.append(Problem(table.file, line, "table " + table.name + " has no columns"))
    elif len([column for column in table.columns if column.key]) + len(table.key_lines) != 1:
        problems.append(Problem(table.file, line, "table " + table.name + " needs one key"))
    if is_circular(schema, table):
        problems.append(Problem(table.file, line, "circular reference " + table.name))


def check_column(schema: Schema, table: Table, column: Column, names: set[str],
                 problems: list[Problem]) -> None:
    full = table.name + "." + column.name
    if column.name in names:
        problems.append(Problem(table.file, column.line, "duplicate column " + full))
    names.add(column.name)
    if not default_fits(column):
        problems.append(Problem(table.file, column.line, "bad default " + full))
    if column.ref_table == "":
        return
    target = column.ref_table + "." + column.ref_column
    if (column.ref_table not in schema.by_name
            or not schema.by_name[column.ref_table].has_column(column.ref_column)):
        problems.append(Problem(table.file, column.line, "unknown reference " + target))
        return
    other = schema.by_name[column.ref_table].column(column.ref_column)
    if not other.key:
        problems.append(Problem(table.file, column.line, target + " is not a key"))
    elif other.kind != column.kind:
        text = "type of " + full + " differs from " + target
        problems.append(Problem(table.file, column.line, text))


def check_known(table: Table, columns: list[str], line: int,
                problems: list[Problem]) -> None:
    """Looks for the columns that a key or index line names."""
    for column in columns:
        if not table.has_column(column):
            text = "unknown column " + table.name + "." + column
            problems.append(Problem(table.file, line, text))


def check_key_line(table: Table, key: KeyLine, problems: list[Problem]) -> None:
    check_known(table, key.columns, key.line, problems)
    for column in key.columns:
        if table.has_column(column) and table.column(column).null:
            text = "key column " + table.name + "." + column + " may be empty"
            problems.append(Problem(table.file, key.line, text))


def check_index(table: Table, index: Index, names: set[str],
                problems: list[Problem]) -> None:
    check_known(table, index.columns, index.line, problems)
    name = index.name(table.name)
    if name in names:
        problems.append(Problem(table.file, index.line, "duplicate index " + name))
    names.add(name)


def find_problems(schema: Schema) -> list[Problem]:
    """All problems, sorted by file and line."""
    problems: list[Problem] = []
    tables: set[str] = set()
    indexes: set[str] = set()
    for table in schema.tables:
        check_table(schema, table, tables, problems)
        for key in table.key_lines:
            check_key_line(table, key, problems)
        columns: set[str] = set()
        # columns and indexes are checked together, in the order of the lines
        position = 0
        for column in table.columns:
            while position < len(table.indexes) and table.indexes[position].line < column.line:
                check_index(table, table.indexes[position], indexes, problems)
                position += 1
            check_column(schema, table, column, columns, problems)
        while position < len(table.indexes):
            check_index(table, table.indexes[position], indexes, problems)
            position += 1
    return sorted(problems, key=lambda problem: (problem.file, problem.line))
