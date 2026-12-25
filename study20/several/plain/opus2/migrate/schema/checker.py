"""Problems of a schema whose lines all have the right form."""

import re

_WHOLE_NUMBER = re.compile("-?[0-9]+")


def find_problems(schema):
    """All problems as pairs of a line number and a text, in the order of the report."""
    return _Checker(schema).problems()


class _Checker:
    def __init__(self, schema):
        self._schema = schema
        self._first_tables = {}
        for table in schema.tables:
            self._first_tables.setdefault(table.name, table)
        self._index_names = set()

    def problems(self):
        found = []
        for table in self._schema.tables:
            found += [(table.line, text) for text in self._table_problems(table)]
            for column in table.columns:
                found += [(column.line, text) for text in self._column_problems(table, column)]
            for index, line in zip(table.indexes, table.index_lines):
                found += [(line, text) for text in self._index_problems(table, index)]
        # Sorting is stable: a `unique` modifier stays behind the rest of its column.
        return sorted(found, key=lambda problem: problem[0])

    def _table_problems(self, table):
        if self._first_tables[table.name] is not table:
            yield f"duplicate table {table.name}"
        if not table.columns:
            yield f"table {table.name} has no columns"
        elif sum(column.is_key for column in table.columns) != 1:
            yield f"table {table.name} needs one key"
        if self._is_on_circle(table):
            yield f"circular reference {table.name}"

    def _is_on_circle(self, start):
        seen, waiting = set(), [start]
        while waiting:
            for table in self._other_tables(waiting.pop()):
                if table is start:
                    return True
                if table.name not in seen:
                    seen.add(table.name)
                    waiting.append(table)
        return False

    def _other_tables(self, table):
        """The tables that a table refers to, without itself."""
        names = {column.reference.table for column in table.columns if column.reference}
        return [self._first_tables[name] for name in names if name in self._first_tables and name != table.name]

    def _column_problems(self, table, column):
        name = f"{table.name}.{column.name}"
        if table.column(column.name) is not column:
            yield f"duplicate column {name}"
        if column.default is not None and not _default_fits(column.type, column.default):
            yield f"bad default {name}"
        if column.reference:
            yield from self._reference_problems(name, column)

    def _reference_problems(self, name, column):
        target_table = self._first_tables.get(column.reference.table)
        target = target_table and target_table.column(column.reference.column)
        if target is None:
            yield f"unknown reference {column.reference}"
        elif not target.is_key:
            yield f"{column.reference} is not a key"
        elif target.type != column.type:
            yield f"type of {name} differs from {column.reference}"

    def _index_problems(self, table, index):
        for column in index.columns:
            if table.column(column) is None:
                yield f"unknown column {table.name}.{column}"
        if index.name in self._index_names:
            yield f"duplicate index {index.name}"
        self._index_names.add(index.name)


def _default_fits(column_type, default):
    is_truth = default in ("true", "false")
    is_text = default.startswith("'")
    match column_type.name:
        case "int" | "bigint":
            return _WHOLE_NUMBER.fullmatch(default) is not None
        case "decimal":
            return not is_truth and not is_text
        case "bool":
            return is_truth
        case "varchar":
            return is_text and len(default[1:-1].replace("''", "'")) <= column_type.sizes[0]
        case _:
            return is_text
