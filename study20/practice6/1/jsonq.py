"""jsonq: run small path-and-filter queries over a JSON document.

Standard input holds one query per line, a line containing only "---", and
then the JSON document. Blank lines and lines starting with "#" are ignored
among the queries. Every query is compiled to a function that takes a value
and yields results, so filters combine by simply looping over one another.
"""
import json
import operator
import re
import sys
from functools import cmp_to_key
from itertools import groupby, islice

TOKEN = re.compile(r"""
    \s*(?:
      (?P<string>"(?:[^"\\]|\\.)*")
    | (?P<number>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)
    | (?P<field>\.[A-Za-z_]\w*)
    | (?P<word>[A-Za-z_]\w*)
    | (?P<op>//|==|!=|<=|>=|[-+*/%<>|,.:;()\[\]{}])
    )""", re.VERBOSE)

TYPE_ORDER = {"null": 0, "boolean": 1, "number": 2, "string": 3, "array": 4, "object": 5}
RESULT_LIMIT = 1000


class QueryError(Exception):
    """A query that cannot be compiled or that fails on the given data."""


def type_name(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    return {str: "string", list: "array", dict: "object"}[type(value)]


def compare(a, b):
    """Order any two JSON values: first by type, then by content."""
    kind_a, kind_b = type_name(a), type_name(b)
    if kind_a != kind_b:
        return TYPE_ORDER[kind_a] - TYPE_ORDER[kind_b]
    if kind_a == "array":
        for x, y in zip(a, b):
            if result := compare(x, y):
                return result
        return len(a) - len(b)
    if kind_a == "object":
        keys_a, keys_b = sorted(a), sorted(b)
        return compare(keys_a, keys_b) or compare([a[k] for k in keys_a], [b[k] for k in keys_b])
    if a is None:
        return 0
    return (a > b) - (a < b)


sort_key = cmp_to_key(compare)


def truthy(value):
    return value is not None and value is not False


def show(value):
    return json.dumps(value, ensure_ascii=False)


# --- arithmetic -----------------------------------------------------------

def is_numbers(a, b):
    return type_name(a) == type_name(b) == "number"


def add(a, b):
    if a is None:
        return b
    if b is None:
        return a
    if is_numbers(a, b) or type_name(a) == type_name(b) in ("string", "array"):
        return a + b
    if isinstance(a, dict) and isinstance(b, dict):
        return a | b
    raise QueryError(f"cannot add {type_name(a)} and {type_name(b)}")


def numeric(verb, function):
    def apply(a, b):
        if not is_numbers(a, b):
            raise QueryError(f"cannot {verb} {type_name(a)} and {type_name(b)}")
        try:
            result = function(a, b)
        except ZeroDivisionError:
            raise QueryError(f"cannot {verb} {show(a)} by zero") from None
        if isinstance(result, float) and result.is_integer():
            return int(result)
        return result
    return apply


BINARY = {
    "+": add,
    "-": numeric("subtract", operator.sub),
    "*": numeric("multiply", operator.mul),
    "/": numeric("divide", operator.truediv),
    "%": numeric("divide", operator.mod),
    "==": lambda a, b: compare(a, b) == 0,
    "!=": lambda a, b: compare(a, b) != 0,
    "<": lambda a, b: compare(a, b) < 0,
    "<=": lambda a, b: compare(a, b) <= 0,
    ">": lambda a, b: compare(a, b) > 0,
    ">=": lambda a, b: compare(a, b) >= 0,
}


# --- built-in functions ---------------------------------------------------

BUILTINS = {}


def builtin(name, arity=0):
    def register(function):
        BUILTINS[name, arity] = function
        return function
    return register


def expect(value, *kinds):
    if type_name(value) not in kinds:
        raise QueryError(f"expected {' or '.join(kinds)}, got {type_name(value)} {show(value)[:30]}")
    return value


def simple(name, kinds, function):
    """Register a one-in, one-out function that accepts only some types."""
    BUILTINS[name, 0] = lambda value: iter([function(expect(value, *kinds))])


simple("keys", ["object", "array"],
       lambda v: sorted(v) if isinstance(v, dict) else list(range(len(v))))
simple("length", ["string", "array", "object"], len)
simple("sort", ["array"], lambda v: sorted(v, key=sort_key))
simple("reverse", ["array", "string"], lambda v: v[::-1])
simple("min", ["array"], lambda v: min(v, key=sort_key, default=None))
simple("max", ["array"], lambda v: max(v, key=sort_key, default=None))
simple("floor", ["number"], lambda v: int(v // 1))
simple("upper", ["string"], str.upper)
simple("lower", ["string"], str.lower)
simple("to_entries", ["object"], lambda v: [{"key": k, "value": x} for k, x in v.items()])
simple("tostring", list(TYPE_ORDER), lambda v: v if isinstance(v, str) else show(v))
simple("type", list(TYPE_ORDER), type_name)
simple("not", list(TYPE_ORDER), lambda v: not truthy(v))


@builtin("add")
def add_all(value):
    total = None
    for item in expect(value, "array"):
        total = add(total, item)
    yield total


@builtin("unique")
def unique(value):
    ordered = sorted(expect(value, "array"), key=sort_key)
    yield [key.obj for key, _ in groupby(ordered, key=sort_key)]


@builtin("select", 1)
def select(value, condition):
    for verdict in condition(value):
        if truthy(verdict):
            yield value


@builtin("map", 1)
def map_items(value, function):
    yield [result for item in expect(value, "array") for result in function(item)]


@builtin("join", 1)
def join(value, separator):
    for glue in separator(value):
        yield glue.join(x if isinstance(x, str) else show(x) for x in expect(value, "array"))


@builtin("test", 1)
def test(value, pattern):
    for source in pattern(value):
        try:
            yield re.search(source, expect(value, "string")) is not None
        except re.error as error:
            raise QueryError(f"bad pattern {show(source)}: {error}") from None


def first_key(function):
    return lambda item: sort_key(list(function(item)))


@builtin("sort_by", 1)
def sort_by(value, function):
    yield sorted(expect(value, "array"), key=first_key(function))


@builtin("group_by", 1)
def group_by(value, function):
    key = first_key(function)
    yield [list(group) for _, group in groupby(sorted(expect(value, "array"), key=key), key=key)]


# --- compiler -------------------------------------------------------------

def tokenize(text):
    position = 0
    text = text.rstrip()
    while position < len(text):
        match = TOKEN.match(text, position)
        if not match:
            raise QueryError(f"unexpected character {text[position:].lstrip()[0]!r}")
        position = match.end()
        yield match.lastgroup, match[match.lastgroup]
    yield "end", ""


class Compiler:
    LEVELS = [{"or"}, {"and"}, {"==", "!=", "<", "<=", ">", ">="}, {"+", "-"}, {"*", "/", "%"}]

    def __init__(self, text):
        self.tokens = list(tokenize(text))
        self.index = 0

    def compile(self):
        function = self.pipe()
        if self.tokens[self.index][0] != "end":
            raise QueryError(f"unexpected {self.tokens[self.index][1]!r}")
        return function

    def accept(self, *texts):
        kind, text = self.tokens[self.index]
        if kind in ("op", "word") and text in texts:
            self.index += 1
            return text
        return None

    def require(self, text):
        if not self.accept(text):
            found = self.tokens[self.index][1] or "end of query"
            raise QueryError(f"expected {text!r} but found {found!r}")

    def pipe(self):
        left = self.comma()
        if self.accept("|"):
            right = self.pipe()
            return lambda v: (out for middle in left(v) for out in right(middle))
        return left

    def comma(self):
        parts = [self.fallback()]
        while self.accept(","):
            parts.append(self.fallback())
        if len(parts) == 1:
            return parts[0]
        return lambda v: (out for part in parts for out in part(v))

    def fallback(self):
        left = self.binary(0)
        if not self.accept("//"):
            return left
        right = self.fallback()

        def run(v):
            found = [out for out in left(v) if truthy(out)]
            return iter(found) if found else right(v)
        return run

    def binary(self, level):
        if level == len(self.LEVELS):
            return self.postfix()
        left = self.binary(level + 1)
        while op := self.accept(*self.LEVELS[level]):
            left = self.combine(op, left, self.binary(level + 1))
        return left

    @staticmethod
    def combine(op, left, right):
        if op in ("and", "or"):
            stop = op == "or"

            def logical(v):
                for a in left(v):
                    if truthy(a) == stop:
                        yield stop
                    else:
                        yield from (truthy(b) for b in right(v))
            return logical
        function = BINARY[op]
        return lambda v: (function(a, b) for b in right(v) for a in left(v))

    def postfix(self):
        function = self.primary()
        while True:
            kind, text = self.tokens[self.index]
            if kind == "field":
                self.index += 1
                function = self.step(function, lambda v, name=text[1:]: iter([name]))
            elif self.accept("["):
                function = self.bracket(function)
            else:
                return function

    @staticmethod
    def step(source, key):
        def run(v):
            for container in source(v):
                for k in key(v):
                    yield lookup(container, k)
        return run

    def bracket(self, source):
        if self.accept("]"):
            return lambda v: (item for box in source(v) for item in children(box))
        start = None if self.accept(":") else self.pipe()
        if start and self.accept("]"):
            return self.step(source, start)
        if start:
            self.require(":")
        stop = None if self.accept("]") else self.pipe()
        if stop:
            self.require("]")
        return lambda v: (expect(box, "array", "string")[slice(bound(start, v), bound(stop, v))]
                          for box in source(v))

    def primary(self):
        kind, text = self.tokens[self.index]
        self.index += 1
        if kind in ("string", "number"):
            try:
                constant = json.loads(text)
            except ValueError:
                raise QueryError(f"bad literal {text}") from None
            return lambda v: iter([constant])
        if kind == "field":
            return self.step(lambda v: iter([v]), lambda v: iter([text[1:]]))
        if kind == "word":
            return self.call(text)
        match text:
            case ".":
                return lambda v: iter([v])
            case "-":
                operand = self.postfix()
                return lambda v: (BINARY["-"](0, out) for out in operand(v))
            case "(":
                inner = self.pipe()
                self.require(")")
                return inner
            case "[":
                if self.accept("]"):
                    return lambda v: iter([[]])
                inner = self.pipe()
                self.require("]")
                return lambda v: iter([list(inner(v))])
            case "{":
                return self.object()
        raise QueryError(f"unexpected {text!r}" if text else "query ends too early")

    def call(self, name):
        if name in ("true", "false", "null"):
            constant = json.loads(name)
            return lambda v: iter([constant])
        arguments = []
        if self.accept("("):
            arguments.append(self.pipe())
            while self.accept(";"):
                arguments.append(self.pipe())
            self.require(")")
        function = BUILTINS.get((name, len(arguments)))
        if function is None:
            raise QueryError(f"unknown function {name}/{len(arguments)}")
        return lambda v: function(v, *arguments)

    def object(self):
        members = []
        while not self.accept("}"):
            if members:
                self.require(",")
            kind, text = self.tokens[self.index]
            if kind not in ("word", "string"):
                raise QueryError(f"bad object key {text!r}")
            self.index += 1
            key = json.loads(text) if kind == "string" else text
            value = self.fallback() if self.accept(":") else (lambda v, key=key: iter([lookup(v, key)]))
            members.append((key, value))

        def build(v, rest):
            if not rest:
                yield {}
                return
            (key, value), *others = rest
            for out in value(v):
                for tail in build(v, others):
                    yield {key: out} | tail
        return lambda v: build(v, members)


def lookup(container, key):
    if container is None:
        return None
    if isinstance(container, dict) and isinstance(key, str):
        return container.get(key)
    if isinstance(container, list) and type(key) is int:
        return container[key] if -len(container) <= key < len(container) else None
    raise QueryError(f"cannot look up {show(key)} in {type_name(container)}")


def children(value):
    return iter(value.values() if isinstance(expect(value, "array", "object"), dict) else value)


def bound(function, value):
    return None if function is None else int(expect(next(function(value), None), "number"))


def main():
    queries, separator, document = sys.stdin.read().partition("\n---\n")
    if not separator:
        sys.exit("jsonq: expected queries, a line '---', then JSON")
    try:
        data = json.loads(document)
    except ValueError as error:
        print(f"invalid JSON document: {error}")
        return
    for query in map(str.strip, queries.splitlines()):
        if not query or query.startswith("#"):
            continue
        print(">", query)
        try:
            for result in islice(Compiler(query).compile()(data), RESULT_LIMIT):
                print("  " + show(result))
        except QueryError as error:
            print("  error:", error)


if __name__ == "__main__":
    main()
