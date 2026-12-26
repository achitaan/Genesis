"""Which tables and columns of two schemas are the same or renamed."""
from dataclasses import dataclass


@dataclass
class Matching:
    tables: dict  # old table name -> new table name, for kept tables
    columns: dict  # old table name -> {old column name: new column name}

    def inverted(self):
        return Matching(
            {new: old for old, new in self.tables.items()},
            {self.tables[old]: {n: o for o, n in pairs.items()}
             for old, pairs in self.columns.items()})


def _pair(old_items, new_items):
    """old name -> new name, following `was` where it applies."""
    old_names = {item.name for item in old_items}
    new_names = {item.name for item in new_items}
    pairs = {name: name for name in old_names & new_names}
    for item in new_items:
        was = item.was
        if (was in old_names and item.name not in old_names
                and was not in new_names and was not in pairs):
            pairs[was] = item.name
    return pairs


def match(old, new):
    tables = _pair(old.tables, new.tables)
    columns = {
        name: _pair(old.table(name).columns, new.table(renamed).columns)
        for name, renamed in tables.items()}
    return Matching(tables, columns)
