"""The order in which tables can be added."""
from schema.model import Table


def refers_to_waiting(table: Table, waiting: set[str]) -> bool:
    for column in table.columns:
        if column.ref_table != table.name and column.ref_table in waiting:
            return True
    return False


def adding_order(tables: list[Table]) -> list[Table]:
    """Again and again the first table that needs none still to be added."""
    remaining = list(tables)
    waiting: set[str] = set([table.name for table in remaining])
    result: list[Table] = []
    while len(remaining) > 0:
        chosen = 0
        for position in range(len(remaining)):
            if not refers_to_waiting(remaining[position], waiting):
                chosen = position
                break
        table = remaining.pop(chosen)
        waiting.remove(table.name)
        result.append(table)
    return result
