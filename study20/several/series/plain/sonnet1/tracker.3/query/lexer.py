"""Splits a query into tokens."""

from dataclasses import dataclass

from errors import UsageError

WORD = "word"
QUOTED = "quoted"
OPERATOR = "operator"
PARENTHESIS = "parenthesis"
END = "end"

WORD_CHARACTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-"
TWO_CHARACTER_OPERATORS = ["!=", "<=", ">="]
ONE_CHARACTER_OPERATORS = "=~<>"


@dataclass
class Token:
    kind: str
    text: str


def tokenize(query: str) -> list[Token]:
    """The tokens of the query, closed by an END token."""
    tokens: list[Token] = []
    position = 0
    while position < len(query):
        char = query[position]
        if char.isspace():
            position += 1
        elif char in WORD_CHARACTERS:
            start = position
            while position < len(query) and query[position] in WORD_CHARACTERS:
                position += 1
            tokens.append(Token(WORD, query[start:position]))
        elif char == '"':
            end = query.find('"', position + 1)
            if end == -1:
                raise UsageError("a quote in the query is not closed")
            tokens.append(Token(QUOTED, query[position + 1 : end]))
            position = end + 1
        elif char in "()":
            tokens.append(Token(PARENTHESIS, char))
            position += 1
        elif query[position : position + 2] in TWO_CHARACTER_OPERATORS:
            tokens.append(Token(OPERATOR, query[position : position + 2]))
            position += 2
        elif char in ONE_CHARACTER_OPERATORS:
            tokens.append(Token(OPERATOR, char))
            position += 1
        else:
            raise UsageError(f"{char!r} in the query")
    tokens.append(Token(END, ""))
    return tokens
