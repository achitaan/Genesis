"""pipeq: a little pipeline query language over inline CSV tables.

Tables are written as "table NAME", a CSV header, rows, and "end". Every other
non-blank line is a query such as:

    from staff | where salary > 50 and team == "ops" | sort -salary | take 3
"""
from __future__ import annotations

import csv
import operator
import re
import sys
from dataclasses import dataclass
from enum import Enum, auto
from functools import cmp_to_key
from itertools import groupby
from statistics import mean, median
from typing import Callable, Iterable, NamedTuple, Sequence, TypeAlias

Value: TypeAlias = "int | float | str | None"
Row: TypeAlias = "dict[str, Value]"
Evaluator: TypeAlias = "Callable[[Row], Value]"


class QueryError(Exception):
    pass


class Kind(Enum):
    NUMBER = auto()
    STRING = auto()
    NAME = auto()
    SYMBOL = auto()
    END = auto()


class Lexeme(NamedTuple):
    kind: Kind
    text: str


@dataclass(frozen=True)
class Table:
    columns: tuple[str, ...]
    rows: list[Row]

    def require(self, name: str) -> None:
        if name not in self.columns:
            raise QueryError(f"no column {name!r} (have {', '.join(self.columns)})")


PATTERN = re.compile(
    r'\s*(?:(\d+(?:\.\d+)?)|"((?:[^"\\]|\\.)*)"|([A-Za-z_][\w.]*)|(==|!=|<=|>=|[-+*/%<>=(),|:~]))'
)


def lex(source: str) -> list[Lexeme]:
    result: list[Lexeme] = []
    position = 0
    source = source.rstrip()
    while position < len(source):
        found = PATTERN.match(source, position)
        if not found:
            raise QueryError(f"cannot read {source[position:].strip()[:10]!r}")
        number, string, name, symbol = found.groups()
        if number is not None:
            result.append(Lexeme(Kind.NUMBER, number))
        elif string is not None:
            result.append(Lexeme(Kind.STRING, re.sub(r"\\(.)", r"\1", string)))
        elif name is not None:
            result.append(Lexeme(Kind.NAME, name))
        else:
            result.append(Lexeme(Kind.SYMBOL, symbol))
        position = found.end()
    result.append(Lexeme(Kind.END, ""))
    return result


def arithmetic(op: Callable[[float, float], float]) -> Callable[[Value, Value], Value]:
    def apply(left: Value, right: Value) -> Value:
        if left is None or right is None:
            return None
        if isinstance(left, str) or isinstance(right, str):
            raise QueryError(f"arithmetic on text: {left!r}, {right!r}")
        try:
            return op(left, right)
        except ZeroDivisionError:
            return None

    return apply


def comparison(op: Callable[[object, object], bool]) -> Callable[[Value, Value], Value]:
    def apply(left: Value, right: Value) -> Value:
        if left is None or right is None:
            return 0
        if isinstance(left, str) != isinstance(right, str):
            raise QueryError(f"cannot compare {left!r} with {right!r}")
        return int(op(left, right))

    return apply


# Binding power and implementation of each infix operator.
INFIX: dict[str, tuple[int, Callable[[Value, Value], Value]]] = {
    "or": (1, lambda a, b: int(bool(a) or bool(b))),
    "and": (2, lambda a, b: int(bool(a) and bool(b))),
    "==": (3, comparison(operator.eq)),
    "!=": (3, comparison(operator.ne)),
    "<": (3, comparison(operator.lt)),
    "<=": (3, comparison(operator.le)),
    ">": (3, comparison(operator.gt)),
    ">=": (3, comparison(operator.ge)),
    "~": (3, lambda a, b: int(str(b).lower() in str(a).lower())),
    "+": (4, arithmetic(operator.add)),
    "-": (4, arithmetic(operator.sub)),
    "*": (5, arithmetic(operator.mul)),
    "/": (5, arithmetic(operator.truediv)),
    "%": (5, arithmetic(operator.mod)),
}

AGGREGATES: dict[str, Callable[[Sequence[float]], float]] = {
    "sum": sum,
    "avg": mean,
    "med": median,
    "min": min,
    "max": max,
}


class Cursor:
    def __init__(self, lexemes: list[Lexeme]) -> None:
        self.lexemes = lexemes
        self.position = 0

    @property
    def current(self) -> Lexeme:
        return self.lexemes[self.position]

    def advance(self) -> Lexeme:
        lexeme = self.current
        if lexeme.kind is not Kind.END:
            self.position += 1
        return lexeme

    def accept(self, text: str) -> bool:
        if self.current.kind is not Kind.STRING and self.current.text == text:
            self.advance()
            return True
        return False

    def expect(self, text: str) -> None:
        if not self.accept(text):
            raise QueryError(f"expected {text!r} before {self.current.text or 'end'!r}")

    def name(self) -> str:
        if self.current.kind is not Kind.NAME:
            raise QueryError(f"expected a name, got {self.current.text or 'end'!r}")
        return self.advance().text

    def expression(self, table: Table, minimum: int = 0) -> Evaluator:
        left = self.operand(table)
        while True:
            lexeme = self.current
            if lexeme.kind is Kind.STRING or lexeme.text not in INFIX:
                return left
            power, function = INFIX[lexeme.text]
            if power <= minimum:
                return left
            self.advance()
            right = self.expression(table, power)
            left = (lambda f, a, b: lambda row: f(a(row), b(row)))(function, left, right)

    def operand(self, table: Table) -> Evaluator:
        lexeme = self.advance()
        match lexeme:
            case Lexeme(Kind.NUMBER, text):
                number = float(text) if "." in text else int(text)
                return lambda row: number
            case Lexeme(Kind.STRING, text):
                return lambda row: text
            case Lexeme(Kind.SYMBOL, "("):
                inner = self.expression(table)
                self.expect(")")
                return inner
            case Lexeme(Kind.SYMBOL, "-"):
                negated = self.operand(table)
                return lambda row: arithmetic(operator.sub)(0, negated(row))
            case Lexeme(Kind.NAME, "not"):
                flipped = self.expression(table, 2)
                return lambda row: int(not flipped(row))
            case Lexeme(Kind.NAME, name):
                table.require(name)
                return lambda row: row[name]
        raise QueryError(f"unexpected {lexeme.text or 'end of stage'!r}")


Tables = dict[str, Table]


def stage_where(table: Table, cursor: Cursor, tables: Tables) -> Table:
    predicate = cursor.expression(table)
    return Table(table.columns, [row for row in table.rows if predicate(row)])


def stage_select(table: Table, cursor: Cursor, tables: Tables) -> Table:
    outputs: list[tuple[str, Evaluator]] = []
    while True:
        start = cursor.position
        evaluate = cursor.expression(table)
        label = "".join(x.text for x in cursor.lexemes[start:cursor.position])
        if cursor.accept("as"):
            label = cursor.name()
        if label in (name for name, _ in outputs):
            raise QueryError(f"duplicate column {label!r}")
        outputs.append((label, evaluate))
        if not cursor.accept(","):
            break
    rows = [{name: f(row) for name, f in outputs} for row in table.rows]
    return Table(tuple(name for name, _ in outputs), rows)


def order(left: Value, right: Value) -> int:
    """Total order: empty cells, then numbers, then text."""
    def rank(v: Value) -> tuple[int, float, str]:
        if v is None:
            return (0, 0, "")
        return (2, 0, v) if isinstance(v, str) else (1, v, "")

    return (rank(left) > rank(right)) - (rank(left) < rank(right))


def stage_sort(table: Table, cursor: Cursor, tables: Tables) -> Table:
    keys: list[tuple[str, int]] = []
    while True:
        direction = -1 if cursor.accept("-") else 1
        column = cursor.name()
        table.require(column)
        keys.append((column, direction))
        if not cursor.accept(","):
            break
    rows = list(table.rows)
    for column, direction in reversed(keys):
        rows.sort(key=cmp_to_key(lambda a, b: order(a[column], b[column])), reverse=direction < 0)
    return Table(table.columns, rows)


def stage_take(table: Table, cursor: Cursor, tables: Tables) -> Table:
    lexeme = cursor.advance()
    if lexeme.kind is not Kind.NUMBER or "." in lexeme.text:
        raise QueryError("take needs a whole number")
    return Table(table.columns, table.rows[: int(lexeme.text)])


def stage_group(table: Table, cursor: Cursor, tables: Tables) -> Table:
    keys: list[str] = []
    while cursor.current.kind is Kind.NAME:
        keys.append(cursor.name())
        table.require(keys[-1])
        cursor.accept(",")
    cursor.expect(":")
    measures: list[tuple[str, str, str | None]] = []
    while True:
        function = cursor.name()
        cursor.expect("(")
        if function == "count":
            column = None
        elif function in AGGREGATES:
            column = cursor.name()
            table.require(column)
        else:
            raise QueryError(f"unknown aggregate {function!r}")
        cursor.expect(")")
        label = cursor.name() if cursor.accept("as") else f"{function}_{column or 'rows'}"
        measures.append((label, function, column))
        if not cursor.accept(","):
            break

    def key_of(row: Row) -> tuple[str, ...]:
        return tuple(show(row[k]) for k in keys)

    rows: list[Row] = []
    for _, members in groupby(sorted(table.rows, key=key_of), key_of):
        group = list(members)
        out: Row = {k: group[0][k] for k in keys}
        for label, function, column in measures:
            if column is None:
                out[label] = len(group)
                continue
            values = [r[column] for r in group if r[column] is not None]
            if any(isinstance(v, str) for v in values):
                raise QueryError(f"{function}() needs numbers in {column!r}")
            out[label] = AGGREGATES[function](values) if values else None
        rows.append(out)
    return Table(tuple(keys) + tuple(m[0] for m in measures), rows)


def stage_join(table: Table, cursor: Cursor, tables: Tables) -> Table:
    other_name = cursor.name()
    if other_name not in tables:
        raise QueryError(f"no table {other_name!r}")
    other = tables[other_name]
    cursor.expect("on")
    mine = cursor.name()
    cursor.expect("=")
    theirs = cursor.name()
    table.require(mine)
    other.require(theirs)
    renamed = {
        c: f"{other_name}.{c}" if c in table.columns else c
        for c in other.columns
        if c != theirs
    }
    index: dict[Value, list[Row]] = {}
    for row in other.rows:
        index.setdefault(row[theirs], []).append(row)
    rows = [
        left | {new: right[old] for old, new in renamed.items()}
        for left in table.rows
        for right in index.get(left[mine], [])
    ]
    return Table(table.columns + tuple(renamed.values()), rows)


STAGES = {
    "where": stage_where,
    "select": stage_select,
    "sort": stage_sort,
    "take": stage_take,
    "group": stage_group,
    "join": stage_join,
}


def run_query(source: str, tables: Tables) -> Table:
    cursor = Cursor(lex(source))
    cursor.expect("from")
    name = cursor.name()
    if name not in tables:
        raise QueryError(f"no table {name!r}")
    table = tables[name]
    while cursor.accept("|"):
        verb = cursor.name()
        if verb not in STAGES:
            raise QueryError(f"unknown stage {verb!r}")
        table = STAGES[verb](table, cursor, tables)
    if cursor.current.kind is not Kind.END:
        raise QueryError(f"trailing input at {cursor.current.text!r}")
    return table


def show(value: Value) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.2f}".rstrip("0").rstrip(".")
    return str(value)


def render(table: Table) -> Iterable[str]:
    cells = [[show(row[c]) for c in table.columns] for row in table.rows]
    widths = [max(map(len, column)) for column in zip(table.columns, *cells)]
    numeric = [
        all(not isinstance(row[c], str) for row in table.rows) for c in table.columns
    ]

    def line(values: Sequence[str]) -> str:
        parts = (
            v.rjust(w) if right else v.ljust(w)
            for v, w, right in zip(values, widths, numeric)
        )
        return "  ".join(parts).rstrip()

    yield line(table.columns)
    yield line(["-" * w for w in widths])
    yield from map(line, cells)
    yield f"({len(cells)} row{'' if len(cells) == 1 else 's'})"


def convert(cell: str) -> Value:
    cell = cell.strip()
    if not cell:
        return None
    if re.fullmatch(r"-?\d+", cell):
        return int(cell)
    if re.fullmatch(r"-?\d+\.\d+", cell):
        return float(cell)
    return cell


def load_table(name: str, lines: list[str]) -> Table:
    records = list(csv.reader(lines, skipinitialspace=True))
    if not records:
        raise QueryError(f"table {name!r} has no header")
    header, *body = records
    if len(set(header)) != len(header):
        raise QueryError(f"table {name!r} repeats a column")
    rows: list[Row] = []
    for number, record in enumerate(body, 1):
        if len(record) != len(header):
            print(f"warning: {name} row {number} has {len(record)} fields, skipped")
            continue
        rows.append({c: convert(v) for c, v in zip(header, record)})
    return Table(tuple(header), rows)


def main() -> None:
    tables: Tables = {}
    lines = iter(sys.stdin.read().splitlines())
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        try:
            if text.startswith("table "):
                name = text.split(None, 1)[1]
                body: list[str] = []
                for row in lines:
                    if row.strip() == "end":
                        break
                    body.append(row)
                else:
                    raise QueryError(f"table {name!r} is missing 'end'")
                tables[name] = load_table(name, body)
            else:
                print(f"> {text}")
                for output in render(run_query(text, tables)):
                    print(output)
        except QueryError as exc:
            print(f"error: {exc}")


if __name__ == "__main__":
    main()
