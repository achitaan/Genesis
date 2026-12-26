"""Siphon: an in-memory table store with a pipeline query language.

Each input line goes through three phases:
  1. parsing   text -> tokens -> statement (syntax errors only)
  2. binding   names and types are resolved against the store; each query stage
               becomes a function from rows to rows (all other errors)
  3. execution which cannot fail
"""

import re
import sys
from dataclasses import dataclass, field
from operator import add, eq, ge, gt, le, lt, mul, ne, sub

INT, TEXT, BOOL = "int", "text", "boolean"

RESERVED = frozenset(
    "table int text row null from where set join on group count as sum max "
    "sort desc keep top or and not is".split()
)


class StatementError(Exception):
    """A problem that rejects the whole statement."""


def unknown(name):
    return StatementError(f"unknown {name}")


def duplicate(name):
    return StatementError(f"duplicate {name}")


def syntax_error():
    return StatementError("syntax")


def type_error():
    return StatementError("type")


# --------------------------------------------------------------- data model


@dataclass(frozen=True)
class Column:
    name: str
    type: str


class Schema:
    """An ordered list of uniquely named columns."""

    def __init__(self, columns):
        self.columns = list(columns)
        self._positions = {c.name: i for i, c in enumerate(self.columns)}

    def __contains__(self, name):
        return name in self._positions

    def position(self, name):
        if name not in self._positions:
            raise unknown(name)
        return self._positions[name]

    def type_of(self, name):
        return self.columns[self.position(name)].type


@dataclass
class Table:
    schema: Schema
    rows: list = field(default_factory=list)


# -------------------------------------------------------------- expressions


@dataclass
class Literal:
    type: str
    value: object

    def bind(self, schema):
        value = self.value
        return self.type, lambda row: value


@dataclass
class ColumnRef:
    name: str

    def bind(self, schema):
        position = schema.position(self.name)
        return schema.type_of(self.name), lambda row: row[position]


@dataclass
class Unary:
    op: str  # "-", "not" or "is null"
    operand: object

    def bind(self, schema):
        kind, value = self.operand.bind(schema)
        if self.op == "is null":
            if kind == BOOL:
                raise type_error()
            return BOOL, lambda row: value(row) is None
        if self.op == "not":
            if kind != BOOL:
                raise type_error()
            return BOOL, lambda row: not value(row)
        if kind != INT:
            raise type_error()
        return INT, lambda row: None if (v := value(row)) is None else -v


def divide(left, right):
    return None if right == 0 else left // right


ARITHMETIC = {"+": add, "-": sub, "*": mul, "/": divide}
COMPARISONS = {"=": eq, "!=": ne, "<": lt, "<=": le, ">": gt, ">=": ge}


@dataclass
class Binary:
    op: str
    left: object
    right: object

    def bind(self, schema):
        left_type, left = self.left.bind(schema)
        right_type, right = self.right.bind(schema)
        if left_type != right_type:
            raise type_error()
        if self.op in ("and", "or"):
            if left_type != BOOL:
                raise type_error()
            if self.op == "and":
                return BOOL, lambda row: left(row) and right(row)
            return BOOL, lambda row: left(row) or right(row)
        if left_type == BOOL:
            raise type_error()
        if self.op in COMPARISONS:
            return BOOL, null_guard(COMPARISONS[self.op], left, right, False)
        if left_type == TEXT and self.op != "+":
            raise type_error()
        return left_type, null_guard(ARITHMETIC[self.op], left, right, None)


def null_guard(function, left, right, when_null):
    """Apply function to both operands, or give when_null if either is null."""

    def evaluate(row):
        a, b = left(row), right(row)
        if a is None or b is None:
            return when_null
        return function(a, b)

    return evaluate


# ------------------------------------------------------------- query stages
#
# stage.bind(store, schema) checks the stage and returns the schema it produces
# with a function that maps the input rows to the output rows.


@dataclass
class Where:
    condition: object

    def bind(self, store, schema):
        kind, condition = self.condition.bind(schema)
        if kind != BOOL:
            raise type_error()
        return schema, lambda rows: [row for row in rows if condition(row)]


@dataclass
class SetColumn:
    name: str
    expression: object

    def bind(self, store, schema):
        kind, value = self.expression.bind(schema)
        if kind == BOOL:
            raise type_error()
        columns = list(schema.columns)
        at = schema.position(self.name) if self.name in schema else len(columns)
        columns[at : at + 1] = [Column(self.name, kind)]
        return Schema(columns), lambda rows: [
            row[:at] + (value(row),) + row[at + 1 :] for row in rows
        ]


@dataclass
class Join:
    table: str
    left_column: str
    right_column: str

    def bind(self, store, schema):
        right = store.table(self.table)
        left_key = schema.position(self.left_column)
        right_key = right.schema.position(self.right_column)
        if schema.columns[left_key].type != right.schema.columns[right_key].type:
            raise type_error()
        appended = [c for i, c in enumerate(right.schema.columns) if i != right_key]
        for column in appended:
            if column.name in schema:
                raise duplicate(column.name)

        def run(rows):
            matches = {}
            for row in right.rows:
                if row[right_key] is not None:
                    rest = row[:right_key] + row[right_key + 1 :]
                    matches.setdefault(row[right_key], []).append(rest)
            return [
                row + rest for row in rows for rest in matches.get(row[left_key], ())
            ]

        return Schema(schema.columns + appended), run


@dataclass
class Aggregate:
    function: str  # "count", "sum" or "max"
    source: str | None  # None for count
    name: str

    def bind(self, schema):
        """Return the result type and a function from a group's rows to a value."""
        if self.function == "count":
            return INT, len
        position = schema.position(self.source)
        kind = schema.type_of(self.source)
        if self.function == "sum" and kind != INT:
            raise type_error()
        combine = sum if self.function == "sum" else max

        def evaluate(rows):
            values = [row[position] for row in rows if row[position] is not None]
            return combine(values) if values else None

        return kind, evaluate


@dataclass
class Group:
    keys: list
    aggregates: list

    def bind(self, store, schema):
        positions = resolve_distinct(schema, self.keys)
        columns = [schema.columns[p] for p in positions]
        taken = set(self.keys)
        evaluators = []
        for aggregate in self.aggregates:
            kind, evaluate = aggregate.bind(schema)
            if aggregate.name in taken:
                raise duplicate(aggregate.name)
            taken.add(aggregate.name)
            columns.append(Column(aggregate.name, kind))
            evaluators.append(evaluate)

        def run(rows):
            groups = {}
            for row in rows:
                groups.setdefault(tuple(row[p] for p in positions), []).append(row)
            return [
                key + tuple(evaluate(members) for evaluate in evaluators)
                for key, members in groups.items()
            ]

        return Schema(columns), run


@dataclass
class Sort:
    keys: list  # (column name, descending) pairs

    def bind(self, store, schema):
        keys = [(schema.position(name), descending) for name, descending in self.keys]

        def run(rows):
            rows = list(rows)
            # Stable sorts, least significant key first.
            for position, descending in reversed(keys):
                rows.sort(key=lambda row: null_first(row[position]), reverse=descending)
            return rows

        return schema, run


def null_first(value):
    return (0,) if value is None else (1, value)


@dataclass
class Keep:
    names: list

    def bind(self, store, schema):
        positions = resolve_distinct(schema, self.names)
        columns = [schema.columns[p] for p in positions]
        return Schema(columns), lambda rows: [
            tuple(row[p] for p in positions) for row in rows
        ]


@dataclass
class Top:
    limit: int

    def bind(self, store, schema):
        return schema, lambda rows: rows[: self.limit]


def resolve_distinct(schema, names):
    """Positions of the named columns, each of which must be known and new."""
    positions = []
    for name in names:
        position = schema.position(name)
        if position in positions:
            raise duplicate(name)
        positions.append(position)
    return positions


# --------------------------------------------------------------- statements
#
# statement.execute(store) checks and runs, and returns the lines to print.


@dataclass
class CreateTable:
    name: str
    columns: list

    def execute(self, store):
        if self.name in store.tables:
            raise duplicate(self.name)
        seen = set()
        for column in self.columns:
            if column.name in seen:
                raise duplicate(column.name)
            seen.add(column.name)
        store.tables[self.name] = Table(Schema(self.columns))
        return []


@dataclass
class InsertRow:
    table: str
    values: list  # Literals; the type of null is None

    def execute(self, store):
        table = store.table(self.table)
        columns = table.schema.columns
        if len(self.values) != len(columns):
            raise StatementError("count")
        for literal, column in zip(self.values, columns):
            if literal.type not in (None, column.type):
                raise type_error()
        table.rows.append(tuple(literal.value for literal in self.values))
        return []


@dataclass
class Query:
    table: str
    stages: list

    def execute(self, store):
        source = store.table(self.table)
        schema = source.schema
        steps = []
        for stage in self.stages:
            schema, step = stage.bind(store, schema)
            steps.append(step)
        rows = source.rows
        for step in steps:
            rows = step(rows)
        return format_result(schema, rows)


class Store:
    def __init__(self):
        self.tables = {}

    def table(self, name):
        if name not in self.tables:
            raise unknown(name)
        return self.tables[name]


def format_result(schema, rows):
    cells = [[c.name for c in schema.columns]]
    cells += [["-" if v is None else str(v) for v in row] for row in rows]
    widths = [max(map(len, column)) for column in zip(*cells)]
    aligners = [str.rjust if c.type == INT else str.ljust for c in schema.columns]
    lines = [
        "  ".join(
            align(cell, width) for align, cell, width in zip(aligners, line, widths)
        ).rstrip(" ")
        for line in cells
    ]
    return lines + [f"({len(rows)} rows)"]


# ------------------------------------------------------------------ parsing

TOKEN = re.compile(
    r"(?P<word>[A-Za-z_][A-Za-z0-9_]*)"
    r"|(?P<integer>[0-9]+)"
    r"|'(?P<text>[^']*)'"
    r"|(?P<symbol>!=|<=|>=|[(),|:=<>+\-*/])"
    r"|(?P<space> +)"
)


@dataclass(frozen=True)
class Token:
    kind: str  # name, integer, text, end, or literal for reserved words and symbols
    value: str


def tokenize(line):
    tokens = []
    at = 0
    while at < len(line):
        match = TOKEN.match(line, at)
        if match is None:
            raise syntax_error()
        at = match.end()
        kind, value = match.lastgroup, match[match.lastgroup]
        if kind == "space":
            continue
        if kind == "word":
            kind = "literal" if value in RESERVED else "name"
        elif kind == "symbol":
            kind = "literal"
        tokens.append(Token(kind, value))
    tokens.append(Token("end", ""))
    return tokens


class Parser:
    """Recursive descent parser for one statement."""

    def __init__(self, line):
        self.tokens = tokenize(line)
        self.at = 0

    # Token helpers

    def accept(self, *literals):
        """Consume and return the next token's text if it is one of literals."""
        token = self.tokens[self.at]
        if token.kind == "literal" and token.value in literals:
            self.at += 1
            return token.value
        return None

    def expect(self, *literals):
        value = self.accept(*literals)
        if value is None:
            raise syntax_error()
        return value

    def accept_kind(self, kind):
        token = self.tokens[self.at]
        if token.kind == kind:
            self.at += 1
            return token.value
        return None

    def expect_kind(self, kind):
        value = self.accept_kind(kind)
        if value is None:
            raise syntax_error()
        return value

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

    # Statements

    def statement(self):
        forms = {"table": self.create_table, "row": self.insert_row, "from": self.query}
        result = forms[self.expect(*forms)]()
        self.expect_kind("end")
        return result

    def create_table(self):
        return CreateTable(self.name(), self.parenthesised_list(self.column))

    def column(self):
        return Column(self.name(), self.expect(INT, TEXT))

    def insert_row(self):
        return InsertRow(self.name(), self.parenthesised_list(self.row_value))

    def row_value(self):
        if self.accept("null"):
            return Literal(None, None)
        if self.accept("-"):
            return Literal(INT, -int(self.expect_kind("integer")))
        return self.constant()

    def constant(self):
        integer = self.accept_kind("integer")
        if integer is not None:
            return Literal(INT, int(integer))
        return Literal(TEXT, self.expect_kind("text"))

    # Query stages

    def query(self):
        table = self.name()
        stages = []
        while self.accept("|"):
            stages.append(self.stage())
        return Query(table, stages)

    def stage(self):
        forms = {
            "where": lambda: Where(self.expression()),
            "set": self.set_stage,
            "join": self.join_stage,
            "group": self.group_stage,
            "sort": lambda: Sort(self.comma_list(self.sort_key)),
            "keep": lambda: Keep(self.comma_list(self.name)),
            "top": lambda: Top(int(self.expect_kind("integer"))),
        }
        return forms[self.expect(*forms)]()

    def set_stage(self):
        name = self.name()
        self.expect("=")
        return SetColumn(name, self.expression())

    def join_stage(self):
        table = self.name()
        self.expect("on")
        left = self.name()
        self.expect("=")
        return Join(table, left, self.name())

    def group_stage(self):
        keys = self.comma_list(self.name)
        self.expect(":")
        return Group(keys, self.comma_list(self.aggregate))

    def aggregate(self):
        function = self.expect("count", "sum", "max")
        source = None if function == "count" else self.name()
        self.expect("as")
        return Aggregate(function, source, self.name())

    def sort_key(self):
        return self.name(), self.accept("desc") is not None

    # Expressions, loosest binding first

    def left_associative(self, operand, *operators):
        left = operand()
        while op := self.accept(*operators):
            left = Binary(op, left, operand())
        return left

    def expression(self):
        return self.left_associative(self.conjunction, "or")

    def conjunction(self):
        return self.left_associative(self.negation, "and")

    def negation(self):
        if self.accept("not"):
            return Unary("not", self.negation())
        return self.comparison()

    def comparison(self):
        left = self.sum()
        if op := self.accept(*COMPARISONS):
            return Binary(op, left, self.sum())
        if self.accept("is"):
            self.expect("null")
            return Unary("is null", left)
        return left

    def sum(self):
        return self.left_associative(self.product, "+", "-")

    def product(self):
        return self.left_associative(self.signed, "*", "/")

    def signed(self):
        if self.accept("-"):
            return Unary("-", self.signed())
        return self.primary()

    def primary(self):
        if self.accept("("):
            inner = self.expression()
            self.expect(")")
            return inner
        name = self.accept_kind("name")
        return ColumnRef(name) if name is not None else self.constant()


# ------------------------------------------------------------- main program


def run(source):
    """Yield the output lines for a whole program."""
    store = Store()
    for number, line in enumerate(source.split("\n"), 1):
        content = line.strip(" ")
        if not content or content.startswith("#"):
            continue
        try:
            yield from Parser(line).statement().execute(store)
        except StatementError as error:
            yield f"line {number}: {error}"


def main():
    sys.set_int_max_str_digits(0)  # integers are unbounded
    sys.setrecursionlimit(1_000_000)  # expressions may nest deeply
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
