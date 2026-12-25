"""Splits a formula into tokens."""

from dataclasses import dataclass

from places import DIGITS, LETTERS, is_row_number

NUMBER = "number"
TEXT = "text"
WORD = "word"
REFERENCE = "reference"
LOST_REFERENCE = "lost reference"
SIGN = "sign"
END = "end"

LOST = "#REF!"
TWO_CHARACTER_SIGNS = ["<>", "<=", ">="]
ONE_CHARACTER_SIGNS = "=<>&+-*/(),"


class FormulaSyntaxError(Exception):
    """The formula is wrong."""


@dataclass
class Token:
    kind: str
    text: str
    start: int


def _skip(text: str, position: int, characters: str) -> int:
    """The first position from here on that holds none of the characters."""
    while position < len(text) and text[position] in characters:
        position += 1
    return position


def _corner_end(text: str, start: int) -> int:
    """The end of a corner such as `$B12` that starts here, or -1."""
    position = start
    if text[position : position + 1] == "$":
        position += 1
    if position >= len(text) or text[position] not in LETTERS:
        return -1
    position += 1
    if text[position : position + 1] == "$":
        position += 1
    end = _skip(text, position, DIGITS)
    return end if is_row_number(text[position:end]) else -1


def _reference_end(text: str, start: int) -> int:
    """The end of a cell or area reference that starts here, or -1."""
    end = _corner_end(text, start)
    if end != -1 and text[end : end + 1] == ":":
        second = _corner_end(text, end + 1)
        if second != -1:
            return second
    return end


def _number_end(text: str, start: int) -> int:
    end = _skip(text, start, DIGITS)
    if text[end : end + 1] == ".":
        decimals_end = _skip(text, end + 1, DIGITS)
        if decimals_end > end + 1:
            return decimals_end
    return end


def _text_end(text: str, start: int) -> int:
    """The position after the closing quote of the text that starts here."""
    position = start + 1
    while position < len(text):
        if text[position] != '"':
            position += 1
        elif text[position + 1 : position + 2] == '"':
            position += 2
        else:
            return position + 1
    raise FormulaSyntaxError("text without an end")


def _next_token(text: str, start: int) -> Token:
    char = text[start]
    if char in DIGITS:
        return Token(NUMBER, text[start : _number_end(text, start)], start)
    if char == '"':
        return Token(TEXT, text[start : _text_end(text, start)], start)
    if char in LETTERS or char == "$":
        end = _reference_end(text, start)
        if end != -1:
            return Token(REFERENCE, text[start:end], start)
        end = _skip(text, start, LETTERS)
        if end == start:
            raise FormulaSyntaxError("a $ without a reference")
        return Token(WORD, text[start:end], start)
    if text.startswith(LOST, start):
        return Token(LOST_REFERENCE, LOST, start)
    if text[start : start + 2] in TWO_CHARACTER_SIGNS:
        return Token(SIGN, text[start : start + 2], start)
    if char in ONE_CHARACTER_SIGNS:
        return Token(SIGN, char, start)
    raise FormulaSyntaxError("unknown character")


def tokenize(text: str) -> list[Token]:
    """The tokens of the formula text after its `=`, closed by an END token."""
    tokens: list[Token] = []
    position = 0
    while position < len(text):
        if text[position].isspace():
            position += 1
            continue
        token = _next_token(text, position)
        tokens.append(token)
        position += len(token.text)
    tokens.append(Token(END, "", len(text)))
    return tokens
