"""Splits a line of a design or script into tokens and reads them one by one."""
from errors import FormError

NAME = "name"
NUMBER = "number"
SYMBOL = "symbol"
END = "end"

DOUBLE_SYMBOLS = ["==", "!=", "<=", ">="]
SINGLE_SYMBOLS = "=:@()[]{},.'~+-<>&^|?"

MAX_WIDTH = 64
# Stands for every number that has more than 64 bits: it fits nowhere.
TOO_BIG = 1 << (MAX_WIDTH + 1)


class Token:
    def __init__(self, kind: str, text: str, value: int) -> None:
        self.kind = kind
        self.text = text
        self.value = value


def is_digit(ch: str) -> bool:
    return "0" <= ch <= "9"


def is_name_char(ch: str) -> bool:
    return "a" <= ch <= "z" or "A" <= ch <= "Z" or ch == "_" or is_digit(ch)


def number_value(word: str) -> int:
    base = 10
    digits = word
    if word.startswith("0x"):
        base = 16
        digits = word[2:].lower()
    elif word.startswith("0b"):
        base = 2
        digits = word[2:]
    if digits == "":
        raise FormError()
    value = 0
    for ch in digits:
        digit = "0123456789abcdef".find(ch)
        if digit < 0 or digit >= base:
            raise FormError()
        if value < TOO_BIG:
            value = value * base + digit
    return min(value, TOO_BIG)


def tokenize(line: str) -> list[Token]:
    tokens: list[Token] = []
    size = len(line)
    at = 0
    while at < size:
        ch = line[at]
        if ch == "#":
            break
        if ch == " " or ch == "\t":
            at += 1
        elif is_name_char(ch):
            start = at
            while at < size and is_name_char(line[at]):
                at += 1
            word = line[start:at]
            if is_digit(ch):
                tokens.append(Token(NUMBER, word, number_value(word)))
            else:
                tokens.append(Token(NAME, word, 0))
        elif line[at:at + 2] in DOUBLE_SYMBOLS:
            tokens.append(Token(SYMBOL, line[at:at + 2], 0))
            at += 2
        elif ch in SINGLE_SYMBOLS:
            tokens.append(Token(SYMBOL, ch, 0))
            at += 1
        else:
            raise FormError()
    return tokens


class TokenReader:
    """Walks through the tokens of one line; whatever does not fit is a FormError."""

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.at = 0
        self.end = Token(END, "", 0)

    def peek(self) -> Token:
        if self.at < len(self.tokens):
            return self.tokens[self.at]
        return self.end

    def at_end(self) -> bool:
        return self.at >= len(self.tokens)

    def finish(self) -> None:
        if not self.at_end():
            raise FormError()

    def sees(self, symbol: str) -> bool:
        token = self.peek()
        return token.kind == SYMBOL and token.text == symbol

    def accept(self, symbol: str) -> bool:
        if self.sees(symbol):
            self.at += 1
            return True
        return False

    def expect(self, symbol: str) -> None:
        if not self.accept(symbol):
            raise FormError()

    def name(self) -> str:
        token = self.peek()
        if token.kind != NAME:
            raise FormError()
        self.at += 1
        return token.text

    def number(self) -> int:
        token = self.peek()
        if token.kind != NUMBER:
            raise FormError()
        self.at += 1
        return token.value


def fits(value: int, width: int) -> bool:
    return value < (1 << width)
