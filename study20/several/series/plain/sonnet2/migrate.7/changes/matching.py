"""Finds out which tables and columns of two schemas are the same."""

from schema.model import Schema, Table


class Matching:
    """The kept tables and columns, new names to old names.

    The columns are kept as `TABLE.COLUMN` with the table's name of the
    same schema.
    """

    def __init__(self) -> None:
        self.tables: dict[str, str] = {}
        self.columns: dict[str, str] = {}

    def reversed(self) -> "Matching":
        """The same for the way back."""
        result = Matching()
        for new, old in self.tables.items():
            result.tables[old] = new
        for new, old in self.columns.items():
            result.columns[old] = new
        return result


class Named:
    """A name with the former name that the schema gives for it."""

    def __init__(self, name: str, was: str) -> None:
        self.name = name
        self.was = was


def match_schemas(old: Schema, new: Schema) -> Matching:
    matching = Matching()
    old_names = [table.name for table in old.tables]
    matching.tables = match_names(old_names, [Named(table.name, table.was) for table in new.tables])
    for table in new.tables:
        if table.name in matching.tables:
            old_table = old.find(matching.tables[table.name])
            if old_table is not None:
                match_columns(matching, old_table, table)
    return matching


def match_columns(matching: Matching, old: Table, new: Table) -> None:
    old_names = [column.name for column in old.columns]
    pairs = match_names(old_names, [Named(column.name, column.was) for column in new.columns])
    for new_name, old_name in pairs.items():
        matching.columns[new.name + "." + new_name] = old.name + "." + old_name


def match_names(old_names: list[str], new: list[Named]) -> dict[str, str]:
    """The old name for each new one that is kept, renamed or not."""
    new_names = [named.name for named in new]
    taken: set[str] = set()
    pairs: dict[str, str] = {}
    for named in new:
        if named.name in old_names:
            pairs[named.name] = named.name
        elif named.was in old_names and named.was not in new_names and named.was not in taken:
            taken.add(named.was)
            pairs[named.name] = named.was
    return pairs
