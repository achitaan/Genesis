"""Divides formulas into their parts."""

from cells.positions import COLUMNS, DIGITS, Position, parse_cell
from errors import FormulaError

NUMBER = "number"
TEXT = "text"
WORD = "word"
REFERENCE = "reference"
BAD_REFERENCE = "bad reference"
SIGN = "sign"
END = "end"

BAD_REFERENCE_TEXT = "#REF!"
# The longer ones come first, so that `<=` is not read as `<`.
SIGNS = ["<>", "<=", ">=", "=", "<", ">", "&", "+", "-", "*", "/", "(", ")", ","]


class Token:
    """A part of a formula; text is as written there, starting at start."""

    def __init__(self, kind: str, text: str, start: int) -> None:
        self.kind = kind
        self.text = text
        self.start = start

    def end(self) -> int:
        return self.start + len(self.text)

    def is_sign(self, text: str) -> bool:
        return self.kind == SIGN and self.text == text


def parse_corner(text: str) -> Position | None:
    """Reads a cell with an optional `$` before its letter and number."""
    if text.startswith("$"):
        text = text[1:]
    if text[1:2] == "$":
        text = text[:1] + text[2:]
    return parse_cell(text)


def split_tokens(formula: str) -> list[Token]:
    """The parts after the first `=`, with a token of kind END at the end."""
    tokens: list[Token] = []
    position = 1
    while position < len(formula):
        if formula[position] in " \t":
            position += 1
            continue
        token = token_at(formula, position)
        tokens.append(token)
        position = token.end()
    tokens.append(Token(END, "", len(formula)))
    return tokens


def token_at(formula: str, start: int) -> Token:
    character = formula[start]
    if character in DIGITS:
        return Token(NUMBER, formula[start:number_end(formula, start)], start)
    if character == '"':
        return Token(TEXT, formula[start:text_end(formula, start)], start)
    if character in COLUMNS or character == "$":
        return word_at(formula, start)
    if formula.startswith(BAD_REFERENCE_TEXT, start):
        return Token(BAD_REFERENCE, BAD_REFERENCE_TEXT, start)
    for sign in SIGNS:
        if formula.startswith(sign, start):
            return Token(SIGN, sign, start)
    raise FormulaError()


def run_end(formula: str, start: int, characters: str) -> int:
    """The position after the run of these characters at start."""
    end = start
    while end < len(formula) and formula[end] in characters:
        end += 1
    return end


def number_end(formula: str, start: int) -> int:
    end = run_end(formula, start, DIGITS)
    if formula[end:end + 1] != ".":
        return end
    decimals_end = run_end(formula, end + 1, DIGITS)
    if decimals_end == end + 1:
        raise FormulaError()
    return decimals_end


def text_end(formula: str, start: int) -> int:
    position = start + 1
    while position < len(formula):
        if formula[position] != '"':
            position += 1
        elif formula[position:position + 2] == '""':
            position += 2
        else:
            return position + 1
    raise FormulaError()


def word_at(formula: str, start: int) -> Token:
    """A reference to a cell or an area, or a word of letters."""
    characters = COLUMNS + DIGITS + "$"
    end = run_end(formula, start, characters)
    word = formula[start:end]
    if parse_corner(word) is None:
        if run_end(word, 0, COLUMNS) != len(word):
            raise FormulaError()
        return Token(WORD, word, start)
    if formula[end:end + 1] == ":":
        area_end = run_end(formula, end + 1, characters)
        if parse_corner(formula[end + 1:area_end]) is None:
            raise FormulaError()
        end = area_end
    return Token(REFERENCE, formula[start:end], start)
