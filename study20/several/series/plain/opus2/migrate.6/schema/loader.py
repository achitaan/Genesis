"""Reads a schema file with the files it includes, and reports its problems."""
import posixpath

from schema.checks import find_problems
from schema.model import Schema, Table
from schema.parser import LineError, add_to_table, first_word, parse_include, parse_table


class BadSchema(Exception):
    """The message holds the lines to print."""


def problem_line(name: str, line: int, text: str) -> str:
    return name + ":" + str(line) + ": " + text + "\n"


def read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


class SchemaReader:
    """Puts the tables of a file and of all included files into one schema."""

    def __init__(self):
        self.schema = Schema()
        self.begun: set[str] = set()  # the files read so far, by their plain names

    def read_first(self, path: str) -> None:
        try:
            text = read_text(path)
        except (OSError, UnicodeDecodeError):
            raise BadSchema(problem_line(path, 0, "cannot read"))
        self.begun.add(posixpath.normpath(path))
        self.read_lines(path, text)

    def read_lines(self, name: str, text: str) -> None:
        file = len(self.schema.files)
        self.schema.files.append(name)
        table: Table | None = None  # the one to which the next lines belong
        number = 0
        for raw in text.split("\n"):
            number += 1
            line = raw.replace("\t", " ").strip()
            if line == "" or line.startswith("#"):
                continue
            try:
                if first_word(line) == "include":
                    table = None
                    self.include(name, number, parse_include(line))
                elif first_word(line) == "table":
                    table = parse_table(line, number)
                    table.file = file
                    self.schema.add(table)
                elif table is not None:
                    add_to_table(table, line, number)
                else:
                    raise LineError("no table yet")
            except LineError:
                raise BadSchema(problem_line(name, number, "syntax error"))

    def include(self, including: str, number: int, path: str) -> None:
        """Reads the file of an include line, unless that has begun already."""
        name = posixpath.normpath(posixpath.join(posixpath.dirname(including), path))
        if name in self.begun:
            return
        try:
            text = read_text(name)
        except (OSError, UnicodeDecodeError):
            raise BadSchema(problem_line(including, number, "cannot read " + name))
        self.begun.add(name)
        self.read_lines(name, text)


def load_schema(path: str) -> Schema:
    reader = SchemaReader()
    reader.read_first(path)
    schema = reader.schema
    problems = find_problems(schema)
    if len(problems) > 0:
        raise BadSchema("".join([problem_line(schema.files[found.file], found.line, found.text)
                                 for found in problems]))
    return schema
