"""The query language: turns text into a test for issues."""

import operator
import re

import values

TOKEN = re.compile(r'\s*(?:"([^"]*)"|([A-Za-z0-9_.-]+)|(!=|<=|>=|[=<>~()]))')
ORDER = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}
EQUAL = ("=", "!=")


def _day_or_none(raw):
    return "" if raw == "none" else values.day(raw)


def _yes_or_no(raw):
    return {"yes": True, "no": False}[raw]


# field: (reader of the value, operators, function giving the issue's values)
QUERY_FIELDS = {
    "id": (values.number, (*EQUAL, *ORDER), lambda project, issue: [issue.id]),
    "title": (str, (*EQUAL, "~"), lambda project, issue: [issue.title]),
    "status": (values.status, EQUAL, lambda project, issue: [issue.status]),
    "priority": (values.number, (*EQUAL, *ORDER), lambda project, issue: [issue.priority]),
    "owner": (str, (*EQUAL, "~"), lambda project, issue: [issue.owner or "none"]),
    "due": (_day_or_none, (*EQUAL, *ORDER), lambda project, issue: [issue.due]),
    "label": (str, (*EQUAL, "~"), lambda project, issue: issue.labels or ["none"]),
    "needs": (values.number, EQUAL, lambda project, issue: issue.needs),
    "blocked": (_yes_or_no, EQUAL, lambda project, issue: [bool(project.open_needs(issue))]),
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
        if kind != "word" or name not in QUERY_FIELDS or value_kind not in ("word", "quoted"):
            raise ValueError(name)
        read, signs, get = QUERY_FIELDS[name]
        if sign not in signs:
            raise ValueError(sign)
        value = read(raw)
        if sign == "~":
            return lambda project, issue: any(value.lower() in one.lower()
                                              for one in get(project, issue))
        if sign in EQUAL:
            return lambda project, issue: (value in get(project, issue)) == (sign == "=")
        if value == "":
            raise ValueError("none has no order")
        return lambda project, issue: any(ORDER[sign](one, value)
                                          for one in get(project, issue) if one != "")


def parse_query(source):
    """Return test(project, issue); raises ValueError for a wrong query."""
    try:
        return _Parser(source).whole()
    except (IndexError, KeyError) as error:
        raise ValueError(source) from error


SORT_KEYS = {
    "id": lambda issue: issue.id,
    "title": lambda issue: issue.title.lower(),
    "status": lambda issue: values.STATUSES.index(issue.status),
    "priority": lambda issue: issue.priority,
    "owner": lambda issue: issue.owner,
    "due": lambda issue: (not issue.due, issue.due),
    "created": lambda issue: issue.created,
    "updated": lambda issue: issue.updated,
}


def parse_sort(source):
    """Return a function that sorts a list of issues by `KEY,KEY:desc...`."""
    keys = []
    for part in source.split(","):
        name, colon, way = part.partition(":")
        if name not in SORT_KEYS or (colon and way != "desc"):
            raise ValueError(part)
        keys.append((SORT_KEYS[name], bool(colon)))

    def ordered(issues):
        issues = sorted(issues, key=SORT_KEYS["id"])
        for key, down in reversed(keys):
            issues.sort(key=key, reverse=down)
        return issues
    return ordered
