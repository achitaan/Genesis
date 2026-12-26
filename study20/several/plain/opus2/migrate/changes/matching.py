"""Which tables and columns of two schemas are the same or renamed ones."""

from dataclasses import dataclass, field

from schema.model import Schema, Table


@dataclass
class TableMatch:
    """A kept table: the old and the new one, and its kept columns."""

    old: Table
    new: Table
    old_names: dict = field(default_factory=dict)  # new name of a kept column -> old name

    def reversed(self):
        return TableMatch(self.new, self.old, _inverted(self.old_names))


@dataclass
class SchemaMatch:
    old: Schema
    new: Schema
    tables: dict  # new name of a kept table -> TableMatch

    def reversed(self):
        """The same matches for the way back."""
        tables = {match.old.name: match.reversed() for match in self.tables.values()}
        return SchemaMatch(self.new, self.old, tables)

    def kept_tables(self):
        """The matches of the kept tables, in the order of the new schema."""
        return [self.tables[table.name] for table in self.new.tables if table.name in self.tables]

    def added_tables(self):
        return [table for table in self.new.tables if table.name not in self.tables]

    def dropped_tables(self):
        return self.reversed().added_tables()

    def old_reference(self, reference):
        """What a reference of the new schema was called in the old one, or None."""
        match = self.tables.get(reference.table)
        if match is None or reference.column not in match.old_names:
            return None
        return match.old.name, match.old_names[reference.column]


def match_schemas(old, new):
    tables = {}
    for new_name, old_name in _match_names(old.tables, new.tables).items():
        old_table, new_table = old.table(old_name), new.table(new_name)
        columns = _match_names(old_table.columns, new_table.columns)
        tables[new_name] = TableMatch(old_table, new_table, columns)
    return SchemaMatch(old, new, tables)


def _match_names(old_items, new_items):
    """New name -> old name for all kept tables, or for all kept columns of a table."""
    old_names = {item.name for item in old_items}
    new_names = {item.name for item in new_items}
    matches = {}
    taken = set()
    for item in new_items:
        if item.name in old_names:
            matches[item.name] = item.name
        elif item.was in old_names and item.was not in new_names and item.was not in taken:
            matches[item.name] = item.was
            taken.add(item.was)
    return matches


def _inverted(names):
    return {old: new for new, old in names.items()}
