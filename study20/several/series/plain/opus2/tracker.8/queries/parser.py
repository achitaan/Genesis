"""Reads queries. From loose to tight: or, and, not."""

from errors import UsageError
from project.ownfields import is_field_name
from project.values import NOBODY, is_date, is_id, is_word
from project.worktime import NO_TIME, parse_time
from queries.conditions import (
    Both,
    Comparison,
    Condition,
    Either,
    Negation,
    OwnFieldComparison,
)
from queries.tokens import END, QUOTED, WORD, Token, split_tokens

EQUALITY = ["=", "!="]
SEARCH = ["=", "!=", "~"]
ORDER = ["=", "!=", "<", "<=", ">", ">="]
OPERATORS: dict[str, list[str]] = {
    "id": ORDER,
    "title": SEARCH,
    "status": EQUALITY,
    "priority": ORDER,
    "owner": SEARCH,
    "label": SEARCH,
    "needs": EQUALITY,
    "due": ORDER,
    "created": ORDER,
    "updated": ORDER,
    "worked": ORDER,
    "blocked": EQUALITY,
}
# For the fields of a project; which of them a field has depends on its kind.
ALL_OPERATORS = ["=", "!=", "~", "<", "<=", ">", ">="]


def parse_query(text: str) -> Condition:
    parser = Parser(split_tokens(text))
    condition = parser.parse_or()
    if parser.current().kind != END:
        raise UsageError("unexpected in the query: " + parser.current().text)
    return condition


def is_value_of(field: str, operator: str, value: str) -> bool:
    """Whether a field can be compared with this value by this operator."""
    if field in ["id", "priority", "needs"]:
        return is_id(value)
    if field == "status":
        return is_word(value)  # only the project tells which there are
    if field == "due":
        return is_date(value) or (value == NOBODY and operator in EQUALITY)
    if field == "created" or field == "updated":
        return is_date(value)
    if field == "worked":
        return value == NO_TIME or parse_time(value) is not None
    if field == "blocked":
        return value == "yes" or value == "no"
    return True


class Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.position = 0

    def current(self) -> Token:
        return self.tokens[self.position]

    def take(self) -> Token:
        token = self.tokens[self.position]
        if token.kind == END:
            raise UsageError("the query is not complete")
        self.position += 1
        return token

    def parse_or(self) -> Condition:
        condition = self.parse_and()
        while self.current().is_word("or"):
            self.take()
            condition = Either(condition, self.parse_and())
        return condition

    def parse_and(self) -> Condition:
        condition = self.parse_not()
        while self.current().is_word("and"):
            self.take()
            condition = Both(condition, self.parse_not())
        return condition

    def parse_not(self) -> Condition:
        if self.current().is_word("not"):
            self.take()
            return Negation(self.parse_not())
        if self.current().is_sign("("):
            self.take()
            condition = self.parse_or()
            if not self.take().is_sign(")"):
                raise UsageError("a parenthesis in the query is not closed")
            return condition
        return self.parse_comparison()

    def parse_comparison(self) -> Condition:
        field = self.take()
        known = field.text in OPERATORS
        if field.kind != WORD or not (known or is_field_name(field.text)):
            raise UsageError("not a field: " + field.text)
        operator = self.take()
        allowed = OPERATORS[field.text] if known else ALL_OPERATORS
        if operator.text not in allowed or operator.kind == QUOTED:
            raise UsageError(f"{field.text} cannot be compared with {operator.text}")
        value = self.take()
        if value.kind != WORD and value.kind != QUOTED:
            raise UsageError("a value is missing before " + value.text)
        if not known:
            return OwnFieldComparison(field.text, operator.text, value.text)
        if not is_value_of(field.text, operator.text, value.text):
            raise UsageError(f"not a value of {field.text}: {value.text}")
        if field.text == "worked":
            return Comparison(field.text, operator.text, str(parse_time(value.text) or 0))
        return Comparison(field.text, operator.text, value.text)
