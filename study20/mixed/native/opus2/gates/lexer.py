"""Splits lines into symbols, names and numbers, for designs and scripts."""
from errors import FormError

NAME = "name"
NUMBER = "number"
SYMBOL = "symbol"
BAD = "bad"
END = "end"

LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_"
DIGITS = "0123456789"
HEX_DIGITS = "0123456789abcdefABCDEF"
PAIRS = ["==", "!=", "<=", ">="]
SINGLES = ":@=(),.[]{}'~+-<>&^|?"


class Token:
    def __init__(self, kind: str, text: str, value: int) -> None:
        self.kind = kind
        self.text = text
        self.value = value


def span(line: str, start: int, allowed: str) -> int:
    """The end of the characters from `allowed` that begin at `start`."""
    end = start
    while end < len(line) and line[end] in allowed:
        end += 1
    return end


def read_number(text: str) -> Token:
    """A token for letters and digits that begin with a digit."""
    base = 10
    digits = text
    allowed = DIGITS
    if text.startswith("0x"):
        base = 16
        digits = text[2:]
        allowed = HEX_DIGITS
    elif text.startswith("0b"):
        base = 2
        digits = text[2:]
        allowed = "01"
    if digits == "" or span(digits, 0, allowed) != len(digits):
        return Token(BAD, text, 0)
    return Token(NUMBER, text, int(digits, base))


def tokenize(line: str) -> list[Token]:
    """The tokens of a line without its comment; anything impossible becomes a BAD token."""
    tokens: list[Token] = []
    comment = line.find("#")
    if comment >= 0:
        line = line[:comment]
    position = 0
    while position < len(line):
        char = line[position]
        if char == " " or char == "\t":
            position += 1
            continue
        end = position + 1
        if char in LETTERS:
            end = span(line, position, LETTERS + DIGITS)
            tokens.append(Token(NAME, line[position:end], 0))
        elif char in DIGITS:
            end = span(line, position, LETTERS + DIGITS)
            tokens.append(read_number(line[position:end]))
        elif line[position:position + 2] in PAIRS:
            end = position + 2
            tokens.append(Token(SYMBOL, line[position:end], 0))
        elif char in SINGLES:
            tokens.append(Token(SYMBOL, char, 0))
        else:
            tokens.append(Token(BAD, char, 0))
        position = end
    return tokens


class TokenReader:
    """Walks through the tokens of one line."""

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.position = 0

    def at_end(self) -> bool:
        return self.position >= len(self.tokens)

    def at_symbol(self, text: str) -> bool:
        if self.at_end():
            return False
        token = self.tokens[self.position]
        return token.kind == SYMBOL and token.text == text

    def symbol(self) -> str:
        """The symbol that comes next, or an empty text."""
        if self.at_end() or self.tokens[self.position].kind != SYMBOL:
            return ""
        return self.tokens[self.position].text

    def kind(self) -> str:
        if self.at_end():
            return END
        return self.tokens[self.position].kind

    def skip(self) -> None:
        self.position += 1

    def accept(self, text: str) -> bool:
        if self.at_symbol(text):
            self.position += 1
            return True
        return False

    def expect(self, text: str) -> None:
        if not self.accept(text):
            raise FormError()

    def name(self) -> str:
        if self.kind() != NAME:
            raise FormError()
        self.position += 1
        return self.tokens[self.position - 1].text

    def number(self) -> int:
        if self.kind() != NUMBER:
            raise FormError()
        self.position += 1
        return self.tokens[self.position - 1].value

    def expect_end(self) -> None:
        if not self.at_end():
            raise FormError()
