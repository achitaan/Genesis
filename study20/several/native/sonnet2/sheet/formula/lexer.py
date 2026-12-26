"""Splits the text after the `=` of a formula into tokens."""
from address import COLUMNS, DIGITS

NUMBER = "number"
STRING = "string"
REFERENCE = "reference"
BROKEN = "broken"
WORD = "word"
SIGN = "sign"
END = "end"

SIGNS = ["<>", "<=", ">=", "=", "<", ">", "&", "+", "-", "*", "/", "(", ")", ","]


class FormulaError(Exception):
    """The formula is wrong."""


class Token:
    """A token with the place it takes in the source."""

    def __init__(self, kind: str, text: str, start: int, end: int):
        self.kind = kind
        self.text = text
        self.start = start
        self.end = end


def skip_digits(source: str, position: int) -> int:
    while position < len(source) and source[position] in DIGITS:
        position += 1
    return position


def corner_end(source: str, position: int) -> int:
    """Where a corner such as $A$12 that starts here ends, or -1."""
    length = len(source)
    if position < length and source[position] == "$":
        position += 1
    if position >= length or source[position] not in COLUMNS:
        return -1
    position += 1
    if position < length and source[position] == "$":
        position += 1
    if position >= length or source[position] not in DIGITS or source[position] == "0":
        return -1
    end = position + 1
    while end < length and end < position + 3 and source[end] in DIGITS:
        end += 1
    return end


def read_string(source: str, start: int) -> Token:
    position = start + 1
    content = ""
    while position < len(source):
        if source[position] != '"':
            content += source[position]
            position += 1
        elif position + 1 < len(source) and source[position + 1] == '"':
            content += '"'
            position += 2
        else:
            return Token(STRING, content, start, position + 1)
    raise FormulaError("text not closed")


def read_number(source: str, start: int) -> Token:
    end = skip_digits(source, start)
    if end + 1 < len(source) and source[end] == "." and source[end + 1] in DIGITS:
        end = skip_digits(source, end + 1)
    return Token(NUMBER, source[start:end], start, end)


def read_name(source: str, start: int) -> Token:
    """A reference, or a word of letters."""
    end = corner_end(source, start)
    if end >= 0:
        if end < len(source) and source[end] == ":":
            second = corner_end(source, end + 1)
            if second >= 0:
                end = second
        return Token(REFERENCE, source[start:end], start, end)
    end = start
    while end < len(source) and source[end] in COLUMNS:
        end += 1
    if end == start:
        raise FormulaError("unexpected $")
    return Token(WORD, source[start:end], start, end)


def next_token(source: str, position: int) -> Token:
    char = source[position]
    if char == '"':
        return read_string(source, position)
    if char in DIGITS:
        return read_number(source, position)
    if char == "$" or char in COLUMNS:
        return read_name(source, position)
    if source.startswith("#REF!", position):
        return Token(BROKEN, "#REF!", position, position + 5)
    for sign in SIGNS:
        if source.startswith(sign, position):
            return Token(SIGN, sign, position, position + len(sign))
    raise FormulaError("unexpected character")


def tokenize(source: str) -> list[Token]:
    """All tokens, closed by one of kind END."""
    tokens: list[Token] = []
    position = 0
    while position < len(source):
        if source[position].isspace():
            position += 1
            continue
        token = next_token(source, position)
        tokens.append(token)
        position = token.end
    tokens.append(Token(END, "", position, position))
    return tokens
