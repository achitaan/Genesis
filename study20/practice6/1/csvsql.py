"""Answer small SQL queries over CSV tables given on standard input.

Input consists of tables and queries in any order:

    table NAME          followed by CSV lines up to a blank line
    SELECT ... ;        a query, possibly over several lines

Supported: expressions with aliases, JOIN ... ON, LEFT JOIN, WHERE, GROUP BY,
HAVING, ORDER BY ... DESC, LIMIT, LIKE, IS NULL, and aggregate functions.
Empty CSV fields are NULL, and columns of numbers are recognised.
"""
from __future__ import annotations

import csv
import operator
import re
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from itertools import islice

Value = str | int | float | bool | None
Row = dict[str, Value]
Expr = tuple        # ("lit", value), ("col", name), ("op", symbol, a, b), ...

TOKEN = re.compile(
    r"\s*(?:(?P<num>\d+(?:\.\d+)?)|'(?P<str>(?:[^']|'')*)'"
    r"|(?P<word>[A-Za-z_]\w*(?:\.\w+)?)|(?P<sym><>|<=|>=|!=|\|\||[-+*/=<>(),]))")
RESERVED = set("select from join left on where group by having order limit as and or not like "
               "is null asc desc".split())
AGGREGATES = {"count", "sum", "avg", "min", "max"}
COMPARISONS: dict[str, Callable[..., bool]] = {
    "=": operator.eq, "<>": operator.ne, "<": operator.lt, "<=": operator.le,
    ">": operator.gt, ">=": operator.ge,
}
SCALARS: dict[str, Callable[..., Value]] = {
    "upper": lambda s: None if s is None else str(s).upper(),
    "round": lambda n, digits=0: None if n is None else round(n, digits) if digits else round(n),
    "coalesce": lambda *values: next((v for v in values if v is not None), None),
}


AMBIGUOUS = "\0ambiguous"     # stands in for a column name that two tables share


class SqlError(Exception):
    pass


@dataclass
class Table:
    columns: list[str]
    rows: list[list[Value]]


@dataclass
class Join:
    table: str
    alias: str
    left: bool
    on: Expr


@dataclass
class Query:
    columns: list[tuple[Expr, str]] = field(default_factory=list)   # ("*",) for all
    table: str = ""
    alias: str = ""
    joins: list[Join] = field(default_factory=list)
    where: Expr | None = None
    group: list[Expr] = field(default_factory=list)
    having: Expr | None = None
    order: list[tuple[Expr, bool]] = field(default_factory=list)
    limit: int | None = None


class Parser:
    def __init__(self, text: str) -> None:
        self.tokens: list[tuple[str, str]] = []
        text, position = text.strip(), 0
        while position < len(text):
            match = TOKEN.match(text, position)
            if not match or match.lastgroup is None:
                raise SqlError(f"cannot read query at '{text[position:position + 12].strip()}'")
            kind, value = match.lastgroup, match[match.lastgroup]
            if kind == "word" and value.lower() in RESERVED:
                kind, value = "key", value.lower()
            self.tokens.append((kind, value))
            position = match.end()
        self.tokens.append(("end", "end of query"))
        self.index = 0

    def accept(self, *values: str) -> str | None:
        kind, value = self.tokens[self.index]
        if kind in ("key", "sym") and value in values:
            self.index += 1
            return value
        return None

    def expect(self, value: str) -> None:
        if not self.accept(value):
            raise SqlError(f"expected '{value}' but found '{self.tokens[self.index][1]}'")

    def take(self, kind: str, what: str) -> str:
        found, value = self.tokens[self.index]
        if found != kind:
            raise SqlError(f"expected {what} but found '{value}'")
        self.index += 1
        return value

    def query(self) -> Query:
        query = Query()
        self.expect("select")
        query.columns = self.listed(self.column)
        self.expect("from")
        query.table, query.alias = self.source()
        while kind := self.accept("join", "left"):
            if kind == "left":
                self.expect("join")
            table, alias = self.source()
            self.expect("on")
            query.joins.append(Join(table, alias, kind == "left", self.expression()))
        if self.accept("where"):
            query.where = self.expression()
        if self.accept("group"):
            self.expect("by")
            query.group = self.listed(self.expression)
        if self.accept("having"):
            query.having = self.expression()
        if self.accept("order"):
            self.expect("by")
            query.order = self.listed(self.ordering)
        if self.accept("limit"):
            query.limit = int(float(self.take("num", "a number")))
        self.take("end", "end of query")
        return query

    def listed[T](self, parse: Callable[[], T]) -> list[T]:
        items = [parse()]
        while self.accept(","):
            items.append(parse())
        return items

    def source(self) -> tuple[str, str]:
        name = self.take("word", "a table name")
        self.accept("as")
        alias = self.take("word", "") if self.tokens[self.index][0] == "word" else name
        return name, alias

    def column(self) -> tuple[Expr, str]:
        if self.accept("*"):
            return ("*",), "*"
        start = self.index
        expr = self.expression()
        label = "".join(value for _, value in self.tokens[start:self.index])
        if expr[0] == "col":
            label = label.rpartition(".")[2]
        if self.accept("as") or self.tokens[self.index][0] == "word":
            label = self.take("word", "a column label")
        return expr, label

    def ordering(self) -> tuple[Expr, bool]:
        return self.expression(), self.accept("asc", "desc") == "desc"

    def chain(self, operand: Callable[[], Expr], *symbols: str) -> Expr:
        """Parse operands joined by left-associative operators."""
        left = operand()
        while symbol := self.accept(*symbols):
            left = ("op", symbol, left, operand())
        return left

    def expression(self) -> Expr:
        return self.chain(lambda: self.chain(self.negation, "and"), "or")

    def negation(self) -> Expr:
        if self.accept("not"):
            return ("not", self.negation())
        return self.predicate()

    def predicate(self) -> Expr:
        left = self.sum()
        if symbol := self.accept("=", "<>", "!=", "<", "<=", ">", ">="):
            return ("op", symbol.replace("!=", "<>"), left, self.sum())
        if self.accept("is"):
            negated = self.accept("not")
            self.expect("null")
            return ("not", ("null", left)) if negated else ("null", left)
        negated = self.accept("not")
        if self.accept("like"):
            like = ("like", left, self.sum())
            return ("not", like) if negated else like
        if negated:
            raise SqlError("expected LIKE after NOT")
        return left

    def sum(self) -> Expr:
        return self.chain(lambda: self.chain(self.atom, "*", "/"), "+", "-", "||")

    def atom(self) -> Expr:
        if self.accept("("):
            inner = self.expression()
            self.expect(")")
            return inner
        if self.accept("-"):
            return ("op", "-", ("lit", 0), self.atom())
        kind, value = self.tokens[self.index]
        self.index += 1
        match kind:
            case "num":
                return ("lit", float(value) if "." in value else int(value))
            case "str":
                return ("lit", value.replace("''", "'"))
            case "word" if not self.accept("("):
                return ("col", value.lower())
            case "word":
                return self.call(value.lower())
        raise SqlError(f"unexpected '{value}'")

    def call(self, name: str) -> Expr:
        if name in AGGREGATES:
            star = name == "count" and self.accept("*")
            argument = ("lit", 1) if star else self.expression()
            self.expect(")")
            return ("agg", name, argument)
        if name not in SCALARS:
            raise SqlError(f"unknown function '{name}'")
        arguments = self.listed(self.expression)
        self.expect(")")
        return ("call", name, arguments)


def binary(symbol: str, a: Value, b: Value) -> Value:
    if a is None or b is None:
        return None
    if symbol == "||":
        return show(a) + show(b)
    try:
        if symbol in COMPARISONS:
            return COMPARISONS[symbol](a, b)
        if symbol == "/":
            return a / b if b else None
        if isinstance(a, str) or isinstance(b, str):
            raise TypeError
        return {"+": operator.add, "-": operator.sub, "*": operator.mul}[symbol](a, b)
    except TypeError:
        raise SqlError(f"cannot apply {symbol} to {a!r} and {b!r}") from None


def evaluate(expr: Expr, row: Row, group: list[Row] | None = None) -> Value:
    """Evaluate with SQL's three-valued logic; None stands for unknown."""
    match expr:
        case ("lit", value):
            return value
        case ("col", name):
            if name not in row:
                raise SqlError(f"unknown column '{name}'")
            if row[name] is AMBIGUOUS:
                raise SqlError(f"column '{name}' is ambiguous")
            return row[name]
        case ("op", "and" | "or" as word, a, b):
            decisive = word == "or"
            values = [evaluate(a, row, group), evaluate(b, row, group)]
            if any(v is not None and bool(v) == decisive for v in values):
                return decisive
            return None if None in values else not decisive
        case ("op", symbol, a, b):
            return binary(symbol, evaluate(a, row, group), evaluate(b, row, group))
        case ("not", a):
            value = evaluate(a, row, group)
            return None if value is None else not value
        case ("null", a):
            return evaluate(a, row, group) is None
        case ("like", a, pattern):
            value, like = evaluate(a, row, group), evaluate(pattern, row, group)
            if value is None or like is None:
                return None
            regex = re.escape(str(like)).replace("%", ".*").replace("_", ".")
            return re.fullmatch(regex, str(value), re.IGNORECASE | re.DOTALL) is not None
        case ("call", name, arguments):
            try:
                return SCALARS[name](*(evaluate(a, row, group) for a in arguments))
            except TypeError:
                raise SqlError(f"bad arguments for {name}") from None
        case ("agg", name, argument):
            if group is None:
                raise SqlError(f"{name} is not allowed here")
            found = [v for r in group if (v := evaluate(argument, r)) is not None]
            return aggregate(name, found)
    raise SqlError("* is only allowed on its own")


def aggregate(name: str, values: list) -> Value:
    if name == "count":
        return len(values)
    if not values:
        return None
    try:
        if name == "avg":
            return sum(values) / len(values)
        return {"min": min, "max": max, "sum": sum}[name](values)
    except TypeError:
        raise SqlError(f"{name} needs values of one suitable type") from None


def contains_aggregate(expr: object) -> bool:
    if isinstance(expr, tuple | list):
        return expr[:1] == ("agg",) or any(map(contains_aggregate, expr))
    return False


class Database:
    def __init__(self) -> None:
        self.tables: dict[str, Table] = {}

    def scan(self, name: str, alias: str) -> tuple[list[str], list[Row]]:
        table = self.tables.get(name.lower())
        if table is None:
            raise SqlError(f"no table called '{name}'")
        names = [f"{alias.lower()}.{column}" for column in table.columns]
        return names, [dict(zip(names, row)) for row in table.rows]

    def run(self, query: Query) -> tuple[list[str], list[list[Value]]]:
        names, rows = self.scan(query.table, query.alias)
        for join in query.joins:
            more, others = self.scan(join.table, join.alias)
            if set(more) & set(names):
                raise SqlError(f"table '{join.alias}' appears twice; give it an alias")
            names += more
            rows = list(self.join(rows, others, join, dict.fromkeys(more), short_names(names)))
        short = short_names(names)
        full = [with_short_names(row, short) for row in rows]
        if query.where:
            full = [row for row in full if evaluate(query.where, row)]

        columns = []
        for expr, label in query.columns:
            if expr == ("*",):
                columns += [(("col", name), name.partition(".")[2]) for name in names]
            else:
                columns.append((expr, label))
        labels = {label.lower(): expr for expr, label in columns}
        order = [(labels.get(e[1], e) if e[0] == "col" else e, down) for e, down in query.order]

        grouped = query.group or query.having or contains_aggregate([columns, order])
        units: list[tuple[Row, list[Row] | None]] = [(row, None) for row in full]
        if grouped:
            groups: dict[tuple, list[Row]] = {} if query.group else {(): []}
            for row in full:
                key = tuple(evaluate(expr, row) for expr in query.group)
                groups.setdefault(key, []).append(row)
            empty = with_short_names(dict.fromkeys(names), short)
            units = [(group[0] if group else empty, group) for group in groups.values()]
        if query.having:
            units = [unit for unit in units if evaluate(query.having, *unit)]
        for expr, down in reversed(order):
            units.sort(key=lambda unit: sort_key(evaluate(expr, *unit)), reverse=down)
        result = ([evaluate(expr, *unit) for expr, _ in columns] for unit in units)
        return [label for _, label in columns], [list(r) for r in islice(result, query.limit)]

    @staticmethod
    def join(rows: list[Row], others: list[Row], join: Join, blank: Row,
             short: Row) -> Iterator[Row]:
        for row in rows:
            matched = False
            for other in others:
                if evaluate(join.on, with_short_names(row | other, short)):
                    matched = True
                    yield row | other
            if join.left and not matched:
                yield row | blank


def short_names(names: list[str]) -> dict[str, str]:
    """Map each bare column name to its full name, or to AMBIGUOUS."""
    short: dict[str, str] = {}
    for name in names:
        bare = name.partition(".")[2]
        short[bare] = AMBIGUOUS if bare in short else name
    return short


def with_short_names(row: Row, short: dict[str, str]) -> Row:
    return row | {bare: row.get(name, AMBIGUOUS) for bare, name in short.items()}


def sort_key(value: Value) -> tuple:
    return (value is not None, isinstance(value, str), value if value is not None else 0)


def show(value: Value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".")
    return str(value).lower() if isinstance(value, bool) else str(value)


def load_table(name: str, lines: list[str]) -> Table:
    header, *body = csv.reader(lines, skipinitialspace=True)
    columns = [column.strip().lower() for column in header]
    for number, record in enumerate(body, 1):
        if len(record) != len(columns):
            print(f"table {name}: row {number} has {len(record)} fields, expected {len(columns)}; skipped")
    records = [record for record in body if len(record) == len(columns)]
    converted = []
    for values in zip(*records):
        filled = [v for v in values if v]
        kind: Callable = str
        if all(re.fullmatch(r"-?\d+", v) for v in filled):
            kind = int
        elif all(re.fullmatch(r"-?\d+(\.\d+)?", v) for v in filled):
            kind = float
        converted.append([kind(v) if v else None for v in values])
    return Table(columns, [list(row) for row in zip(*converted)])


def print_result(labels: list[str], rows: list[list[Value]]) -> None:
    cells = [labels, *([show(v) for v in row] for row in rows)]
    widths = [max(map(len, column)) for column in zip(*cells)]
    for i, line in enumerate(cells):
        padded = (text.rjust(w) if i and isinstance(rows[i - 1][c], int | float) else text.ljust(w)
                  for c, (text, w) in enumerate(zip(line, widths)))
        print("  " + "  ".join(padded).rstrip())
        if i == 0:
            print("  " + "  ".join("-" * width for width in widths))
    print(f"  ({len(rows)} row{'s' * (len(rows) != 1)})")


def main() -> None:
    database = Database()
    lines = iter(sys.stdin.read().splitlines())
    for line in lines:
        if match := re.fullmatch(r"table\s+(\w+)\s*", line):
            body = list(iter(lambda: next(lines, "").strip(), ""))
            if body:
                database.tables[match[1].lower()] = load_table(match[1], body)
            else:
                print(f"table {match[1]}: no header line")
        elif line.strip() and not line.startswith("--"):
            while not line.rstrip().endswith(";") and (more := next(lines, None)) is not None:
                line += " " + more.strip()
            print("> " + line)
            try:
                print_result(*database.run(Parser(line.rstrip().removesuffix(";")).query()))
            except SqlError as error:
                print(f"  error: {error}")


if __name__ == "__main__":
    main()
