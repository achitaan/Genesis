"""The query language. parse() turns a query into a test of one issue."""
import operator
import re

from . import values
from .errors import UsageError

_TOKEN = re.compile(r"""
      (?P<space>\s+)
    | (?P<paren>[()])
    | (?P<op>!=|<=|>=|=|~|<|>)
    | (?P<quoted>"[^"]*")
    | (?P<word>[\w.-]+)
""", re.VERBOSE)

_ORDERED = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}


def _contains(actual, wanted):
    return wanted.lower() in actual.lower()


# Each field: (values of an issue, parser of VALUE, operators besides = and !=).
# A comparison with = holds if any of the issue's values equals VALUE.
_FIELDS = {
    "id": (lambda t, i: [i.id], values.parse_id, _ORDERED),
    "priority": (lambda t, i: [i.priority], values.parse_id, _ORDERED),
    "needs": (lambda t, i: i.needs, values.parse_id, {}),
    "title": (lambda t, i: [i.title], str, {"~": _contains}),
    "owner": (lambda t, i: [i.owner or "none"], str, {"~": _contains}),
    "label": (lambda t, i: i.labels or ["none"], str, {"~": _contains}),
    "status": (lambda t, i: [i.status], values.parse_status, {}),
    "created": (lambda t, i: [i.created], values.parse_date, _ORDERED),
    "updated": (lambda t, i: [i.updated], values.parse_date, _ORDERED),
    "blocked": (lambda t, i: ["yes" if t.blocked(i) else "no"],
                lambda text: _yes_or_no(text), {}),
}


def _yes_or_no(text):
    if text not in ("yes", "no"):
        raise ValueError("yes or no expected")
    return text


def _comparison(field, sign, value):
    try:
        read, parse_value, extra = _FIELDS[field]
        wanted = parse_value(value)
        holds = operator.eq if sign in ("=", "!=") else extra[sign]
    except (KeyError, ValueError):
        raise UsageError(f"wrong comparison {field} {sign} {value}") from None

    def test(tracker, issue):
        found = any(holds(actual, wanted) for actual in read(tracker, issue))
        return not found if sign == "!=" else found

    return test


def _tokenize(text):
    tokens = []
    position = 0
    while position < len(text):
        match = _TOKEN.match(text, position)
        if not match:
            raise UsageError("unreadable query")
        if match.lastgroup != "space":
            tokens.append((match.lastgroup, match.group()))
        position = match.end()
    return tokens


class _Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0

    def take(self):
        if self.position == len(self.tokens):
            raise UsageError("query ends too early")
        self.position += 1
        return self.tokens[self.position - 1]

    def accept(self, text):
        if self.position < len(self.tokens) and self.tokens[self.position][1] == text:
            self.position += 1
            return True
        return False

    def any_of(self):
        tests = [self.all_of()]
        while self.accept("or"):
            tests.append(self.all_of())
        return lambda t, i: any(test(t, i) for test in tests)

    def all_of(self):
        tests = [self.negation()]
        while self.accept("and"):
            tests.append(self.negation())
        return lambda t, i: all(test(t, i) for test in tests)

    def negation(self):
        negated = False
        while self.accept("not"):
            negated = not negated
        test = self.primary()
        if negated:
            return lambda t, i: not test(t, i)
        return test

    def primary(self):
        if self.accept("("):
            test = self.any_of()
            if not self.accept(")"):
                raise UsageError("missing )")
            return test
        field_kind, field = self.take()
        sign_kind, sign = self.take()
        value_kind, value = self.take()
        if (field_kind != "word" or sign_kind != "op"
                or value_kind not in ("word", "quoted")):
            raise UsageError("comparison expected")
        if value_kind == "quoted":
            value = value[1:-1]
        return _comparison(field, sign, value)


def parse(text):
    """A function (tracker, issue) -> bool for the query text."""
    parser = _Parser(_tokenize(text))
    try:
        test = parser.any_of()
    except RecursionError:
        raise UsageError("query nested too deeply") from None
    if parser.position != len(parser.tokens):
        raise UsageError("surplus text in query")
    return test
