"""The lines of a schema file that begin a table or belong to one."""

from schema.model import Column, Index, KeyLine, Reference, Table
from schema.words import is_name, is_note, is_type, is_value, split_names


def parse_table(words: list[str], number: int) -> Table | None:
    """A line `table NAME [was NAME] [note TEXT]`."""
    note = ""
    if len(words) >= 4 and words[-2] == "note" and is_note(words[-1]):
        note = words[-1]
        words = words[:-2]
    table: Table | None = None
    if len(words) == 2 and is_name(words[1]):
        table = Table(words[1], "", number)
    elif len(words) == 4 and is_name(words[1]) and words[2] == "was" and is_name(words[3]):
        table = Table(words[1], words[3], number)
    if table is not None:
        table.note = note
    return table


def parse_index(table: Table, text: str, unique: bool, number: int) -> bool:
    names = split_names(text)
    if not names:
        return False
    table.indexes.append(Index(table.name, unique, names, number))
    return True


def parse_key(table: Table, text: str, number: int) -> bool:
    names = split_names(text)
    if len(names) < 2:
        return False
    table.key_lines.append(KeyLine(names, number))
    return True


def parse_column(table: Table, words: list[str], number: int) -> bool:
    if len(words) < 2 or not is_name(words[0]) or not is_type(words[1]):
        return False
    column = Column(words[0], words[1], number)
    seen: list[str] = []
    position = 2
    while position < len(words):
        modifier = words[position]
        position += 1
        if modifier in seen:
            return False
        seen.append(modifier)
        if modifier == "key":
            column.key = True
        elif modifier == "null":
            column.null = True
        elif modifier != "unique":
            if position == len(words) or not set_modifier(column, modifier, words[position]):
                return False
            position += 1
    if column.key and (column.null or "unique" in seen):
        return False
    table.columns.append(column)
    if "unique" in seen:
        table.indexes.append(Index(table.name, True, [column.name], number))
    return True


def set_modifier(column: Column, modifier: str, value: str) -> bool:
    """Sets a modifier that is followed by a value; False if it is wrong."""
    if modifier == "default" and is_value(value):
        column.default = value
        return True
    if modifier == "note" and is_note(value):
        column.note = value
        return True
    if modifier == "was" and is_name(value):
        column.was = value
        return True
    if modifier == "->":
        names = value.split(".")
        if len(names) == 2 and is_name(names[0]) and is_name(names[1]):
            column.reference = Reference(names[0], names[1])
            return True
    return False
