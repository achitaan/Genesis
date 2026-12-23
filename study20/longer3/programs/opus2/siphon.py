"""siphon: an in-memory table store with a pipeline query language.

Each statement passes through three phases:
  1. tokenize + Parser   text -> statement objects (every "syntax" error)
  2. bind                checks names and types against a schema and compiles
                         expressions and stages to Python functions
  3. run                 the bound functions transform the rows
Only phase 3 touches data, so a failing statement never has an effect.
"""

import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field

INT, TEXT, BOOL = "int", "text", "bool"

Row = tuple
RowFunction = Callable[[Row], object]
Transform = Callable[[list[Row]], list[Row]]


class StatementError(Exception):
    """A problem in a statement; its text is the E of "line N: E"."""


def unknown(name):
    return StatementError(f"unknown {name}")


def duplicate(name):
    return StatementError(f"duplicate {name}")


def syntax_error():
    return StatementError("syntax")


def type_error():
    return StatementError("type")


# --- Tables -----------------------------------------------------------------


@dataclass(frozen=True)
class Column:
    name: str
    type: str


class Schema:
    """An ordered list of uniquely named columns."""

    def __init__(self, columns):
        self.columns = tuple(columns)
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
    rows: list[Row] = field(default_factory=list)


# --- Expressions ------------------------------------------------------------


@dataclass(frozen=True)
class BoundExpr:
    """A type-checked expression, ready to be evaluated on a row."""

    type: str
    evaluate: RowFunction


@dataclass(frozen=True)
class Literal:
    value: object
    type: str

    def bind(self, schema):
        value = self.value
        return BoundExpr(self.type, lambda row: value)


@dataclass(frozen=True)
class ColumnRef:
    name: str

    def bind(self, schema):
        position = schema.position(self.name)
        return BoundExpr(schema.type_of(self.name), lambda row: row[position])


@dataclass(frozen=True)
class Negate:
    operand: object

    def bind(self, schema):
        operand = self.operand.bind(schema)
        if operand.type != INT:
            raise type_error()
        inner = operand.evaluate

        def evaluate(row):
            value = inner(row)
            return None if value is None else -value

        return BoundExpr(INT, evaluate)


@dataclass(frozen=True)
class Not:
    operand: object

    def bind(self, schema):
        operand = self.operand.bind(schema)
        if operand.type != BOOL:
            raise type_error()
        inner = operand.evaluate
        return BoundExpr(BOOL, lambda row: not inner(row))


@dataclass(frozen=True)
class IsNull:
    operand: object

    def bind(self, schema):
        operand = self.operand.bind(schema)
        if operand.type == BOOL:
            raise type_error()
        inner = operand.evaluate
        return BoundExpr(BOOL, lambda row: inner(row) is None)


ARITHMETIC = {
    "+": lambda a, b: a + b,
    "-": lambda a, b: a - b,
    "*": lambda a, b: a * b,
    "/": lambda a, b: a // b if b else None,
}
COMPARISONS = {
    "=": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
}


@dataclass(frozen=True)
class Binary:
    operator: str
    left: object
    right: object

    def bind(self, schema):
        left = self.left.bind(schema)
        right = self.right.bind(schema)
        if left.type != right.type:
            raise type_error()
        result_type = self._result_type(left.type)
        return BoundExpr(result_type, self._compile(left.evaluate, right.evaluate))

    def _result_type(self, operand_type):
        """The result type for two operands of one type, or a type error."""
        if self.operator in ("and", "or"):
            if operand_type == BOOL:
                return BOOL
        elif self.operator in COMPARISONS:
            if operand_type != BOOL:
                return BOOL
        elif operand_type == INT or (operand_type == TEXT and self.operator == "+"):
            return operand_type
        raise type_error()

    def _compile(self, left, right):
        if self.operator == "and":
            return lambda row: left(row) and right(row)
        if self.operator == "or":
            return lambda row: left(row) or right(row)
        if self.operator in COMPARISONS:
            return null_guarded(COMPARISONS[self.operator], left, right, False)
        return null_guarded(ARITHMETIC[self.operator], left, right, None)


def null_guarded(function, left, right, if_null):
    """Apply function to both operands, or give if_null when either is null."""

    def evaluate(row):
        a = left(row)
        b = right(row)
        return if_null if a is None or b is None else function(a, b)

    return evaluate


# --- Pipeline stages --------------------------------------------------------
# bind(schema, tables) checks a stage and returns (new schema, transform).


@dataclass(frozen=True)
class Where:
    condition: object

    def bind(self, schema, tables):
        condition = self.condition.bind(schema)
        if condition.type != BOOL:
            raise type_error()
        return schema, lambda rows: [r for r in rows if condition.evaluate(r)]


@dataclass(frozen=True)
class SetColumn:
    name: str
    value: object

    def bind(self, schema, tables):
        value = self.value.bind(schema)
        if value.type == BOOL:
            raise type_error()
        if self.name in schema:
            position = schema.position(self.name)
        else:
            position = len(schema.columns)

        def replaced(cells, cell):
            return (*cells[:position], cell, *cells[position + 1:])

        new_schema = Schema(replaced(schema.columns, Column(self.name, value.type)))
        return new_schema, lambda rows: [replaced(r, value.evaluate(r)) for r in rows]


@dataclass(frozen=True)
class Join:
    table: str
    left_name: str
    right_name: str

    def bind(self, schema, tables):
        other = find_table(tables, self.table)
        left_key = schema.position(self.left_name)
        right_key = other.schema.position(self.right_name)
        if schema.type_of(self.left_name) != other.schema.type_of(self.right_name):
            raise type_error()

        def without_key(cells):
            return cells[:right_key] + cells[right_key + 1:]

        appended = without_key(other.schema.columns)
        for column in appended:
            if column.name in schema:
                raise duplicate(column.name)

        def transform(rows):
            matches = {}
            for row in other.rows:
                if row[right_key] is not None:
                    matches.setdefault(row[right_key], []).append(without_key(row))
            return [row + tail for row in rows for tail in matches.get(row[left_key], ())]

        return Schema(schema.columns + appended), transform


@dataclass(frozen=True)
class Aggregate:
    function: str
    source: str | None  # None for count
    name: str

    def bind(self, schema):
        """Return the result type and a function from a group's rows to a cell."""
        if self.function == "count":
            return INT, len
        position = schema.position(self.source)
        source_type = schema.type_of(self.source)
        if self.function == "sum" and source_type != INT:
            raise type_error()
        combine = {"sum": sum, "max": max}[self.function]

        def aggregate(rows):
            values = [row[position] for row in rows if row[position] is not None]
            return combine(values) if values else None

        return source_type, aggregate


@dataclass(frozen=True)
class Group:
    keys: list[str]
    aggregates: list[Aggregate]

    def bind(self, schema, tables):
        positions, columns = select_columns(schema, self.keys)
        used = set(self.keys)
        functions = []
        for aggregate in self.aggregates:
            result_type, function = aggregate.bind(schema)
            if aggregate.name in used:
                raise duplicate(aggregate.name)
            used.add(aggregate.name)
            columns.append(Column(aggregate.name, result_type))
            functions.append(function)

        def transform(rows):
            groups = {}
            for row in rows:
                groups.setdefault(tuple(row[p] for p in positions), []).append(row)
            return [key + tuple(f(members) for f in functions)
                    for key, members in groups.items()]

        return Schema(columns), transform


@dataclass(frozen=True)
class Sort:
    keys: list[tuple[str, bool]]  # (column name, descending)

    def bind(self, schema, tables):
        keys = [(schema.position(name), descending) for name, descending in self.keys]

        def transform(rows):
            # Stable sorts from the least to the most significant key.
            result = list(rows)
            for position, descending in reversed(keys):
                result.sort(key=lambda row: (row[position] is not None, row[position]),
                            reverse=descending)
            return result

        return schema, transform


@dataclass(frozen=True)
class Keep:
    names: list[str]

    def bind(self, schema, tables):
        positions, columns = select_columns(schema, self.names)
        return Schema(columns), lambda rows: [tuple(r[p] for p in positions) for r in rows]


@dataclass(frozen=True)
class Top:
    limit: int

    def bind(self, schema, tables):
        return schema, lambda rows: rows[:self.limit]


def select_columns(schema, names):
    """Positions and columns for names that must be known and distinct."""
    positions = []
    for name in names:
        position = schema.position(name)
        if position in positions:
            raise duplicate(name)
        positions.append(position)
    return positions, [schema.columns[p] for p in positions]


# --- Statements -------------------------------------------------------------
# execute(tables) returns the lines to print.


def find_table(tables, name):
    if name not in tables:
        raise unknown(name)
    return tables[name]


@dataclass(frozen=True)
class CreateTable:
    name: str
    columns: list[Column]

    def execute(self, tables):
        if self.name in tables:
            raise duplicate(self.name)
        seen = set()
        for column in self.columns:
            if column.name in seen:
                raise duplicate(column.name)
            seen.add(column.name)
        tables[self.name] = Table(Schema(self.columns))
        return []


@dataclass(frozen=True)
class InsertRow:
    table: str
    values: list[object]

    def execute(self, tables):
        table = find_table(tables, self.table)
        columns = table.schema.columns
        if len(self.values) != len(columns):
            raise StatementError("count")
        python_types = {INT: int, TEXT: str}
        for value, column in zip(self.values, columns):
            if value is not None and not isinstance(value, python_types[column.type]):
                raise type_error()
        table.rows.append(tuple(self.values))
        return []


@dataclass(frozen=True)
class Query:
    table: str
    stages: list[object]

    def execute(self, tables):
        source = find_table(tables, self.table)
        schema = source.schema
        transforms = []
        for stage in self.stages:
            schema, transform = stage.bind(schema, tables)
            transforms.append(transform)
        rows = source.rows
        for transform in transforms:
            rows = transform(rows)
        return format_result(schema, rows)


def format_result(schema, rows):
    lines = [[column.name for column in schema.columns]]
    lines += [["-" if cell is None else str(cell) for cell in row] for row in rows]
    widths = [max(map(len, cells)) for cells in zip(*lines)]
    aligners = [str.rjust if c.type == INT else str.ljust for c in schema.columns]
    output = [
        "  ".join(align(cell, width)
                  for align, cell, width in zip(aligners, line, widths)).rstrip(" ")
        for line in lines
    ]
    output.append(f"({len(rows)} rows)")
    return output


# --- Parsing ----------------------------------------------------------------

RESERVED = frozenset(
    "table int text row null from where set join on group count as sum max "
    "sort desc keep top or and not is".split()
)
TOKEN = re.compile(
    r"(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
    r"|(?P<integer>[0-9]+)"
    r"|'(?P<text>[^']*)'"
    r"|(?P<symbol>!=|<=|>=|[(),|:=<>+\-*/])"
)


@dataclass(frozen=True)
class Token:
    kind: str  # name, integer, text, fixed (symbol or reserved word) or end
    value: str


def tokenize(line):
    tokens = []
    position = 0
    while position < len(line):
        if line[position] == " ":
            position += 1
            continue
        match = TOKEN.match(line, position)
        if match is None:
            raise syntax_error()
        kind, value = match.lastgroup, match[match.lastgroup]
        if kind == "symbol" or value in RESERVED and kind == "name":
            kind = "fixed"
        tokens.append(Token(kind, value))
        position = match.end()
    tokens.append(Token("end", ""))
    return tokens


class Parser:
    """Recursive descent parser for one statement."""

    def __init__(self, tokens):
        self._tokens = tokens
        self._position = 0

    # Token helpers

    def _advance(self):
        token = self._tokens[self._position]
        self._position += 1
        return token

    def _accept(self, *values):
        """Consume and return one of the given symbols or words, if next."""
        token = self._tokens[self._position]
        if token.kind == "fixed" and token.value in values:
            self._position += 1
            return token.value
        return None

    def _expect(self, *values):
        value = self._accept(*values)
        if value is None:
            raise syntax_error()
        return value

    def _take(self, kind):
        token = self._advance()
        if token.kind != kind:
            raise syntax_error()
        return token.value

    def _name(self):
        return self._take("name")

    def _list(self, parse_item):
        items = [parse_item()]
        while self._accept(","):
            items.append(parse_item())
        return items

    def _parenthesised_list(self, parse_item):
        self._expect("(")
        items = self._list(parse_item)
        self._expect(")")
        return items

    # Statements

    def statement(self):
        parsers = {"table": self._table, "row": self._row, "from": self._query}
        result = parsers[self._expect(*parsers)]()
        self._take("end")
        return result

    def _table(self):
        return CreateTable(self._name(), self._parenthesised_list(self._column))

    def _column(self):
        return Column(self._name(), self._expect(INT, TEXT))

    def _row(self):
        return InsertRow(self._name(), self._parenthesised_list(self._value))

    def _value(self):
        if self._accept("null"):
            return None
        if self._accept("-"):
            return -int(self._take("integer"))
        token = self._advance()
        if token.kind == "integer":
            return int(token.value)
        if token.kind == "text":
            return token.value
        raise syntax_error()

    def _query(self):
        table = self._name()
        stages = []
        while self._accept("|"):
            stages.append(self._stage())
        return Query(table, stages)

    # Stages

    def _stage(self):
        parsers = {
            "where": lambda: Where(self._expression()),
            "set": self._set,
            "join": self._join,
            "group": self._group,
            "sort": lambda: Sort(self._list(self._sort_key)),
            "keep": lambda: Keep(self._list(self._name)),
            "top": lambda: Top(int(self._take("integer"))),
        }
        return parsers[self._expect(*parsers)]()

    def _set(self):
        name = self._name()
        self._expect("=")
        return SetColumn(name, self._expression())

    def _join(self):
        table = self._name()
        self._expect("on")
        left = self._name()
        self._expect("=")
        return Join(table, left, self._name())

    def _group(self):
        keys = self._list(self._name)
        self._expect(":")
        return Group(keys, self._list(self._aggregate))

    def _aggregate(self):
        function = self._expect("count", "sum", "max")
        source = None if function == "count" else self._name()
        self._expect("as")
        return Aggregate(function, source, self._name())

    def _sort_key(self):
        return self._name(), self._accept("desc") is not None

    # Expressions, loosest binding first

    def _expression(self):
        return self._left_associative(self._conjunction, "or")

    def _conjunction(self):
        return self._left_associative(self._negation, "and")

    def _negation(self):
        return self._prefixed("not", Not, self._comparison)

    def _comparison(self):
        left = self._sum()
        if self._accept("is"):
            self._expect("null")
            return IsNull(left)
        operator = self._accept(*COMPARISONS)
        return Binary(operator, left, self._sum()) if operator else left

    def _sum(self):
        return self._left_associative(self._product, "+", "-")

    def _product(self):
        return self._left_associative(self._unary, "*", "/")

    def _unary(self):
        return self._prefixed("-", Negate, self._primary)

    def _primary(self):
        if self._accept("("):
            inner = self._expression()
            self._expect(")")
            return inner
        token = self._advance()
        if token.kind == "integer":
            return Literal(int(token.value), INT)
        if token.kind == "text":
            return Literal(token.value, TEXT)
        if token.kind == "name":
            return ColumnRef(token.value)
        raise syntax_error()

    def _left_associative(self, parse_operand, *operators):
        left = parse_operand()
        while operator := self._accept(*operators):
            left = Binary(operator, left, parse_operand())
        return left

    def _prefixed(self, operator, node, parse_operand):
        count = 0
        while self._accept(operator):
            count += 1
        result = parse_operand()
        for _ in range(count):
            result = node(result)
        return result


# --- Program ----------------------------------------------------------------


def run(text):
    """Execute every statement in text and yield the output lines."""
    tables = {}
    for number, line in enumerate(text.split("\n"), 1):
        content = line.lstrip(" ")
        if not content or content.startswith("#"):
            continue
        try:
            yield from Parser(tokenize(line)).statement().execute(tables)
        except StatementError as error:
            yield f"line {number}: {error}"


def main():
    sys.set_int_max_str_digits(0)  # integers are unbounded
    sys.setrecursionlimit(1_000_000)  # expressions may nest deeply
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
