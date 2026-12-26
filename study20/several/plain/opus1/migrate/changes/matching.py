"""Finds out which tables and columns of two schemas are the same."""

from dataclasses import dataclass


def _match_names(old_items, new_items):
    """Maps the new name of each kept item to its old name.

    The items, tables or columns, have a `name` and a former name `was`.
    """
    old_names = {item.name for item in old_items}
    new_names = {item.name for item in new_items}
    kept = {}
    taken = set()
    for item in new_items:
        if item.name in old_names:
            kept[item.name] = item.name
        elif item.was in old_names and item.was not in new_names | taken:
            kept[item.name] = item.was
            taken.add(item.was)
    return kept


def _invert(names):
    return {old: new for new, old in names.items()}


@dataclass
class Matching:
    """Two schemas and, by their names in `new`, what both of them have."""

    old: object
    new: object
    tables: dict  # new name -> old name
    columns: dict  # new table name -> {new column name -> old column name}

    @classmethod
    def of(cls, old, new):
        tables = _match_names(old.tables, new.tables)
        columns = {
            name: _match_names(old.table(old_name).columns, new.table(name).columns)
            for name, old_name in tables.items()
        }
        return cls(old, new, tables, columns)

    def reversed(self):
        """The same matching for the way back."""
        columns = {
            self.tables[name]: _invert(names) for name, names in self.columns.items()
        }
        return Matching(self.new, self.old, _invert(self.tables), columns)

    def kept_tables(self):
        """Pairs of the old and new form of each kept table, in NEW order."""
        return [
            (self.old.table(self.tables[table.name]), table)
            for table in self.new.tables
            if table.name in self.tables
        ]

    def kept_columns(self, old_table, new_table):
        """Pairs of the old and new form of each kept column, in NEW order."""
        names = self.columns[new_table.name]
        return [
            (old_table.column(names[column.name]), column)
            for column in new_table.columns
            if column.name in names
        ]

    def same_reference(self, old, new):
        """Whether two references (or None) lead to the same column."""
        if old is None or new is None:
            return old is new
        return (
            self.tables.get(new.table) == old.table
            and self.columns[new.table].get(new.column) == old.column
        )
