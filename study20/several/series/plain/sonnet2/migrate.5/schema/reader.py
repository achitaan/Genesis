"""Reads schema files."""

from errors import SchemaError
from files import read_text
from schema.checks import find_problems
from schema.model import Column, Index, KeyLine, Reference, Schema, Table
from schema.words import is_name, is_note, is_type, is_value, split_names, split_words


def read_schema(path: str) -> Schema:
    """The schema of a file, which must exist and have no problems."""
    content = read_text(path)
    if content is None:
        raise SchemaError([path + ":0: cannot read"])
    schema = parse_schema(path, content)
    problems = [f"{path}:{problem.line}: {problem.text}" for problem in find_problems(schema)]
    if problems:
        raise SchemaError(problems)
    return schema


def parse_schema(path: str, content: str) -> Schema:
    schema = Schema()
    number = 0
    for raw in content.split("\n"):
        number += 1
        line = raw.replace("\t", " ").strip()
        if line == "" or line.startswith("#"):
            continue
        if not add_line(schema, line, number):
            raise SchemaError([f"{path}:{number}: syntax error"])
    return schema


def add_line(schema: Schema, line: str, number: int) -> bool:
    """Takes a line over into the schema; False if its form is wrong."""
    words = split_words(line)
    keyword = words[0]
    if keyword == "table":
        table = parse_table(words, number)
        if table is None:
            return False
        schema.tables.append(table)
        return True
    if not schema.tables:
        return False
    current = schema.tables[-1]
    if keyword == "key":
        names = split_names(line[len(keyword):])
        if len(names) < 2:
            return False
        current.key_lines.append(KeyLine(names, number))
        return True
    if keyword == "index" or keyword == "unique":
        names = split_names(line[len(keyword):])
        if not names:
            return False
        current.indexes.append(Index(current.name, keyword == "unique", names, number))
        return True
    return add_column(current, words, number)


def parse_table(words: list[str], number: int) -> Table | None:
    note = ""
    if len(words) >= 4 and words[-2] == "note":
        if not is_note(words[-1]):
            return None
        note = words[-1]
        words = words[:-2]
    table = parse_table_name(words, number)
    if table is not None:
        table.note = note
    return table


def parse_table_name(words: list[str], number: int) -> Table | None:
    if len(words) == 2 and is_name(words[1]):
        return Table(words[1], "", number)
    if len(words) == 4 and is_name(words[1]) and words[2] == "was" and is_name(words[3]):
        return Table(words[1], words[3], number)
    return None


def add_column(table: Table, words: list[str], number: int) -> bool:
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
