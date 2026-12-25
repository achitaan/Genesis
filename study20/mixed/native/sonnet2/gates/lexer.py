"""Splitting one line of a design or script into tokens."""

LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_"
DIGITS = "0123456789"
WORD = LETTERS + DIGITS
DOUBLE = ("==", "!=", "<=", ">=")
SINGLE = "<>=+-&^|~?:(){}[],.@'"


class Token:
    def __init__(self, kind, text, value):
        self.kind = kind  # "name", "number", "symbol" or "end"
        self.text = text
        self.value = value


class Bad(Exception):
    """The line is not what it should be."""


def number_value(word):
    base = 10
    digits = word
    allowed = DIGITS
    if word.startswith("0x"):
        base = 16
        digits = word[2:]
        allowed = DIGITS + "abcdefABCDEF"
    elif word.startswith("0b"):
        base = 2
        digits = word[2:]
        allowed = "01"
    if digits == "":
        raise Bad()
    for c in digits:
        if c not in allowed:
            raise Bad()
    digits = digits.lstrip("0")
    if digits == "":
        return 0
    if len(digits) > 70:
        raise Bad()
    return int(digits, base)


def tokenize(line):
    tokens = []
    i = 0
    length = len(line)
    while i < length:
        c = line[i]
        if c == "#":
            break
        if c == " " or c == "\t":
            i += 1
        elif c in WORD:
            j = i
            while j < length and line[j] in WORD:
                j += 1
            word = line[i:j]
            if c in DIGITS:
                tokens.append(Token("number", word, number_value(word)))
            else:
                tokens.append(Token("name", word, 0))
            i = j
        elif line[i:i + 2] in DOUBLE:
            tokens.append(Token("symbol", line[i:i + 2], 0))
            i += 2
        elif c in SINGLE:
            tokens.append(Token("symbol", c, 0))
            i += 1
        else:
            raise Bad()
    return tokens


class Cursor:
    """Reads the tokens of a line from left to right."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0

    def peek(self):
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return Token("end", "", 0)

    def done(self):
        return self.position >= len(self.tokens)

    def accept(self, symbol):
        token = self.peek()
        if token.kind == "symbol" and token.text == symbol:
            self.position += 1
            return True
        return False

    def expect(self, symbol):
        if not self.accept(symbol):
            raise Bad()

    def name(self):
        token = self.peek()
        if token.kind != "name":
            raise Bad()
        self.position += 1
        return token.text

    def number(self):
        token = self.peek()
        if token.kind != "number":
            raise Bad()
        self.position += 1
        return token.value

    def finish(self):
        if not self.done():
            raise Bad()
