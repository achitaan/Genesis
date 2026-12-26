"""Which tables and columns of two schemas are the same."""
from schema.model import Column, Schema, Table


class Matching:
    """Names of the old things by the names of the new ones.

    A column is written TABLE.COLUMN, with the table's new name in the keys of
    `columns` and its old name in the values.
    """

    def __init__(self):
        self.tables: dict[str, str] = {}
        self.columns: dict[str, str] = {}

    def reversed(self) -> "Matching":
        other = Matching()
        for new_name, old_name in self.tables.items():
            other.tables[old_name] = new_name
        for new_name, old_name in self.columns.items():
            other.columns[old_name] = new_name
        return other


def old_column_name(matching: Matching, table: Table, column: Column) -> str:
    """The former name of a column of a new table, or empty if it is new."""
    full = matching.columns.get(table.name + "." + column.name, "")
    if full == "":
        return ""
    return full.split(".")[1]


def match_columns(matching: Matching, old: Table, new: Table) -> None:
    taken: set[str] = set()
    for column in new.columns:
        was = column.was
        source = ""
        if (was != "" and old.has_column(was) and not old.has_column(column.name)
                and not new.has_column(was) and was not in taken):
            source = was
            taken.add(was)
        elif old.has_column(column.name):
            source = column.name
        if source != "":
            matching.columns[new.name + "." + column.name] = old.name + "." + source


def match_schemas(old: Schema, new: Schema) -> Matching:
    matching = Matching()
    taken: set[str] = set()
    for table in new.tables:
        was = table.was
        source = ""
        if (was != "" and was in old.by_name and table.name not in old.by_name
                and was not in new.by_name and was not in taken):
            source = was
            taken.add(was)
        elif table.name in old.by_name:
            source = table.name
        if source != "":
            matching.tables[table.name] = source
            match_columns(matching, old.by_name[source], table)
    return matching
