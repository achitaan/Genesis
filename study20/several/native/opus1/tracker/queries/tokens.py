"""Divides a query into its parts."""

from errors import UsageError

LOWER_CASE = "abcdefghijklmnopqrstuvwxyz"
WORD_CHARACTERS = LOWER_CASE + LOWER_CASE.upper() + "0123456789_.-"
# The longer ones come first, so that `<=` is not read as `<`.
SIGNS = ["!=", "<=", ">=", "=", "~", "<", ">", "(", ")"]

WORD = "word"
QUOTED = "quoted"
SIGN = "sign"
END = "end"


class Token:
    def __init__(self, kind: str, text: str) -> None:
        self.kind = kind
        self.text = text

    def is_word(self, text: str) -> bool:
        return self.kind == WORD and self.text == text

    def is_sign(self, text: str) -> bool:
        return self.kind == SIGN and self.text == text


def split_tokens(query: str) -> list[Token]:
    """The parts of the query, with a token of kind END at the end."""
    tokens: list[Token] = []
    position = 0
    while position < len(query):
        character = query[position]
        if character.isspace():
            position += 1
        elif character == '"':
            end = query.find('"', position + 1)
            if end < 0:
                raise UsageError("a quote in the query is not closed")
            tokens.append(Token(QUOTED, query[position + 1:end]))
            position = end + 1
        elif character in WORD_CHARACTERS:
            end = position
            while end < len(query) and query[end] in WORD_CHARACTERS:
                end += 1
            tokens.append(Token(WORD, query[position:end]))
            position = end
        else:
            sign = sign_at(query, position)
            tokens.append(Token(SIGN, sign))
            position += len(sign)
    tokens.append(Token(END, ""))
    return tokens


def sign_at(query: str, position: int) -> str:
    for sign in SIGNS:
        if query.startswith(sign, position):
            return sign
    raise UsageError("unexpected character in the query: " + query[position])
