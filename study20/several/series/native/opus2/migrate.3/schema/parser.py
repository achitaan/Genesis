"""Reads the lines of a schema file."""
from schema.model import Column, Index, KeyLine, Schema, Table

LETTERS = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"


class LineError(Exception):
    """A line is none of the forms of section 2."""


class SchemaSyntaxError(Exception):
    def __init__(self, line: int):
        super().__init__("syntax error in line " + str(line))
        self.line = line


def is_name(word: str) -> bool:
    if word == "" or word[0] not in LETTERS:
        return False
    for char in word:
        if char not in LETTERS and char not in DIGITS and char != "_":
            return False
    return True


def all_digits(text: str) -> bool:
    if text == "":
        return False
    for char in text:
        if char not in DIGITS:
            return False
    return True


def is_count(text: str, most: int) -> bool:
    """A number without leading zeros, at most `most`."""
    if not all_digits(text) or len(text) > 4:
        return False
    if len(text) > 1 and text[0] == "0":
        return False
    return int(text) <= most


def is_type(word: str) -> bool:
    if word in ["int", "bigint", "bool", "text", "date", "timestamp"]:
        return True
    if not word.endswith(")"):
        return False
    if word.startswith("varchar("):
        size = word[8:-1]
        return is_count(size, 9999) and size != "0"
    if word.startswith("decimal("):
        parts = word[8:-1].split(",")
        if len(parts) != 2 or not is_count(parts[0], 38) or parts[0] == "0":
            return False
        return is_count(parts[1], int(parts[0]))
    return False


def is_number(text: str) -> bool:
    body = text[1:] if text.startswith("-") else text
    parts = body.split(".")
    if len(parts) > 2:
        return False
    for part in parts:
        if not all_digits(part):
            return False
    return True


def quoted_end(line: str, start: int) -> int:
    """Where the quoted text that begins at start ends."""
    position = start + 1
    while position < len(line):
        if line[position] != "'":
            position += 1
        elif position + 1 < len(line) and line[position + 1] == "'":
            position += 2
        else:
            return position + 1
    raise LineError("quote not closed")


def split_words(line: str) -> list[str]:
    """Words separated by spaces; a quoted text is one word."""
    words: list[str] = []
    position = 0
    while position < len(line):
        if line[position] == " ":
            position += 1
            continue
        if line[position] == "'":
            end = quoted_end(line, position)
            if end < len(line) and line[end] != " ":
                raise LineError("text runs on")
        else:
            end = line.find(" ", position)
            if end < 0:
                end = len(line)
        words.append(line[position:end])
        position = end
    return words


def is_note(word: str) -> bool:
    """Whether a word of split_words is a quoted text that is not empty."""
    return word.startswith("'") and word != "''"


def set_reference(column: Column, target: str) -> None:
    parts = target.split(".")
    if len(parts) != 2 or not is_name(parts[0]) or not is_name(parts[1]):
        raise LineError("bad reference")
    column.ref_table = parts[0]
    column.ref_column = parts[1]


def parse_column(line: str, number: int) -> Column:
    words = split_words(line)
    if len(words) < 2 or not is_name(words[0]) or not is_type(words[1]):
        raise LineError("bad column")
    column = Column(words[0], words[1], number)
    seen: set[str] = set()
    index = 2
    while index < len(words):
        word = words[index]
        if word in seen:
            raise LineError("modifier twice")
        seen.add(word)
        if word == "key":
            column.key = True
        elif word == "null":
            column.null = True
        elif word == "unique":
            column.unique = True
        else:
            index += 1
            if index >= len(words):
                raise LineError("missing word")
            value = words[index]
            if word == "default":
                if not (value.startswith("'") or value == "true" or value == "false"
                        or is_number(value)):
                    raise LineError("bad value")
                column.default = value
            elif word == "->":
                set_reference(column, value)
            elif word == "was" and is_name(value):
                column.was = value
            elif word == "note" and is_note(value):
                column.note = value
            else:
                raise LineError("unknown modifier")
        index += 1
    if column.key and (column.null or column.unique):
        raise LineError("key with null or unique")
    return column


def parse_table(line: str, number: int) -> Table:
    words = split_words(line)
    if len(words) < 2 or not is_name(words[1]):
        raise LineError("bad table line")
    table = Table(words[1], "", number)
    rest = words[2:]
    if len(rest) >= 2 and rest[0] == "was" and is_name(rest[1]):
        table.was = rest[1]
        rest = rest[2:]
    if len(rest) >= 2 and rest[0] == "note" and is_note(rest[1]):
        table.note = rest[1]
        rest = rest[2:]
    if len(rest) > 0:
        raise LineError("bad table line")
    return table


def parse_names(rest: str) -> list[str]:
    """Different names, separated by commas."""
    names = [part.strip(" ") for part in rest.split(",")]
    for name in names:
        if not is_name(name):
            raise LineError("bad name")
    if len(set(names)) != len(names):
        raise LineError("column twice")
    return names


def parse_key(rest: str, number: int) -> KeyLine:
    names = parse_names(rest)
    if len(names) < 2:
        raise LineError("key line with one column")
    return KeyLine(names, number)


def add_line(schema: Schema, line: str, number: int) -> None:
    words = [word for word in line.split(" ") if word != ""]
    first = words[0]
    if first == "table":
        schema.add(parse_table(line, number))
        return
    if len(schema.tables) == 0:
        raise LineError("no table yet")
    table = schema.tables[-1]
    if first == "index" or first == "unique":
        names = parse_names(line[len(first):])
        table.indexes.append(Index(first == "unique", names, number, False))
        return
    if first == "key":
        table.key_lines.append(parse_key(line[len(first):], number))
        return
    column = parse_column(line, number)
    table.columns.append(column)
    if column.unique:
        table.indexes.append(Index(True, [column.name], number, True))


def parse_schema(text: str) -> Schema:
    schema = Schema()
    number = 0
    for raw in text.split("\n"):
        number += 1
        line = raw.replace("\t", " ").strip()
        if line == "" or line.startswith("#"):
            continue
        try:
            add_line(schema, line, number)
        except LineError:
            raise SchemaSyntaxError(number)
    return schema
