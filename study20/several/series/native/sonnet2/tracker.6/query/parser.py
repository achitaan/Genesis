"""Reads the text of a query."""
from model.dates import is_date
from model.own_fields import is_field_name
from model.times import time_minutes
from model.values import DIGITS, STATUSES, is_id
from query.nodes import AND, NOT, OR, TEST, Condition

WORD = "word"
QUOTED = "quoted"
SIGN = "sign"
END = "end"

WORD_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_.-" + DIGITS
SIGNS = ["!=", "<=", ">=", "=", "~", "<", ">", "(", ")"]
FIELDS = ["id", "priority", "needs", "title", "owner", "label", "status",
          "created", "updated", "blocked", "due", "worked"]
MAX_DEPTH = 2000


class QueryError(Exception):
    """The query is wrong."""


class Token:
    def __init__(self, kind: str, text: str):
        self.kind = kind
        self.text = text


def tokenize(source: str) -> list[Token]:
    tokens: list[Token] = []
    position = 0
    length = len(source)
    while position < length:
        char = source[position]
        if char.isspace():
            position += 1
        elif char == '"':
            end = source.find('"', position + 1)
            if end < 0:
                raise QueryError("quote not closed")
            tokens.append(Token(QUOTED, source[position + 1:end]))
            position = end + 1
        elif char in WORD_CHARS:
            end = position
            while end < length and source[end] in WORD_CHARS:
                end += 1
            tokens.append(Token(WORD, source[position:end]))
            position = end
        else:
            found = ""
            for sign in SIGNS:
                if found == "" and source.startswith(sign, position):
                    found = sign
            if found == "":
                raise QueryError("unexpected character")
            tokens.append(Token(SIGN, found))
            position += len(found)
    tokens.append(Token(END, ""))
    return tokens


def check_comparison(field: str, operator: str, value: str) -> None:
    if field not in FIELDS:
        # An own field: only the store can say what fits.
        if not is_field_name(field):
            raise QueryError("unknown field " + field)
        return
    if operator == "~" and field not in ["title", "owner", "label"]:
        raise QueryError("~ does not fit " + field)
    if operator in ["<", "<=", ">", ">="]:
        if field not in ["id", "priority", "created", "updated", "due", "worked"]:
            raise QueryError("no order for " + field)
    if field in ["id", "priority", "needs"] and not is_id(value):
        raise QueryError("number expected")
    if field == "worked" and value != "0m" and time_minutes(value) < 0:
        raise QueryError("time expected")
    if field == "status" and value not in STATUSES:
        raise QueryError("unknown status")
    if field in ["created", "updated"] and not is_date(value):
        raise QueryError("date expected")
    if field == "due" and not is_date(value):
        if value != "none" or operator not in ["=", "!="]:
            raise QueryError("date expected")
    if field == "blocked" and value not in ["yes", "no"]:
        raise QueryError("yes or no expected")


class Parser:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.index = 0
        self.depth = 0

    def take(self) -> Token:
        token = self.tokens[self.index]
        if token.kind != END:
            self.index += 1
        return token

    def accept(self, kind: str, text: str) -> bool:
        token = self.tokens[self.index]
        if token.kind == kind and token.text == text:
            self.index += 1
            return True
        return False

    def either(self) -> Condition:
        parts = [self.both()]
        while self.accept(WORD, "or"):
            parts.append(self.both())
        if len(parts) == 1:
            return parts[0]
        return Condition(OR, "", "", "", parts)

    def both(self) -> Condition:
        parts = [self.single()]
        while self.accept(WORD, "and"):
            parts.append(self.single())
        if len(parts) == 1:
            return parts[0]
        return Condition(AND, "", "", "", parts)

    def single(self) -> Condition:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise QueryError("nested too deeply")
        if self.accept(WORD, "not"):
            result = Condition(NOT, "", "", "", [self.single()])
        elif self.accept(SIGN, "("):
            result = self.either()
            if not self.accept(SIGN, ")"):
                raise QueryError("missing )")
        else:
            result = self.comparison()
        self.depth -= 1
        return result

    def comparison(self) -> Condition:
        field = self.take()
        operator = self.take()
        value = self.take()
        if field.kind != WORD or operator.kind != SIGN:
            raise QueryError("comparison expected")
        if operator.text == "(" or operator.text == ")":
            raise QueryError("operator expected")
        if value.kind != WORD and value.kind != QUOTED:
            raise QueryError("value expected")
        check_comparison(field.text, operator.text, value.text)
        own = field.text not in FIELDS
        return Condition(TEST, field.text, operator.text, value.text, [], own)


def parse_query(source: str) -> Condition:
    parser = Parser(tokenize(source))
    condition = parser.either()
    if parser.tokens[parser.index].kind != END:
        raise QueryError("something left over")
    return condition


def everything() -> Condition:
    """The query that finds all issues: an empty conjunction."""
    return Condition(AND, "", "", "", [])
