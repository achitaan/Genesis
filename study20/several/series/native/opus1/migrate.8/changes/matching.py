"""Finds which tables and columns of two schemas are the same ones."""

from schema.model import Column, Schema, Table


class Matching:
    """The kept tables and columns of a target schema and what they were.

    `tables` leads from the name in the target to the name in the source, and
    `columns` does so for the columns of each kept table, by its target name.
    """

    def __init__(self) -> None:
        self.tables: dict[str, str] = {}
        self.columns: dict[str, dict[str, str]] = {}

    def reversed(self) -> "Matching":
        """The same pairs, seen from the other schema."""
        result = Matching()
        for new_table, old_table in self.tables.items():
            result.tables[old_table] = new_table
            pairs: dict[str, str] = {}
            for new_column, old_column in self.columns[new_table].items():
                pairs[old_column] = new_column
            result.columns[old_table] = pairs
        return result


    def reference(self, column: Column) -> str:
        """What a column of the source refers to, named as in the target where it is kept."""
        table_name = column.reference_table
        for new_table, old_table in self.tables.items():
            if old_table == table_name:
                for new_column, old_column in self.columns[new_table].items():
                    if old_column == column.reference_column:
                        return f"{new_table}.{new_column}"
                return f"{new_table}.{column.reference_column}"
        return column.reference()


def _match_names(
    old_names: list[str], new_names: list[str], former_names: list[str]
) -> dict[str, str]:
    """Leads from each kept new name to its old name.

    former_names has the `was` name for each new name, or an empty text.
    """
    result: dict[str, str] = {}
    taken: set[str] = set()
    for name, former in zip(new_names, former_names):
        if name in old_names:
            result[name] = name
        elif former in old_names and former not in new_names and former not in taken:
            result[name] = former
            taken.add(former)
    return result


def _match_columns(old: Table, new: Table) -> dict[str, str]:
    return _match_names(
        [column.name for column in old.columns],
        [column.name for column in new.columns],
        [column.former_name for column in new.columns],
    )


def match_schemas(old: Schema, new: Schema) -> Matching:
    result = Matching()
    result.tables = _match_names(
        [table.name for table in old.tables],
        [table.name for table in new.tables],
        [table.former_name for table in new.tables],
    )
    for table in new.tables:
        if table.name in result.tables:
            old_table = old.find_table(result.tables[table.name])
            if old_table is not None:
                result.columns[table.name] = _match_columns(old_table, table)
    return result
