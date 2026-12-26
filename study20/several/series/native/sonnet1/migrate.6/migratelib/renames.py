"""Which tables and columns of two schemas are the same or renamed."""


class Matching:
    """Kept things, seen from the newer side.

    `tables` maps a new table name to its old one; `columns` maps a new table
    name to a dict from new column name to old column name.
    """

    def __init__(self):
        self.tables = {}
        self.columns = {}

    def reversed(self):
        """The same renames, the other way round."""
        result = Matching()
        for new_name in self.tables:
            old_name = self.tables[new_name]
            result.tables[old_name] = new_name
            columns = {}
            for new_column in self.columns[new_name]:
                columns[self.columns[new_name][new_column]] = new_column
            result.columns[old_name] = columns
        return result


def match_names(old_names, new_items):
    """Match (name, was) pairs of the new side against the old names."""
    new_names = set([item[0] for item in new_items])
    old_set = set(old_names)
    taken = set()
    result = {}
    for name, was in new_items:
        if was is not None and was in old_set and name not in old_set and was not in new_names and was not in taken:
            taken.add(was)
            result[name] = was
        elif name in old_set:
            result[name] = name
    return result


def match_schemas(old, new):
    matching = Matching()
    matching.tables = match_names(
        [table.name for table in old.tables],
        [(table.name, table.was) for table in new.tables])
    for table in new.tables:
        if table.name in matching.tables:
            before = old.by_name[matching.tables[table.name]]
            matching.columns[table.name] = match_names(
                [column.name for column in before.columns],
                [(column.name, column.was) for column in table.columns])
    return matching
