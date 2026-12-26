"""Which tables and columns of two schemas are the same or renamed ones."""
from dataclasses import dataclass
from typing import Dict

from .schema.model import Schema


def _match(old_names, new_items):
    """Map new name -> old name for the kept ones among new_items."""
    new_names = {item.name for item in new_items}
    matches = {}
    taken = set()
    for item in new_items:
        if (item.was in old_names and item.name not in old_names
                and item.was not in new_names and item.was not in taken):
            matches[item.name] = item.was
            taken.add(item.was)
        elif item.name in old_names:
            matches[item.name] = item.name
    return matches


@dataclass
class Comparison:
    old: Schema
    new: Schema
    tables: Dict[str, str]  # kept tables: new name -> old name
    columns: Dict[str, Dict[str, str]]  # by new table name: new -> old column

    @classmethod
    def between(cls, old, new):
        tables = _match({table.name for table in old.tables}, new.tables)
        columns = {
            name: _match({c.name for c in old.table(before).columns},
                         new.table(name).columns)
            for name, before in tables.items()
        }
        return cls(old, new, tables, columns)

    def reversed(self):
        """The way back, with the same things renamed."""
        tables = {old: new for new, old in self.tables.items()}
        columns = {
            old: {before: after for after, before in self.columns[new].items()}
            for new, old in self.tables.items()
        }
        return Comparison(self.new, self.old, tables, columns)
