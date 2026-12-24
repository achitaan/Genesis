"""Query small in-memory tables with a SQL-like language.

    table NAME COLUMN:TYPE ...      create a table (types: int, text)
    row NAME VALUE ...              add a row (quote text with spaces; - is null)
    select ITEM, ... from NAME [join NAME on COL = COL] [where COND]
        [group by COL, ...] [order by OUTPUT [desc], ...] [limit N]

An ITEM is a column or count(*), sum(c), min(c), max(c), avg(c), with an
optional "as NAME". Conditions use = != < <= > >= like, and, or, not and "is null".
"""

from __future__ import annotations

import re
import shlex
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from fnmatch import fnmatchcase

type Value = int | str | None
type Row = dict[str, Value]
type Predicate = Callable[[Row], bool]

AGGREGATES = ("count", "sum", "min", "max", "avg")
KEYWORDS = {
    "select", "from", "join", "on", "where", "group", "order", "by", "limit",
    "desc", "as", "and", "or", "not", "is", "null", "like",
}
LEXER = re.compile(
    r"\s*(?:(?P<number>-?\d+)|(?P<name>[A-Za-z_][\w.]*)|'(?P<string>[^']*)'"
    r"|(?P<symbol><=|>=|!=|[=<>(),*]))"
)
COMPARISONS: dict[str, Callable[[Value, Value], bool]] = {
    "=": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
}


class QueryError(Exception):
    pass


@dataclass
class Table:
    name: str
    columns: dict[str, str]
    rows: list[Row] = field(default_factory=list)


@dataclass(frozen=True)
class Item:
    """One output column: a plain column, or an aggregate over it."""

    column: str
    function: str | None
    name: str


@dataclass(frozen=True)
class Token:
    kind: str
    text: str


@dataclass
class Query:
    items: list[Item]
    columns: dict[str, str]
    rows: list[Row]
    where: Predicate | None = None
    group_by: list[str] = field(default_factory=list)
    order_by: list[tuple[str, bool]] = field(default_factory=list)
    limit: int | None = None


def tokenize(text: str) -> list[Token]:
    tokens = []
    position = 0
    text = text.rstrip()
    while position < len(text):
        match = LEXER.match(text, position)
        if match is None:
            raise QueryError(f"cannot read query at '{text[position:].strip()[:12]}'")
        position = match.end()
        kind, value = match.lastgroup, match[match.lastgroup]
        if kind == "name" and value.lower() in KEYWORDS:
            kind, value = "keyword", value.lower()
        tokens.append(Token(kind, value))
    return tokens


class QueryParser:
    def __init__(self, text: str, tables: dict[str, Table]):
        self.tokens = tokenize(text)
        self.position = 0
        self.tables = tables
        self.columns: dict[str, str] = {}

    # Token helpers

    def peek(self) -> Token:
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return Token("end", "end of query")

    def advance(self) -> Token:
        token = self.peek()
        self.position += 1
        return token

    def accept(self, *texts: str) -> str | None:
        token = self.peek()
        if token.kind in ("keyword", "symbol") and token.text in texts:
            self.position += 1
            return token.text
        return None

    def expect(self, text: str) -> None:
        if not self.accept(text):
            raise QueryError(f"expected '{text}' but found '{self.peek().text}'")

    def expect_kind(self, kind: str) -> str:
        token = self.advance()
        if token.kind != kind:
            raise QueryError(f"expected a {kind} but found '{token.text}'")
        return token.text

    def comma_list[T](self, parse_one: Callable[[], T]) -> list[T]:
        found = [parse_one()]
        while self.accept(","):
            found.append(parse_one())
        return found

    # Grammar

    def parse(self) -> Query:
        self.expect("select")
        items = self.comma_list(self.item)
        self.expect("from")
        rows = self.source()
        for item in items:
            self.check_item(item)
        query = Query(items, self.columns, rows)
        if self.accept("where"):
            query.where = self.disjunction()
        if self.accept("group"):
            self.expect("by")
            query.group_by = self.comma_list(self.column)
        if self.accept("order"):
            self.expect("by")
            query.order_by = self.comma_list(self.order_key)
        if self.accept("limit"):
            query.limit = int(self.expect_kind("number"))
            if query.limit < 0:
                raise QueryError("limit cannot be negative")
        if self.peek().kind != "end":
            raise QueryError(f"unexpected '{self.peek().text}'")
        return query

    def item(self) -> Item:
        if self.accept("*"):
            return Item("*", None, "*")
        name = self.expect_kind("name")
        function = None
        column = label = name
        if self.accept("("):
            function = name.lower()
            if function not in AGGREGATES:
                raise QueryError(f"unknown function '{name}'")
            column = self.accept("*") or self.expect_kind("name")
            self.expect(")")
            label = f"{function}({column})"
        if self.accept("as"):
            label = self.expect_kind("name")
        return Item(column, function, label)

    def check_item(self, item: Item) -> None:
        if item.column == "*":
            if item.function not in (None, "count"):
                raise QueryError(f"{item.function}(*) is not supported")
        elif self.type_of(item.column) != "int" and item.function in ("sum", "avg"):
            raise QueryError(f"{item.function} needs an int column, not '{item.column}'")

    def source(self) -> list[Row]:
        left = self.table()
        if not self.accept("join"):
            self.columns = dict(left.columns)
            return left.rows
        right = self.table()
        if right is left:
            raise QueryError("cannot join a table to itself")
        self.columns = {
            f"{table.name}.{column}": kind
            for table in (left, right)
            for column, kind in table.columns.items()
        }
        self.expect("on")
        first = self.column()
        self.expect("=")
        second = self.column()
        joined = (qualify(left, a) | qualify(right, b) for a in left.rows for b in right.rows)
        return [row for row in joined if row[first] is not None and row[first] == row[second]]

    def table(self) -> Table:
        name = self.expect_kind("name")
        if name not in self.tables:
            raise QueryError(f"no table named '{name}'")
        return self.tables[name]

    def type_of(self, column: str) -> str:
        if column not in self.columns:
            raise QueryError(f"no column named '{column}'")
        return self.columns[column]

    def column(self) -> str:
        name = self.expect_kind("name")
        self.type_of(name)
        return name

    def order_key(self) -> tuple[str, bool]:
        return self.expect_kind("name"), self.accept("desc") is not None

    def disjunction(self) -> Predicate:
        test = self.conjunction()
        while self.accept("or"):
            test = either(test, self.conjunction())
        return test

    def conjunction(self) -> Predicate:
        test = self.negation()
        while self.accept("and"):
            test = both(test, self.negation())
        return test

    def negation(self) -> Predicate:
        if self.accept("not"):
            inner = self.negation()
            return lambda row: not inner(row)
        if self.accept("("):
            inner = self.disjunction()
            self.expect(")")
            return inner
        return self.comparison()

    def comparison(self) -> Predicate:
        column = self.column()
        if self.accept("is"):
            wanted = self.accept("not") is None
            self.expect("null")
            return lambda row: (row[column] is None) == wanted
        kind = self.columns[column]
        if self.accept("like"):
            if kind != "text":
                raise QueryError(f"like needs a text column, not '{column}'")
            pattern = self.expect_kind("string").replace("%", "*")
            return lambda row: row[column] is not None and fnmatchcase(row[column], pattern)
        symbol = self.accept(*COMPARISONS)
        if symbol is None:
            raise QueryError(f"expected a comparison after '{column}'")
        literal = self.expect_kind("number" if kind == "int" else "string")
        wanted_value = int(literal) if kind == "int" else literal
        compare = COMPARISONS[symbol]
        return lambda row: row[column] is not None and compare(row[column], wanted_value)


def both(left: Predicate, right: Predicate) -> Predicate:
    return lambda row: left(row) and right(row)


def either(left: Predicate, right: Predicate) -> Predicate:
    return lambda row: left(row) or right(row)


def qualify(table: Table, row: Row) -> Row:
    return {f"{table.name}.{column}": value for column, value in row.items()}


# Execution

def aggregate(item: Item, rows: list[Row]) -> Value:
    if item.column == "*":
        return len(rows)
    values = [row[item.column] for row in rows if row[item.column] is not None]
    if item.function == "count":
        return len(values)
    if not values:
        return None
    if item.function == "avg":
        return f"{sum(values) / len(values):.2f}"
    return {"sum": sum, "min": min, "max": max}[item.function](values)


def execute(query: Query) -> tuple[list[str], list[Row]]:
    rows = [row for row in query.rows if query.where is None or query.where(row)]
    items: list[Item] = []
    for item in query.items:
        if item.name == "*":
            items += [Item(column, None, column) for column in query.columns]
        else:
            items.append(item)

    if query.group_by or any(item.function for item in items):
        for item in items:
            if item.function is None and item.column not in query.group_by:
                raise QueryError(f"'{item.column}' must be in 'group by' or an aggregate")
        groups: dict[tuple, list[Row]] = {} if query.group_by else {(): rows}
        for row in rows if query.group_by else ():
            groups.setdefault(tuple(row[c] for c in query.group_by), []).append(row)
        output = [
            {i.name: aggregate(i, group) if i.function else group[0][i.column] for i in items}
            for group in groups.values()
        ]
    else:
        output = [{item.name: row[item.column] for item in items} for row in rows]

    names = [item.name for item in items]
    if len(set(names)) != len(names):
        raise QueryError("two output columns have the same name")
    averages = {item.name for item in items if item.function == "avg"}
    for name, descending in reversed(query.order_by):
        if name not in names:
            raise QueryError(f"cannot order by '{name}': it is not selected")
        convert = float if name in averages else (lambda value: value)
        output.sort(
            key=lambda row: (False, 0) if row[name] is None else (True, convert(row[name])),
            reverse=descending,
        )
    return names, output[:query.limit]


def print_result(names: list[str], rows: Iterable[Row]) -> None:
    cells = [names] + [
        ["-" if row[name] is None else str(row[name]) for name in names] for row in rows
    ]
    widths = [max(map(len, column)) for column in zip(*cells)]
    for index, line in enumerate(cells):
        print("  " + " | ".join(c.ljust(w) for c, w in zip(line, widths)).rstrip())
        if index == 0:
            print("  " + "-+-".join("-" * width for width in widths))
    count = len(cells) - 1
    print(f"  ({count} row{'' if count == 1 else 's'})")


# Table definitions

def create_table(words: list[str], tables: dict[str, Table]) -> None:
    if len(words) < 2:
        raise QueryError("table needs a name and at least one column")
    name, *specs = words
    if name in tables:
        raise QueryError(f"table '{name}' already exists")
    columns: dict[str, str] = {}
    for spec in specs:
        column, _, kind = spec.partition(":")
        if not column.isidentifier() or column in columns or kind not in ("int", "text"):
            raise QueryError(f"bad column definition '{spec}'")
        columns[column] = kind
    tables[name] = Table(name, columns)


def add_row(words: list[str], tables: dict[str, Table]) -> None:
    if not words or words[0] not in tables:
        raise QueryError(f"no table named '{words[0] if words else ''}'")
    table, values = tables[words[0]], words[1:]
    if len(values) != len(table.columns):
        raise QueryError(f"'{table.name}' has {len(table.columns)} columns, got {len(values)}")
    row: Row = {}
    for (column, kind), text in zip(table.columns.items(), values):
        if text == "-":
            row[column] = None
        elif kind == "text":
            row[column] = text
        else:
            try:
                row[column] = int(text)
            except ValueError:
                raise QueryError(f"'{text}' is not an int for column '{column}'") from None
    table.rows.append(row)


def main() -> None:
    tables: dict[str, Table] = {}
    for number, line in enumerate(sys.stdin, start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            command = line.split()[0].lower()
            if command == "select":
                print(f"> {line}")
                print_result(*execute(QueryParser(line, tables).parse()))
            elif command == "table":
                create_table(line.split()[1:], tables)
            elif command == "row":
                add_row(shlex.split(line)[1:], tables)
            else:
                raise QueryError(f"unknown command '{command}'")
        except (QueryError, ValueError) as error:
            print(f"line {number}: error: {error}")


if __name__ == "__main__":
    main()
