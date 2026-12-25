"""Reads a schema file together with the files that it includes."""
from schema.model import Index, Schema
from schema.parser import (
    LineError,
    parse_column,
    parse_include,
    parse_key,
    parse_names,
    parse_table,
)
from schema.paths import folder_of, simple_path


class ReadProblem(Exception):
    """The first line that cannot be used; the message says where and why."""


def read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def try_to_read(path: str) -> str | None:
    """The text of a file, or None if it cannot be read."""
    try:
        return read_text(path)
    except OSError:
        return None
    except UnicodeDecodeError:
        return None


class SchemaReader:
    def __init__(self) -> None:
        self.schema = Schema()
        self.begun: set[str] = set()  # simple paths of the files read so far
        self.in_table = False  # whether a line can belong to the last table

    def read_first(self, path: str) -> None:
        """Reads the file of the command line."""
        text = try_to_read(path)
        if text is None:
            raise ReadProblem(path + ":0: cannot read")
        self.begun.add(simple_path(path))
        self.read_lines(path, text)

    def read_lines(self, name: str, text: str) -> None:
        self.schema.files.append(name)
        file = len(self.schema.files) - 1
        self.in_table = False
        number = 0
        for raw in text.split("\n"):
            number += 1
            line = raw.replace("\t", " ").strip()
            if line == "" or line.startswith("#"):
                continue
            place = name + ":" + str(number) + ": "
            included = ""
            try:
                if line.split(" ")[0] == "include":
                    included = parse_include(line)
                else:
                    self.add_line(line, number, file)
            except LineError:
                raise ReadProblem(place + "syntax error")
            if included != "":
                self.include(simple_path(folder_of(name) + included), place)

    def include(self, path: str, place: str) -> None:
        if path not in self.begun:
            text = try_to_read(path)
            if text is None:
                raise ReadProblem(place + "cannot read " + path)
            self.begun.add(path)
            self.read_lines(path, text)
        self.in_table = False

    def add_line(self, line: str, number: int, file: int) -> None:
        first = line.split(" ")[0]
        if first == "table":
            table = parse_table(line, number)
            table.file = file
            self.schema.add(table)
            self.in_table = True
            return
        if not self.in_table:
            raise LineError("no table yet")
        table = self.schema.tables[-1]
        rest = line[len(first):]
        if first == "index" or first == "unique":
            table.indexes.append(Index(first == "unique", parse_names(rest), number, False))
        elif first == "key":
            table.key_lines.append(parse_key(rest, number))
        else:
            column = parse_column(line, number)
            table.columns.append(column)
            if column.unique:
                table.indexes.append(Index(True, [column.name], number, True))
