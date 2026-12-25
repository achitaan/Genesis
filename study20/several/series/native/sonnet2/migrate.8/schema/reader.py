"""Reads schema files."""

from errors import SchemaError
from files import read_text
from schema.checks import find_problems
from schema.lines import parse_column, parse_index, parse_key, parse_table
from schema.model import Schema, Table
from schema.paths import included_name, is_include_path, without_dots
from schema.words import split_words


def read_schema(path: str) -> Schema:
    """The schema of a file and the files that it includes; the file must
    exist and the schema have no problems."""
    content = read_text(path)
    if content is None:
        raise SchemaError([path + ":0: cannot read"])
    loader = Loader()
    loader.take_file(path, content)
    schema = loader.schema
    problems = [f"{schema.files[problem.file]}:{problem.line}: {problem.text}"
                for problem in find_problems(schema)]
    if problems:
        raise SchemaError(problems)
    return schema


class Loader:
    """Builds one schema out of the lines of all its files, in their order."""

    def __init__(self) -> None:
        self.schema = Schema()
        self.begun: set[str] = set()

    def take_file(self, name: str, content: str) -> None:
        file_number = len(self.schema.files)
        self.schema.files.append(name)
        self.begun.add(without_dots(name))
        current: Table | None = None
        number = 0
        for raw in content.split("\n"):
            number += 1
            line = raw.replace("\t", " ").strip()
            if line == "" or line.startswith("#"):
                continue
            place = f"{name}:{number}: "
            words = split_words(line)
            keyword = words[0]
            if keyword == "include":
                current = None
                self.include(name, words, place)
            elif keyword == "table":
                current = parse_table(words, number)
                if current is None:
                    raise SchemaError([place + "syntax error"])
                current.file = file_number
                self.schema.tables.append(current)
            elif current is None or not add_line(current, line, words, number):
                raise SchemaError([place + "syntax error"])

    def include(self, including: str, words: list[str], place: str) -> None:
        if len(words) != 2 or not is_include_path(words[1]):
            raise SchemaError([place + "syntax error"])
        name = included_name(including, words[1])
        if name in self.begun:
            return
        content = read_text(name)
        if content is None:
            raise SchemaError([place + "cannot read " + name])
        self.take_file(name, content)


def add_line(table: Table, line: str, words: list[str], number: int) -> bool:
    """Takes a line of a table over into it; False if its form is wrong."""
    keyword = words[0]
    if keyword == "index" or keyword == "unique":
        return parse_index(table, line[len(keyword):], keyword == "unique", number)
    if keyword == "key":
        return parse_key(table, line[len(keyword):], number)
    return parse_column(table, words, number)
