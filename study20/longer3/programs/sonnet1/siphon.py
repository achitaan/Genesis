#!/usr/bin/env python3
"""siphon: an in-memory table store with a pipeline query language.

Each input line is handled in three phases: tokenize and parse (all syntax
errors), static checking (names and types, which also plans the query), and
execution.  Checking returns closures, so execution cannot fail.
"""
import operator
import re
import sys
from dataclasses import dataclass

INT, TEXT, BOOL = "int", "text", "bool"

RESERVED = frozenset(
    "table row from where set join on group count as sum max sort desc keep top "
    "or and not is null int text".split()
)

TOKEN_RE = re.compile(
    r"(?P<space> +)"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
    r"|(?P<int>[0-9]+)"
    r"|(?P<text>'[^']*')"
    r"|(?P<symbol>!=|<=|>=|[(),|:=<>+\-*/])"
)


class SiphonError(Exception):
    """A statement error; the message is the E of 'line N: E'."""


def syntax_error():
    return SiphonError("syntax")


def unknown(name):
    return SiphonError(f"unknown {name}")


def duplicate(name):
    return SiphonError(f"duplicate {name}")


def type_error():
    return SiphonError("type")


# ---------------------------------------------------------------- tokens

@dataclass(frozen=True)
class Token:
    kind: str   # name, word (reserved), int, text, symbol, end
    value: object


def tokenize(line):
    tokens, pos = [], 0
    while pos < len(line):
        match = TOKEN_RE.match(line, pos)
        if not match:
            raise syntax_error()
        pos = match.end()
        kind, value = match.lastgroup, match.group()
        if kind == "space":
            continue
        if kind == "int":
            value = int(value)
        elif kind == "text":
            value = value[1:-1]
        elif kind == "name" and value in RESERVED:
            kind = "word"
        tokens.append(Token(kind, value))
    tokens.append(Token("end", None))
    return tokens


# ---------------------------------------------------------------- parser

class Parser:
    """Recursive descent parser producing tuples.

    Expressions are ("lit", type, value), ("col", name),
    ("unary", op, operand) or ("binary", op, left, right).
    """

    COMPARISONS = ("=", "!=", "<", "<=", ">", ">=")

    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    @property
    def current(self):
        return self.tokens[self.pos]

    def advance(self):
        token = self.current
        self.pos += 1
        return token

    def accept(self, *values):
        """Consume and return a matching symbol or reserved word, else None."""
        token = self.current
        if token.kind in ("symbol", "word") and token.value in values:
            self.pos += 1
            return token.value
        return None

    def expect(self, *values):
        value = self.accept(*values)
        if value is None:
            raise syntax_error()
        return value

    def expect_kind(self, kind):
        if self.current.kind != kind:
            raise syntax_error()
        return self.advance().value

    def name(self):
        return self.expect_kind("name")

    def comma_list(self, item):
        items = [item()]
        while self.accept(","):
            items.append(item())
        return items

    def parenthesised_list(self, item):
        self.expect("(")
        items = self.comma_list(item)
        self.expect(")")
        return items

    def statement(self):
        keyword = self.expect("table", "row", "from")
        if keyword == "table":
            result = ("table", self.name(),
                      self.parenthesised_list(self.column_definition))
        elif keyword == "row":
            result = ("row", self.name(), self.parenthesised_list(self.value))
        else:
            table = self.name()
            stages = []
            while self.accept("|"):
                stages.append(self.stage())
            result = ("from", table, stages)
        self.expect_kind("end")
        return result

    def column_definition(self):
        return self.name(), self.expect("int", "text")

    def value(self):
        """Return (type, value); null has type None."""
        if self.accept("null"):
            return None, None
        if self.accept("-"):
            return INT, -self.expect_kind("int")
        if self.current.kind == "text":
            return TEXT, self.advance().value
        return INT, self.expect_kind("int")

    def stage(self):
        keyword = self.expect("where", "set", "join", "group", "sort", "keep", "top")
        if keyword == "where":
            return ("where", self.expression())
        if keyword == "set":
            column = self.name()
            self.expect("=")
            return ("set", column, self.expression())
        if keyword == "join":
            table = self.name()
            self.expect("on")
            left = self.name()
            self.expect("=")
            return ("join", table, left, self.name())
        if keyword == "group":
            keys = self.comma_list(self.name)
            self.expect(":")
            return ("group", keys, self.comma_list(self.aggregate))
        if keyword == "sort":
            return ("sort", self.comma_list(self.sort_key))
        if keyword == "keep":
            return ("keep", self.comma_list(self.name))
        return ("top", self.expect_kind("int"))

    def aggregate(self):
        function = self.expect("count", "sum", "max")
        source = None if function == "count" else self.name()
        self.expect("as")
        return function, source, self.name()

    def sort_key(self):
        return self.name(), self.accept("desc") is not None

    def expression(self):
        return self.left_associative(("or",), self.conjunction)

    def conjunction(self):
        return self.left_associative(("and",), self.negation)

    def negation(self):
        if self.accept("not"):
            return ("unary", "not", self.negation())
        return self.comparison()

    def comparison(self):
        left = self.sum()
        if self.accept("is"):
            self.expect("null")
            return ("unary", "is null", left)
        op = self.accept(*self.COMPARISONS)
        if op:
            return ("binary", op, left, self.sum())
        return left

    def sum(self):
        return self.left_associative(("+", "-"), self.product)

    def product(self):
        return self.left_associative(("*", "/"), self.unary)

    def left_associative(self, operators, operand):
        node = operand()
        while True:
            op = self.accept(*operators)
            if not op:
                return node
            node = ("binary", op, node, operand())

    def unary(self):
        if self.accept("-"):
            return ("unary", "-", self.unary())
        token = self.current
        if token.kind == "int":
            return ("lit", INT, self.advance().value)
        if token.kind == "text":
            return ("lit", TEXT, self.advance().value)
        if token.kind == "name":
            return ("col", self.advance().value)
        self.expect("(")
        node = self.expression()
        self.expect(")")
        return node


# ---------------------------------------------------------------- expressions

ARITHMETIC = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "/": lambda a, b: None if b == 0 else a // b,
}
COMPARE = {
    "=": operator.eq, "!=": operator.ne,
    "<": operator.lt, "<=": operator.le,
    ">": operator.gt, ">=": operator.ge,
}


def compile_expression(node, schema):
    """Type-check an expression; return (type, function of a row)."""
    kind = node[0]
    if kind == "lit":
        _, type_, value = node
        return type_, lambda row: value
    if kind == "col":
        index = schema.index_of(node[1])
        return schema.types[index], lambda row: row[index]
    if kind == "unary":
        return compile_unary(node[1], *compile_expression(node[2], schema))
    op = node[1]
    left_type, left = compile_expression(node[2], schema)
    right_type, right = compile_expression(node[3], schema)
    return compile_binary(op, left_type, left, right_type, right)


def compile_unary(op, type_, operand):
    if op == "is null":
        if type_ == BOOL:
            raise type_error()
        return BOOL, lambda row: operand(row) is None
    if op == "not":
        if type_ != BOOL:
            raise type_error()
        return BOOL, lambda row: not operand(row)
    if type_ != INT:
        raise type_error()

    def negate(row):
        value = operand(row)
        return None if value is None else -value

    return INT, negate


def compile_binary(op, left_type, left, right_type, right):
    if op in ("and", "or"):
        if left_type != BOOL or right_type != BOOL:
            raise type_error()
        if op == "and":
            return BOOL, lambda row: left(row) and right(row)
        return BOOL, lambda row: left(row) or right(row)

    if left_type != right_type or left_type == BOOL:
        raise type_error()

    if op in COMPARE:
        function, result_type, on_null = COMPARE[op], BOOL, False
    else:
        if left_type == TEXT and op != "+":
            raise type_error()
        function, result_type, on_null = ARITHMETIC[op], left_type, None

    def apply(row):
        a, b = left(row), right(row)
        if a is None or b is None:
            return on_null
        return function(a, b)

    return result_type, apply


# ---------------------------------------------------------------- tables

class Schema:
    def __init__(self, names, types):
        self.names = list(names)
        self.types = list(types)
        self._index = {name: i for i, name in enumerate(self.names)}

    def index_of(self, name):
        if name not in self._index:
            raise unknown(name)
        return self._index[name]

    def __contains__(self, name):
        return name in self._index


@dataclass
class Table:
    schema: Schema
    rows: list


def require_distinct(names):
    seen = set()
    for name in names:
        if name in seen:
            raise duplicate(name)
        seen.add(name)


# ---------------------------------------------------------------- stages
# Each planner checks one stage against the incoming schema and returns
# (outgoing schema, function from rows to rows).

def plan_where(store, schema, condition):
    type_, test = compile_expression(condition, schema)
    if type_ != BOOL:
        raise type_error()
    return schema, lambda rows: [row for row in rows if test(row)]


def plan_set(store, schema, column, expression):
    type_, evaluate = compile_expression(expression, schema)
    if type_ == BOOL:
        raise type_error()
    names, types = list(schema.names), list(schema.types)
    if column in schema:
        index = schema.index_of(column)
        types[index] = type_
    else:
        index = len(names)
        names.append(column)
        types.append(type_)

    def run(rows):
        return [row[:index] + (evaluate(row),) + row[index + 1:] for row in rows]

    return Schema(names, types), run


def plan_join(store, schema, table_name, left_column, right_column):
    other = store.table(table_name)
    left = schema.index_of(left_column)
    right = other.schema.index_of(right_column)
    if schema.types[left] != other.schema.types[right]:
        raise type_error()
    appended = [i for i in range(len(other.schema.names)) if i != right]
    for i in appended:
        if other.schema.names[i] in schema:
            raise duplicate(other.schema.names[i])
    result = Schema(schema.names + [other.schema.names[i] for i in appended],
                    schema.types + [other.schema.types[i] for i in appended])

    def run(rows):
        matches = {}
        for row in other.rows:
            if row[right] is not None:
                matches.setdefault(row[right], []).append(
                    tuple(row[i] for i in appended))
        return [row + extra
                for row in rows if row[left] is not None
                for extra in matches.get(row[left], ())]

    return result, run


def aggregate_count(values):
    return len(values)


def skipping_nulls(function):
    def aggregate(values):
        present = [v for v in values if v is not None]
        return function(present) if present else None
    return aggregate


AGGREGATES = {"sum": skipping_nulls(sum), "max": skipping_nulls(max)}


def plan_group(store, schema, keys, aggregates):
    names, types, key_indexes = [], [], []
    for key in keys:
        index = schema.index_of(key)
        if key in names:
            raise duplicate(key)
        names.append(key)
        types.append(schema.types[index])
        key_indexes.append(index)

    functions = []
    for function, source, result_name in aggregates:
        if function == "count":
            index, type_, apply = None, INT, aggregate_count
        else:
            index = schema.index_of(source)
            type_ = schema.types[index]
            if function == "sum" and type_ != INT:
                raise type_error()
            apply = AGGREGATES[function]
        if result_name in names:
            raise duplicate(result_name)
        names.append(result_name)
        types.append(type_)
        functions.append((index, apply))

    def run(rows):
        groups = {}
        for row in rows:
            groups.setdefault(tuple(row[i] for i in key_indexes), []).append(row)
        return [
            key + tuple(
                apply(members if index is None else [r[index] for r in members])
                for index, apply in functions)
            for key, members in groups.items()
        ]

    return Schema(names, types), run


def null_first(index):
    def key(row):
        value = row[index]
        return (0,) if value is None else (1, value)
    return key


def plan_sort(store, schema, sort_keys):
    resolved = [(schema.index_of(column), descending)
                for column, descending in sort_keys]

    def run(rows):
        rows = list(rows)
        # Stable sorts applied from the least significant key upwards.
        for index, descending in reversed(resolved):
            rows.sort(key=null_first(index), reverse=descending)
        return rows

    return schema, run


def plan_keep(store, schema, columns):
    indexes, seen = [], set()
    for column in columns:
        index = schema.index_of(column)
        if column in seen:
            raise duplicate(column)
        seen.add(column)
        indexes.append(index)
    result = Schema(columns, [schema.types[i] for i in indexes])
    return result, lambda rows: [tuple(row[i] for i in indexes) for row in rows]


def plan_top(store, schema, count):
    return schema, lambda rows: rows[:count]


PLANNERS = {
    "where": plan_where, "set": plan_set, "join": plan_join, "group": plan_group,
    "sort": plan_sort, "keep": plan_keep, "top": plan_top,
}


# ---------------------------------------------------------------- store

def format_table(schema, rows):
    cells = [["-" if v is None else str(v) for v in row] for row in rows]
    widths = [max([len(name)] + [len(row[i]) for row in cells])
              for i, name in enumerate(schema.names)]

    def format_line(values):
        aligned = (
            value.rjust(width) if type_ == INT else value.ljust(width)
            for value, width, type_ in zip(values, widths, schema.types))
        return "  ".join(aligned).rstrip(" ")

    lines = [format_line(schema.names)]
    lines.extend(format_line(row) for row in cells)
    lines.append(f"({len(rows)} rows)")
    return lines


class Store:
    def __init__(self):
        self.tables = {}

    def table(self, name):
        if name not in self.tables:
            raise unknown(name)
        return self.tables[name]

    def execute(self, line):
        """Run one statement and return its output lines."""
        statement = Parser(tokenize(line)).statement()
        handler = {"table": self.create, "row": self.insert, "from": self.query}
        return handler[statement[0]](*statement[1:])

    def create(self, name, columns):
        if name in self.tables:
            raise duplicate(name)
        names = [column for column, _ in columns]
        require_distinct(names)
        self.tables[name] = Table(Schema(names, [t for _, t in columns]), [])
        return []

    def insert(self, name, values):
        table = self.table(name)
        if len(values) != len(table.schema.names):
            raise SiphonError("count")
        for (type_, _), expected in zip(values, table.schema.types):
            if type_ is not None and type_ != expected:
                raise type_error()
        table.rows.append(tuple(value for _, value in values))
        return []

    def query(self, name, stages):
        table = self.table(name)
        schema, steps = table.schema, []
        for kind, *arguments in stages:
            schema, step = PLANNERS[kind](self, schema, *arguments)
            steps.append(step)
        rows = table.rows
        for step in steps:
            rows = step(rows)
        return format_table(schema, rows)


def main():
    sys.setrecursionlimit(20000)
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    store = Store()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        line = line.rstrip("\r")
        stripped = line.lstrip(" ")
        if not stripped or stripped.startswith("#"):
            continue
        try:
            output = store.execute(line)
        except SiphonError as error:
            output = [f"line {number}: {error}"]
        except RecursionError:
            output = [f"line {number}: syntax"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
