"""The query language: turns text into a test for issues."""

import operator
import re

import values
from errors import refused
from fields import field_name

TOKEN = re.compile(r'\s*(?:"([^"]*)"|([A-Za-z0-9_.-]+)|(!=|<=|>=|[=<>~()]))')
ORDER = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}
EQUAL = ("=", "!=")


def _day_or_none(raw):
    return "" if raw == "none" else values.day(raw)


def _time_or_nothing(raw):
    return 0 if raw == "0m" else values.minutes(raw)


def _yes_or_no(raw):
    return {"yes": True, "no": False}[raw]


# field: (reader of the value, operators, function giving the issue's values)
QUERY_FIELDS = {
    "id": (values.number, (*EQUAL, *ORDER), lambda project, issue: [issue.id]),
    "title": (str, (*EQUAL, "~"), lambda project, issue: [issue.title]),
    "status": (values.name, EQUAL, lambda project, issue: [issue.status]),
    "priority": (values.number, (*EQUAL, *ORDER), lambda project, issue: [issue.priority]),
    "owner": (str, (*EQUAL, "~"), lambda project, issue: [issue.owner or "none"]),
    "due": (_day_or_none, (*EQUAL, *ORDER), lambda project, issue: [issue.due]),
    "label": (str, (*EQUAL, "~"), lambda project, issue: issue.labels or ["none"]),
    "needs": (values.number, EQUAL, lambda project, issue: issue.needs),
    "blocked": (_yes_or_no, EQUAL, lambda project, issue: [bool(project.open_needs(issue))]),
    "worked": (_time_or_nothing, (*EQUAL, *ORDER), lambda project, issue: [issue.minutes]),
    "created": (values.day, (*EQUAL, *ORDER), lambda project, issue: [issue.created]),
    "updated": (values.day, (*EQUAL, *ORDER), lambda project, issue: [issue.updated]),
}


def _tokens(source):
    found, position, source = [], 0, source.rstrip()
    while position < len(source):
        match = TOKEN.match(source, position)
        if not match:
            raise ValueError(source)
        found.append((("quoted", "word", "sign")[match.lastindex - 1], match[match.lastindex]))
        position = match.end()
    return found + [("end", "")]


class _Parser:
    def __init__(self, source):
        self.tokens = _tokens(source)
        self.checks = []        # of what only the project knows, from left to right

    def take(self):
        return self.tokens.pop(0)

    def accept(self, *token):
        if self.tokens[0] != token:
            return False
        self.tokens.pop(0)
        return True

    def whole(self):
        test = self.either()
        if self.take()[0] != "end":
            raise ValueError("text after the query")
        return test

    def either(self):
        tests = [self.both()]
        while self.accept("word", "or"):
            tests.append(self.both())
        return lambda project, issue: any(test(project, issue) for test in tests)

    def both(self):
        tests = [self.single()]
        while self.accept("word", "and"):
            tests.append(self.single())
        return lambda project, issue: all(test(project, issue) for test in tests)

    def single(self):
        if self.accept("word", "not"):
            test = self.single()
            return lambda project, issue: not test(project, issue)
        if self.accept("sign", "("):
            test = self.either()
            if not self.accept("sign", ")"):
                raise ValueError("no closing parenthesis")
            return test
        return self.comparison()

    def comparison(self):
        (kind, name), (_, sign), (value_kind, raw) = self.take(), self.take(), self.take()
        if kind != "word" or value_kind not in ("word", "quoted"):
            raise ValueError(name)
        if name not in QUERY_FIELDS:
            if sign not in (*EQUAL, *ORDER, "~"):
                raise ValueError(sign)
            own = _OwnComparison(field_name(name), sign, raw)
            self.checks.append(own.check)
            return own.test
        read, signs, get = QUERY_FIELDS[name]
        if sign not in signs:
            raise ValueError(sign)
        value = read(raw)
        if name == "status":
            self.checks.append(lambda project: project.check_status(value))
        if sign == "~":
            return lambda project, issue: any(value.lower() in one.lower()
                                              for one in get(project, issue))
        if sign in EQUAL:
            return lambda project, issue: (value in get(project, issue)) == (sign == "=")
        if value == "":
            raise ValueError("none has no order")
        return lambda project, issue: any(ORDER[sign](one, value)
                                          for one in get(project, issue) if one != "")


class _OwnComparison:
    """A comparison with a field that only the project knows."""

    def __init__(self, name, sign, raw):
        self.name, self.sign, self.raw = name, sign, raw

    def check(self, project):
        try:
            project.field(self.name).comparable(self.sign, self.raw)
        except ValueError:
            raise refused(f"{self.name} cannot be compared with {self.sign} {self.raw}")

    def test(self, project, issue):
        field, value = project.field(self.name), issue.own.get(self.name)
        wanted = field.comparable(self.sign, self.raw)
        if field.kind == "text":
            value = value or "none"
        if self.sign == "~":
            return wanted.lower() in value.lower()
        if self.sign in EQUAL:
            return (value == wanted) == (self.sign == "=")
        return value is not None and ORDER[self.sign](field.order(value), field.order(wanted))


class Query:
    def __init__(self, source):
        parser = _Parser(source)
        self.test, self.checks = parser.whole(), parser.checks

    def check(self, project):
        """Refuse a query that does not fit the project's statuses and own fields."""
        for check in self.checks:
            check(project)


def parse_query(source):
    """Return a Query; raises ValueError for a wrong one."""
    try:
        return Query(source)
    except (IndexError, KeyError) as error:
        raise ValueError(source) from error


SORT_KEYS = {
    "id": lambda issue: issue.id,
    "title": lambda issue: issue.title.lower(),
    "priority": lambda issue: issue.priority,
    "owner": lambda issue: issue.owner,
    "due": lambda issue: (not issue.due, issue.due),
    "worked": lambda issue: issue.minutes,
    "created": lambda issue: issue.created,
    "updated": lambda issue: issue.updated,
}


def parse_sort(source):
    """Return a function that sorts issues of a project by `KEY,KEY:desc...`."""
    keys = []
    for part in source.split(","):
        name, colon, way = part.partition(":")
        if colon and way != "desc":
            raise ValueError(part)
        keys.append((name if name in SORT_KEYS or name == "status" else field_name(name), bool(colon)))

    def key_of(project, name):
        if name in SORT_KEYS:
            return SORT_KEYS[name]
        if name == "status":
            return lambda issue: project.statuses.index(issue.status)
        field = project.field(name)
        return lambda issue: field.sort_key(issue.own.get(name))

    def ordered(project, issues):
        ways = [(key_of(project, name), down) for name, down in keys]
        issues = sorted(issues, key=SORT_KEYS["id"])
        for key, down in reversed(ways):
            issues.sort(key=key, reverse=down)
        return issues
    return ordered
