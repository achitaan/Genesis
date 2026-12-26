"""Splits a line of a design or a script into tokens."""

from errors import SyntaxFault

LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_"
DIGITS = "0123456789"
HEX_DIGITS = "0123456789abcdefABCDEF"
NAME_CHARS = LETTERS + DIGITS
PAIRS = ["==", "!=", "<=", ">="]
SINGLES = "<>=(){}[],:.@'?~+-&^|"


class Token:
    def __init__(self, kind: str, text: str, value: int):
        self.kind = kind
        self.text = text
        self.value = value


def scan_while(text: str, start: int, allowed: str) -> int:
    end = start
    while end < len(text) and text[end] in allowed:
        end += 1
    return end


def number_token(line: str, start: int) -> tuple[Token, int]:
    base = 10
    allowed = DIGITS
    first = start
    prefix = line[start:start + 2]
    if prefix == "0x":
        base = 16
        allowed = HEX_DIGITS
        first = start + 2
    elif prefix == "0b":
        base = 2
        allowed = "01"
        first = start + 2
    end = scan_while(line, first, allowed)
    if end == first or (end < len(line) and line[end] in NAME_CHARS):
        raise SyntaxFault()
    digits = line[first:end].lstrip("0")
    # Anything longer than this cannot fit in 64 bits.
    value = 1 << 70
    if len(digits) <= 64:
        value = 0
        if digits != "":
            value = int(digits, base)
    return Token("number", line[start:end], value), end


def tokenize(line: str) -> list[Token]:
    """The tokens of one line, without its comment."""
    line = line.split("#")[0]
    tokens: list[Token] = []
    position = 0
    while position < len(line):
        char = line[position]
        if char == " " or char == "\t":
            position += 1
        elif char in LETTERS:
            end = scan_while(line, position, NAME_CHARS)
            tokens.append(Token("name", line[position:end], 0))
            position = end
        elif char in DIGITS:
            token, position = number_token(line, position)
            tokens.append(token)
        elif line[position:position + 2] in PAIRS:
            tokens.append(Token("symbol", line[position:position + 2], 0))
            position += 2
        elif char in SINGLES:
            tokens.append(Token("symbol", char, 0))
            position += 1
        else:
            raise SyntaxFault()
    return tokens


class Cursor:
    """Reads the tokens of a line from left to right."""

    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.position = 0

    def done(self) -> bool:
        return self.position >= len(self.tokens)

    def peek(self) -> str:
        """The next symbol, or an empty string if the next token is none."""
        if self.done() or self.tokens[self.position].kind != "symbol":
            return ""
        return self.tokens[self.position].text

    def peek_kind(self) -> str:
        if self.done():
            return ""
        return self.tokens[self.position].kind

    def accept(self, symbol: str) -> bool:
        if self.peek() == symbol:
            self.position += 1
            return True
        return False

    def expect(self, symbol: str) -> None:
        if not self.accept(symbol):
            raise SyntaxFault()

    def take(self, kind: str) -> Token:
        if self.peek_kind() != kind:
            raise SyntaxFault()
        token = self.tokens[self.position]
        self.position += 1
        return token

    def name(self) -> str:
        return self.take("name").text

    def number(self) -> int:
        return self.take("number").value

    def finish(self) -> None:
        if not self.done():
            raise SyntaxFault()
