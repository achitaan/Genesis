#!/usr/bin/env python3
"""siphon: an in-memory table store with a pipeline query language.

Each input line goes through three phases:
  1. tokenize and parse the whole line (any problem is a "syntax" error);
  2. check it statically against the store, producing the work to be done;
  3. run that work. Nothing changes unless phases 1 and 2 succeed.
"""

import operator
import re
import sys
from dataclasses import dataclass

INT, TEXT, BOOL = "int", "text", "bool"

RESERVED = frozenset(
    "table row from int text null where set join on group count as sum max "
    "sort desc keep top or and not is".split()
)


class SiphonError(Exception):
    """A statement error; the message is the E of "line N: E"."""


def syntax_error():
    return SiphonError("syntax")


# ---------------------------------------------------------------- tokens

@dataclass(frozen=True)
class Token:
    kind: str    # "name", "word" (reserved), "int", "text", "symbol", "end"
    value: object


TOKEN_PATTERN = re.compile(
    r"(?P<space> +)"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
    r"|(?P<int>[0-9]+)"
    r"|(?P<text>'[^']*')"
    r"|(?P<symbol>!=|<=|>=|[(),|:=<>+\-*/])"
)


def tokenize(line):
    tokens = []
    position = 0
    while position < len(line):
        match = TOKEN_PATTERN.match(line, position)
        if not match:
            raise syntax_error()
        position = match.end()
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


# ---------------------------------------------------------------- expressions
#
# compile(columns) type-checks an expression against the current columns and
# returns (type, function from row to value). None stands for null.

COMPARISONS = {
    "=": operator.eq, "!=": operator.ne, "<": operator.lt,
    "<=": operator.le, ">": operator.gt, ">=": operator.ge,
}
ARITHMETIC = {
    "+": operator.add, "-": operator.sub, "*": operator.mul,
    "/": lambda a, b: None if b == 0 else a // b,
}


@dataclass
class Literal:
    value: object

    def compile(self, columns):
        value = self.value
        return (INT if isinstance(value, int) else TEXT), lambda row: value


@dataclass
class ColumnRef:
    name: str

    def compile(self, columns):
        index = column_index(columns, self.name)
        return columns[index].type, operator.itemgetter(index)


@dataclass
class Unary:
    op: str          # "-", "not" or "is null"
    operand: object

    def compile(self, columns):
        kind, value = self.operand.compile(columns)
        if self.op == "is null":
            require(kind != BOOL)
            return BOOL, lambda row: value(row) is None
        if self.op == "not":
            require(kind == BOOL)
            return BOOL, lambda row: not value(row)
        require(kind == INT)

        def negate(row):
            result = value(row)
            return None if result is None else -result
        return INT, negate


@dataclass
class Binary:
    op: str
    left: object
    right: object

    def compile(self, columns):
        left_kind, left = self.left.compile(columns)
        right_kind, right = self.right.compile(columns)
        require(left_kind == right_kind)
        if self.op in ("and", "or"):
            require(left_kind == BOOL)
            if self.op == "and":
                return BOOL, lambda row: left(row) and right(row)
            return BOOL, lambda row: left(row) or right(row)
        if self.op in COMPARISONS:
            require(left_kind != BOOL)
            compare = COMPARISONS[self.op]

            def comparison(row):
                a, b = left(row), right(row)
                return a is not None and b is not None and compare(a, b)
            return BOOL, comparison
        require(left_kind == INT or (self.op == "+" and left_kind == TEXT))
        apply = ARITHMETIC[self.op]

        def arithmetic(row):
            a, b = left(row), right(row)
            return None if a is None or b is None else apply(a, b)
        return left_kind, arithmetic


def require(condition):
    if not condition:
        raise SiphonError("type")


# ---------------------------------------------------------------- tables

@dataclass(frozen=True)
class Column:
    name: str
    type: str


@dataclass
class Table:
    columns: list
    rows: list   # list of tuples


def column_index(columns, name):
    for index, column in enumerate(columns):
        if column.name == name:
            return index
    raise SiphonError(f"unknown {name}")


def lookup_table(store, name):
    if name not in store:
        raise SiphonError(f"unknown {name}")
    return store[name]


def check_distinct(names):
    seen = set()
    for name in names:
        if name in seen:
            raise SiphonError(f"duplicate {name}")
        seen.add(name)


# ---------------------------------------------------------------- stages
#
# apply(table, store) performs the static checks of one stage, then returns a
# new table. Static errors depend only on column types, never on the rows.

@dataclass
class Where:
    expression: object

    def apply(self, table, store):
        kind, test = self.expression.compile(table.columns)
        require(kind == BOOL)
        return Table(table.columns, [row for row in table.rows if test(row)])


@dataclass
class Set:
    name: str
    expression: object

    def apply(self, table, store):
        kind, value = self.expression.compile(table.columns)
        require(kind != BOOL)
        columns = list(table.columns)
        names = [column.name for column in columns]
        index = names.index(self.name) if self.name in names else len(columns)
        columns[index:index + 1] = [Column(self.name, kind)]
        rows = [row[:index] + (value(row),) + row[index + 1:]
                for row in table.rows]
        return Table(columns, rows)


@dataclass
class Join:
    table_name: str
    left_name: str
    right_name: str

    def apply(self, table, store):
        other = lookup_table(store, self.table_name)
        left = column_index(table.columns, self.left_name)
        right = column_index(other.columns, self.right_name)
        require(table.columns[left].type == other.columns[right].type)
        appended = [i for i in range(len(other.columns)) if i != right]
        columns = table.columns + [other.columns[i] for i in appended]
        check_distinct(column.name for column in columns)

        matches = {}
        for row in other.rows:
            if row[right] is not None:
                matches.setdefault(row[right], []).append(
                    tuple(row[i] for i in appended))
        rows = [row + extra
                for row in table.rows
                for extra in matches.get(row[left], ())]
        return Table(columns, rows)


@dataclass
class Aggregate:
    function: str          # "count", "sum" or "max"
    source: str            # None for count
    name: str

    def compute(self, index, rows):
        if self.function == "count":
            return len(rows)
        values = [row[index] for row in rows if row[index] is not None]
        if not values:
            return None
        return sum(values) if self.function == "sum" else max(values)


@dataclass
class Group:
    keys: list
    aggregates: list

    def apply(self, table, store):
        columns, key_indexes, names = [], [], set()

        def add_column(name, kind):
            if name in names:
                raise SiphonError(f"duplicate {name}")
            names.add(name)
            columns.append(Column(name, kind))

        for key in self.keys:
            index = column_index(table.columns, key)
            key_indexes.append(index)
            add_column(key, table.columns[index].type)

        sources = []
        for aggregate in self.aggregates:
            index, kind = None, INT
            if aggregate.source is not None:
                index = column_index(table.columns, aggregate.source)
                source_kind = table.columns[index].type
                if aggregate.function == "sum":
                    require(source_kind == INT)
                else:
                    kind = source_kind
            sources.append(index)
            add_column(aggregate.name, kind)

        groups = {}   # insertion order is order of first appearance
        for row in table.rows:
            groups.setdefault(tuple(row[i] for i in key_indexes), []).append(row)
        rows = [
            key + tuple(aggregate.compute(index, members)
                        for aggregate, index in zip(self.aggregates, sources))
            for key, members in groups.items()
        ]
        return Table(columns, rows)


@dataclass
class Sort:
    keys: list   # (column name, descending)

    def apply(self, table, store):
        indexed = [(column_index(table.columns, name), descending)
                   for name, descending in self.keys]
        rows = list(table.rows)
        # Stable sorts from the least significant key; reverse keeps tie order.
        for index, descending in reversed(indexed):
            rows.sort(
                key=lambda row: (False, 0) if row[index] is None
                else (True, row[index]),
                reverse=descending)
        return Table(table.columns, rows)


@dataclass
class Keep:
    names: list

    def apply(self, table, store):
        indexes, seen = [], set()
        for name in self.names:
            indexes.append(column_index(table.columns, name))
            if name in seen:
                raise SiphonError(f"duplicate {name}")
            seen.add(name)
        return Table([table.columns[i] for i in indexes],
                     [tuple(row[i] for i in indexes) for row in table.rows])


@dataclass
class Top:
    count: int

    def apply(self, table, store):
        return Table(table.columns, table.rows[:self.count])


# ---------------------------------------------------------------- statements

@dataclass
class CreateTable:
    name: str
    columns: list

    def execute(self, store):
        if self.name in store:
            raise SiphonError(f"duplicate {self.name}")
        check_distinct(column.name for column in self.columns)
        store[self.name] = Table(self.columns, [])


@dataclass
class InsertRow:
    name: str
    values: list

    def execute(self, store):
        table = lookup_table(store, self.name)
        if len(self.values) != len(table.columns):
            raise SiphonError("count")
        for value, column in zip(self.values, table.columns):
            expected = int if column.type == INT else str
            require(value is None or isinstance(value, expected))
        table.rows.append(tuple(self.values))


@dataclass
class Query:
    source: str
    stages: list

    def execute(self, store):
        table = lookup_table(store, self.source)
        for stage in self.stages:
            table = stage.apply(table, store)
        print_table(table)


def print_table(table):
    cells = [[column.name for column in table.columns]]
    cells += [["-" if value is None else str(value) for value in row]
              for row in table.rows]
    widths = [max(map(len, column)) for column in zip(*cells)]
    for line in cells:
        padded = (
            cell.rjust(width) if column.type == INT else cell.ljust(width)
            for cell, width, column in zip(line, widths, table.columns))
        print("  ".join(padded).rstrip(" "))
    print(f"({len(table.rows)} rows)")


# ---------------------------------------------------------------- parser

class Parser:
    """Recursive-descent parser for one line."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0

    # -- token helpers

    @property
    def current(self):
        return self.tokens[self.position]

    def advance(self):
        token = self.current
        self.position += 1
        return token

    def accept(self, *values):
        """Consume and return the next reserved word or symbol if listed."""
        token = self.current
        if token.kind in ("word", "symbol") and token.value in values:
            self.position += 1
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

    # -- statements

    def statement(self):
        keyword = self.expect("table", "row", "from")
        if keyword == "table":
            result = CreateTable(
                self.name(), self.parenthesised_list(self.column_definition))
        elif keyword == "row":
            result = InsertRow(self.name(), self.parenthesised_list(self.value))
        else:
            source = self.name()
            stages = []
            while self.accept("|"):
                stages.append(self.stage())
            result = Query(source, stages)
        if self.current.kind != "end":
            raise syntax_error()
        return result

    def column_definition(self):
        return Column(self.name(), self.expect(INT, TEXT))

    def value(self):
        if self.accept("null"):
            return None
        if self.accept("-"):
            return -self.expect_kind("int")
        if self.current.kind in ("int", "text"):
            return self.advance().value
        raise syntax_error()

    def stage(self):
        keyword = self.expect(
            "where", "set", "join", "group", "sort", "keep", "top")
        if keyword == "where":
            return Where(self.expression())
        if keyword == "set":
            name = self.name()
            self.expect("=")
            return Set(name, self.expression())
        if keyword == "join":
            table = self.name()
            self.expect("on")
            left = self.name()
            self.expect("=")
            return Join(table, left, self.name())
        if keyword == "group":
            keys = self.comma_list(self.name)
            self.expect(":")
            return Group(keys, self.comma_list(self.aggregate))
        if keyword == "sort":
            return Sort(self.comma_list(
                lambda: (self.name(), self.accept("desc") is not None)))
        if keyword == "keep":
            return Keep(self.comma_list(self.name))
        return Top(self.expect_kind("int"))

    def aggregate(self):
        function = self.expect("count", "sum", "max")
        source = None if function == "count" else self.name()
        self.expect("as")
        return Aggregate(function, source, self.name())

    # -- expressions, loosest first

    def binary_chain(self, operators, operand):
        node = operand()
        while True:
            op = self.accept(*operators)
            if op is None:
                return node
            node = Binary(op, node, operand())

    def expression(self):
        return self.binary_chain(("or",), self.conjunction)

    def conjunction(self):
        return self.binary_chain(("and",), self.negation)

    def negation(self):
        if self.accept("not"):
            return Unary("not", self.negation())
        return self.comparison()

    def comparison(self):
        node = self.sum()
        op = self.accept(*COMPARISONS)
        if op:
            return Binary(op, node, self.sum())
        if self.accept("is"):
            self.expect("null")
            return Unary("is null", node)
        return node

    def sum(self):
        return self.binary_chain(("+", "-"), self.product)

    def product(self):
        return self.binary_chain(("*", "/"), self.factor)

    def factor(self):
        if self.accept("-"):
            return Unary("-", self.factor())
        if self.accept("("):
            node = self.expression()
            self.expect(")")
            return node
        if self.current.kind in ("int", "text"):
            return Literal(self.advance().value)
        return ColumnRef(self.name())


def main():
    sys.setrecursionlimit(20000)
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    store = {}
    for number, line in enumerate(sys.stdin.read().split("\n"), start=1):
        stripped = line.lstrip(" ")
        if not stripped or stripped.startswith("#"):
            continue
        try:
            Parser(tokenize(line)).statement().execute(store)
        except SiphonError as error:
            print(f"line {number}: {error}")
        except RecursionError:
            print(f"line {number}: syntax")


if __name__ == "__main__":
    main()
