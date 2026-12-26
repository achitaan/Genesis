#!/usr/bin/env python3
"""A small in-memory table store with a line-oriented query language.

    CREATE table (col int, col text, ...)
    INSERT table value, value, ...
    SELECT cols|* FROM table [WHERE expr] [ORDER col [DESC]] [LIMIT n]
    UPDATE table SET col = value [WHERE expr]
    DELETE table [WHERE expr]
    COUNT table BY col
    BEGIN / COMMIT / ROLLBACK
"""

import copy
import operator
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

Row = dict[str, int | str]
Predicate = Callable[[Row], bool]

TYPES: dict[str, type] = {"int": int, "text": str}
COMPARISONS = {
    "=": operator.eq, "!=": operator.ne,
    "<": operator.lt, "<=": operator.le,
    ">": operator.gt, ">=": operator.ge,
}
TOKEN = re.compile(r"""
    \s*(?:
        (?P<string>'(?:[^']|'')*')
      | (?P<number>-?\d+)
      | (?P<symbol>!=|<=|>=|[=<>(),*])
      | (?P<word>[A-Za-z_]\w*)
    )""", re.VERBOSE)


class QueryError(Exception):
    pass


@dataclass
class Token:
    kind: str
    text: str


def tokenize(line: str) -> Iterator[Token]:
    pos, end = 0, len(line.rstrip())
    while pos < end:
        match = TOKEN.match(line, pos)
        if match is None:
            raise QueryError(f"cannot read input at {line[pos:].strip()!r}")
        kind = match.lastgroup
        yield Token(kind, match[kind])
        pos = match.end()


class Stream:
    """A cursor over the tokens of one statement."""

    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.index = 0

    def peek(self) -> str | None:
        if self.index < len(self.tokens):
            return self.tokens[self.index].text
        return None

    def next(self, expected: str = "more input") -> Token:
        if self.index >= len(self.tokens):
            raise QueryError(f"expected {expected} at end of line")
        self.index += 1
        return self.tokens[self.index - 1]

    def accept(self, keyword: str) -> bool:
        current = self.peek()
        if current is not None and current.upper() == keyword:
            self.index += 1
            return True
        return False

    def expect(self, keyword: str) -> None:
        if not self.accept(keyword):
            raise QueryError(f"expected {keyword}, found {self.peek() or 'end of line'}")

    def word(self, what: str) -> str:
        token = self.next(what)
        if token.kind != "word":
            raise QueryError(f"expected {what}, found {token.text!r}")
        return token.text

    def value(self) -> int | str:
        token = self.next("a value")
        match token.kind:
            case "number":
                return int(token.text)
            case "string":
                return token.text[1:-1].replace("''", "'")
            case _:
                raise QueryError(f"expected a value, found {token.text!r}")

    def finish(self) -> None:
        if self.peek() is not None:
            raise QueryError(f"unexpected {self.peek()!r}")


@dataclass
class Table:
    name: str
    columns: dict[str, type]
    rows: list[Row] = field(default_factory=list)

    def column(self, name: str) -> str:
        if name not in self.columns:
            raise QueryError(f"table {self.name} has no column {name}")
        return name

    def check(self, column: str, value: int | str) -> int | str:
        wanted = self.columns[self.column(column)]
        if not isinstance(value, wanted):
            kind = "int" if wanted is int else "text"
            raise QueryError(f"column {column} is {kind}, got {value!r}")
        return value


def parse_or(stream: Stream, table: Table) -> Predicate:
    terms = [parse_and(stream, table)]
    while stream.accept("OR"):
        terms.append(parse_and(stream, table))
    return lambda row: any(term(row) for term in terms)


def parse_and(stream: Stream, table: Table) -> Predicate:
    factors = [parse_factor(stream, table)]
    while stream.accept("AND"):
        factors.append(parse_factor(stream, table))
    return lambda row: all(factor(row) for factor in factors)


def parse_factor(stream: Stream, table: Table) -> Predicate:
    if stream.accept("NOT"):
        inner = parse_factor(stream, table)
        return lambda row: not inner(row)
    if stream.accept("("):
        inner = parse_or(stream, table)
        stream.expect(")")
        return inner
    column = table.column(stream.word("a column name"))
    symbol = stream.next("a comparison").text
    if symbol not in COMPARISONS:
        raise QueryError(f"unknown comparison {symbol!r}")
    wanted = table.check(column, stream.value())
    compare = COMPARISONS[symbol]
    return lambda row: compare(row[column], wanted)


def where_clause(stream: Stream, table: Table) -> Predicate:
    return parse_or(stream, table) if stream.accept("WHERE") else lambda row: True


def print_grid(columns: list[str], rows: list[list]) -> None:
    cells = [columns] + [[str(v) for v in row] for row in rows]
    widths = [max(len(line[i]) for line in cells) for i in range(len(columns))]
    for number, line in enumerate(cells):
        print(" | ".join(c.ljust(w) for c, w in zip(line, widths)).rstrip())
        if number == 0:
            print("-+-".join("-" * w for w in widths))


class Database:
    def __init__(self):
        self.tables: dict[str, Table] = {}
        self.snapshots: list[dict[str, Table]] = []

    def table(self, stream: Stream) -> Table:
        name = stream.word("a table name")
        if name not in self.tables:
            raise QueryError(f"no such table: {name}")
        return self.tables[name]

    def create(self, stream: Stream) -> None:
        name = stream.word("a table name")
        if name in self.tables:
            raise QueryError(f"table {name} already exists")
        stream.expect("(")
        columns: dict[str, type] = {}
        while True:
            column = stream.word("a column name")
            kind = stream.word("a type").lower()
            if kind not in TYPES:
                raise QueryError(f"unknown type {kind}")
            if column in columns:
                raise QueryError(f"duplicate column {column}")
            columns[column] = TYPES[kind]
            if not stream.accept(","):
                break
        stream.expect(")")
        stream.finish()
        self.tables[name] = Table(name, columns)
        print(f"created table {name}")

    def insert(self, stream: Stream) -> None:
        table = self.table(stream)
        values = [stream.value()]
        while stream.accept(","):
            values.append(stream.value())
        stream.finish()
        if len(values) != len(table.columns):
            raise QueryError(f"{table.name} needs {len(table.columns)} values, got {len(values)}")
        table.rows.append({c: table.check(c, v) for c, v in zip(table.columns, values)})
        print(f"inserted row {len(table.rows)} into {table.name}")

    def select(self, stream: Stream) -> None:
        wanted: list[str] = []
        if not stream.accept("*"):
            wanted.append(stream.word("a column name"))
            while stream.accept(","):
                wanted.append(stream.word("a column name"))
        stream.expect("FROM")
        table = self.table(stream)
        wanted = [table.column(c) for c in wanted] or list(table.columns)
        predicate = where_clause(stream, table)
        order, descending, limit = None, False, None
        if stream.accept("ORDER"):
            order = table.column(stream.word("a column name"))
            descending = stream.accept("DESC")
        if stream.accept("LIMIT"):
            limit = stream.value()
            if not isinstance(limit, int) or limit < 0:
                raise QueryError("LIMIT must be a non-negative number")
        stream.finish()
        rows = [row for row in table.rows if predicate(row)]
        if order:
            rows.sort(key=operator.itemgetter(order), reverse=descending)
        rows = rows[:limit]
        print_grid(wanted, [[row[c] for c in wanted] for row in rows])
        print(f"({len(rows)} row{'' if len(rows) == 1 else 's'})")

    def update(self, stream: Stream) -> None:
        table = self.table(stream)
        stream.expect("SET")
        column = table.column(stream.word("a column name"))
        stream.expect("=")
        value = table.check(column, stream.value())
        predicate = where_clause(stream, table)
        stream.finish()
        matched = [row for row in table.rows if predicate(row)]
        for row in matched:
            row[column] = value
        print(f"updated {len(matched)} in {table.name}")

    def delete(self, stream: Stream) -> None:
        table = self.table(stream)
        predicate = where_clause(stream, table)
        stream.finish()
        before = len(table.rows)
        table.rows = [row for row in table.rows if not predicate(row)]
        print(f"deleted {before - len(table.rows)} from {table.name}")

    def count(self, stream: Stream) -> None:
        table = self.table(stream)
        stream.expect("BY")
        column = table.column(stream.word("a column name"))
        stream.finish()
        tally = Counter(row[column] for row in table.rows)
        ranked = sorted(tally.items(), key=lambda item: (-item[1], item[0]))
        print_grid([column, "count"], [list(item) for item in ranked])

    def begin(self, stream: Stream) -> None:
        stream.finish()
        self.snapshots.append(copy.deepcopy(self.tables))
        print(f"begin (depth {len(self.snapshots)})")

    def commit(self, stream: Stream) -> None:
        stream.finish()
        if not self.snapshots:
            raise QueryError("COMMIT without BEGIN")
        self.snapshots.pop()
        print("committed")

    def rollback(self, stream: Stream) -> None:
        stream.finish()
        if not self.snapshots:
            raise QueryError("ROLLBACK without BEGIN")
        self.tables = self.snapshots.pop()
        print("rolled back")

    def execute(self, line: str) -> None:
        stream = Stream(list(tokenize(line)))
        verb = stream.word("a command").upper()
        handlers = {
            "CREATE": self.create, "INSERT": self.insert, "SELECT": self.select,
            "UPDATE": self.update, "DELETE": self.delete, "COUNT": self.count,
            "BEGIN": self.begin, "COMMIT": self.commit, "ROLLBACK": self.rollback,
        }
        if verb not in handlers:
            raise QueryError(f"unknown command {verb}")
        handlers[verb](stream)


if __name__ == "__main__":
    database = Database()
    for line_number, text in enumerate(sys.stdin, start=1):
        if not text.strip() or text.lstrip().startswith("--"):
            continue
        try:
            database.execute(text)
        except QueryError as problem:
            print(f"error on line {line_number}: {problem}")
    if database.snapshots:
        print(f"warning: {len(database.snapshots)} transaction(s) left open")
