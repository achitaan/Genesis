"""Turning the text of a schema file into the model."""
from migratelib.schema import Column
from migratelib.schema import ColumnType
from migratelib.schema import Index
from migratelib.schema import KeyLine
from migratelib.schema import Reference
from migratelib.schema import Table

LOWER = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
NAME_REST = LOWER + DIGITS + "_"
PATH_CHARS = NAME_REST + LOWER.upper() + "./-"
PLAIN_TYPES = ["int", "bigint", "bool", "text", "date", "timestamp"]


class LineError(Exception):
    """A line that is not of any known form."""

    def __init__(self, line):
        super().__init__("syntax error")
        self.line = line


def made_of(text, chars):
    if text == "":
        return False
    for char in text:
        if char not in chars:
            return False
    return True


def is_name(text):
    return text != "" and text[0] in LOWER and made_of(text, NAME_REST)


def parse_count(text):
    """A number without leading zeros, or -1."""
    if not made_of(text, DIGITS) or len(text) > 6:
        return -1
    if len(text) > 1 and text[0] == "0":
        return -1
    return int(text)


def parse_type(word):
    """A ColumnType, or None."""
    if word in PLAIN_TYPES:
        return ColumnType(word, 0, 0)
    if not word.endswith(")"):
        return None
    if word.startswith("enum("):
        words = word[5:-1].split(",")
        if not all(is_name(item) for item in words) or len(set(words)) != len(words):
            return None
        return ColumnType("enum", 0, 0, words)
    if word.startswith("varchar("):
        size = parse_count(word[8:-1])
        if size < 1 or size > 9999:
            return None
        return ColumnType("varchar", size, 0)
    if word.startswith("decimal("):
        pieces = word[8:-1].split(",")
        if len(pieces) != 2:
            return None
        precision = parse_count(pieces[0])
        scale = parse_count(pieces[1])
        if precision < 1 or precision > 38 or scale < 0 or scale > precision:
            return None
        return ColumnType("decimal", precision, scale)
    return None


def is_number(word):
    if word.startswith("-"):
        word = word[1:]
    pieces = word.split(".")
    if len(pieces) > 2:
        return False
    for piece in pieces:
        if not made_of(piece, DIGITS):
            return False
    return True


def quoted_end(text, start):
    """The position after the text in quotes that begins at `start`, or -1."""
    position = start + 1
    while position < len(text):
        if text[position] != "'":
            position += 1
        elif position + 1 < len(text) and text[position + 1] == "'":
            position += 2
        else:
            return position + 1
    return -1


def split_words(text):
    """Words separated by spaces; a text in quotes is one word. None if broken."""
    result = []
    position = 0
    while position < len(text):
        if text[position] == " ":
            position += 1
            continue
        if text[position] == "'":
            end = quoted_end(text, position)
            if end == -1 or (end < len(text) and text[end] != " "):
                return None
        else:
            end = text.find(" ", position)
            if end == -1:
                end = len(text)
        result.append(text[position:end])
        position = end
    return result


def is_value(word):
    return word == "true" or word == "false" or word.startswith("'") or is_number(word)


def is_note(word):
    """A text in quotes that is not empty."""
    return word.startswith("'") and len(word) > 2


def parse_table(words, line):
    if len(words) < 2 or not is_name(words[1]):
        return None
    table = Table(words[1], None, line)
    rest = words[2:]
    if len(rest) >= 2 and rest[0] == "was" and is_name(rest[1]):
        table.was = rest[1]
        rest = rest[2:]
    if len(rest) == 2 and rest[0] == "note" and is_note(rest[1]):
        table.note = rest[1]
        rest = []
    return None if rest else table


def parse_names(text):
    """The names after the first word of the line, none twice; None if broken."""
    pieces = text.split(" ", 1)
    if len(pieces) != 2:
        return None
    columns = []
    for piece in pieces[1].split(","):
        name = piece.strip()
        if not is_name(name) or name in columns:
            return None
        columns.append(name)
    return columns


def parse_index(text, unique, table, line):
    columns = parse_names(text)
    return None if columns is None else Index(unique, table.name, columns, line)


def parse_key_line(text, line):
    columns = parse_names(text)
    return None if columns is None or len(columns) < 2 else KeyLine(columns, line)


def apply_modifier(column, words, position):
    """Read one modifier; returns the position after it, or -1."""
    word = words[position]
    argument = words[position + 1] if position + 1 < len(words) else ""
    if word == "key" and not column.key:
        column.key = True
        return position + 1
    if word == "null" and not column.null:
        column.null = True
        return position + 1
    if word == "unique" and not column.unique:
        column.unique = True
        return position + 1
    if word == "default" and column.default is None and is_value(argument):
        column.default = argument
        return position + 2
    if word == "->" and column.ref is None:
        pieces = argument.split(".")
        if len(pieces) != 2 or not is_name(pieces[0]) or not is_name(pieces[1]):
            return -1
        column.ref = Reference(pieces[0], pieces[1])
        return position + 2
    if word == "was" and column.was is None and is_name(argument):
        column.was = argument
        return position + 2
    if word == "note" and column.note is None and is_note(argument):
        column.note = argument
        return position + 2
    return -1


def parse_column(words, line):
    if len(words) < 2 or not is_name(words[0]):
        return None
    ctype = parse_type(words[1])
    if ctype is None:
        return None
    column = Column(words[0], ctype, line)
    position = 2
    while position < len(words):
        position = apply_modifier(column, words, position)
        if position == -1:
            return None
    if column.key and (column.null or column.unique):
        return None
    return column


def read_line(schema, table, text, line):
    """Add one line to the schema; returns the table that is now open."""
    first = text.split(" ")[0]
    if first == "table":
        words = split_words(text)
        found = None if words is None else parse_table(words, line)
        if found is None:
            raise LineError(line)
        schema.add(found)
        return found
    if table is None:
        raise LineError(line)
    if first == "index" or first == "unique":
        index = parse_index(text, first == "unique", table, line)
        if index is None:
            raise LineError(line)
        table.indexes.append(index)
        return table
    if first == "key":
        key_line = parse_key_line(text, line)
        if key_line is None:
            raise LineError(line)
        table.key_lines.append(key_line)
        return table
    words = split_words(text)
    column = None if words is None else parse_column(words, line)
    if column is None:
        raise LineError(line)
    table.columns.append(column)
    if column.unique:
        table.indexes.append(Index(True, table.name, [column.name], line))
    return table


def numbered_lines(content):
    """(number, text) of the lines that say something."""
    number = 0
    for raw in content.split("\n"):
        number += 1
        text = raw.replace("\t", " ").strip()
        if text != "" and not text.startswith("#"):
            yield number, text


def is_include(text):
    return text.split(" ")[0] == "include"


def parse_include(text, line):
    """The PATH of an include line."""
    words = [word for word in text.split(" ") if word != ""]
    if len(words) != 2 or not made_of(words[1], PATH_CHARS) or words[1].startswith("/"):
        raise LineError(line)
    return words[1]
