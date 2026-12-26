"""Reads schema files, with the files that they include."""

import os

from errors import SchemaError
from files import read_text
from schema.checks import find_problems
from schema.model import Column, Index, KeyLine, Reference, Schema, Table
from schema.words import is_name, is_note, is_path, is_type, is_value, split_names, split_words


def read_schema(path: str) -> Schema:
    """The schema of a file, which must exist and have no problems."""
    content = read_text(path)
    if content is None:
        raise SchemaError([path + ":0: cannot read"])
    loader = Loader()
    loader.load(path, content)
    schema = loader.schema
    problems = [
        f"{schema.files[problem.file]}:{problem.line}: {problem.text}"
        for problem in find_problems(schema)
    ]
    if problems:
        raise SchemaError(problems)
    return schema


def included_name(including: str, path: str) -> str:
    """The name of an included file, without parts `.` and `..` where possible."""
    return os.path.normpath(os.path.join(os.path.dirname(including), path))


class Loader:
    """Collects the tables of a file and of the files that it includes."""

    def __init__(self) -> None:
        self.schema = Schema()
        self.seen: set[str] = set()  # names of the files already taken in

    def load(self, name: str, content: str) -> None:
        file = len(self.schema.files)
        self.schema.files.append(name)
        self.seen.add(os.path.normpath(name))
        table: Table | None = None
        number = 0
        for raw in content.split("\n"):
            number += 1
            line = raw.replace("\t", " ").strip()
            if line == "" or line.startswith("#"):
                continue
            words = split_words(line)
            if words[0] == "include":
                if len(words) != 2 or not is_path(words[1]):
                    raise syntax_error(name, number)
                self.include(name, number, words[1])
                table = None
            elif words[0] == "table":
                table = parse_table(words, number)
                if table is None:
                    raise syntax_error(name, number)
                table.file = file
                self.schema.tables.append(table)
            elif table is None or not add_line(table, line, words, number):
                raise syntax_error(name, number)

    def include(self, including: str, number: int, path: str) -> None:
        name = included_name(including, path)
        if name in self.seen:
            return
        content = read_text(name)
        if content is None:
            raise SchemaError([f"{including}:{number}: cannot read {name}"])
        self.load(name, content)


def syntax_error(path: str, number: int) -> SchemaError:
    return SchemaError([f"{path}:{number}: syntax error"])


def add_line(current: Table, line: str, words: list[str], number: int) -> bool:
    """Takes a line of a table over; False if its form is wrong."""
    keyword = words[0]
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
