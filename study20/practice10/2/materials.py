"""Materials selection database with a small query language (in-memory SQLite).

Commands, one per line; '#' starts a comment:

    property NAME UNIT
    material NAME CATEGORY [PROP=VALUE ...]
    set NAME PROP=VALUE ...          ('PROP=' removes the value)
    delete NAME
    show NAME
    compare A B
    find CONDITION [sort PROP [asc|desc]] [limit N]
    index NAME = EXPRESSION          performance index, e.g. modulus^0.5/density
    rank INDEX [where CONDITION] [top N]
    stats PROP [by category]
    pareto PROP min|max PROP min|max [where CONDITION]

A CONDITION combines comparisons with and, or, not and parentheses:
    density < 3000 and (category = metal or name ~ "al*") and has cost
A comparison on a property that a material lacks is false.
"""

from __future__ import annotations

import math
import re
import sqlite3
import statistics
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from itertools import groupby
from operator import itemgetter

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE property (name TEXT PRIMARY KEY, unit TEXT NOT NULL);
CREATE TABLE material (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL
);
CREATE TABLE value (
    material INTEGER NOT NULL REFERENCES material(id) ON DELETE CASCADE,
    property TEXT NOT NULL REFERENCES property(name),
    number REAL NOT NULL,
    PRIMARY KEY (material, property)
);
"""
RESERVED = {"and", "or", "not", "has", "name", "category", "sort", "limit",
            "where", "top", "by", "sqrt", "log"}
NAME_RE = re.compile(r"[A-Za-z][\w-]*")
TOKEN_RE = re.compile(
    r'\s*(?:(\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|([A-Za-z_]\w*)|"([^"]*)"'
    r"|(<=|>=|!=|[-<>=~()+*/^])|(\S))"
)


class QueryError(Exception):
    pass


@dataclass(frozen=True)
class Token:
    kind: str  # number, word, string or symbol
    text: str


class Stream:
    """A cursor over the tokens of one expression."""

    KINDS = ("number", "word", "string", "symbol")

    def __init__(self, source: str) -> None:
        self.tokens: list[Token] = []
        for match in TOKEN_RE.finditer(source):
            group = match.lastindex
            if group is None:
                continue
            if group == 5:
                raise QueryError(f"unexpected character '{match[5]}'")
            self.tokens.append(Token(self.KINDS[group - 1], match[group]))
        self.position = 0

    def accept(self, *texts: str) -> str | None:
        if self.position < len(self.tokens):
            token = self.tokens[self.position]
            if token.kind != "string" and token.text in texts:
                self.position += 1
                return token.text
        return None

    def take(self) -> Token:
        if self.position >= len(self.tokens):
            raise QueryError("expression ends too soon")
        self.position += 1
        return self.tokens[self.position - 1]

    def require(self, text: str) -> None:
        if not self.accept(text):
            raise QueryError(f"expected '{text}'")

    def finish(self) -> None:
        if self.position < len(self.tokens):
            raise QueryError(f"unexpected '{self.tokens[self.position].text}'")


# A compiled index takes a material's properties and returns a number.
Formula = Callable[[Mapping[str, float]], float]
Fragment = tuple[str, list[object]]


class Database:
    def __init__(self) -> None:
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(SCHEMA)
        self.indices: dict[str, tuple[str, Formula]] = {}

    def units(self) -> dict[str, str]:
        return dict(self.db.execute("SELECT name, unit FROM property ORDER BY rowid"))

    def check_property(self, name: str) -> str:
        if name not in self.units():
            raise QueryError(f"unknown property '{name}'")
        return name

    def material_id(self, name: str) -> int:
        row = self.db.execute("SELECT id FROM material WHERE name = ?", (name,)).fetchone()
        if row is None:
            raise QueryError(f"unknown material '{name}'")
        return row[0]

    def values(self, material: int) -> dict[str, float]:
        query = "SELECT property, number FROM value WHERE material = ?"
        return dict(self.db.execute(query, (material,)))

    def assign(self, material: int, assignments: Sequence[str]) -> None:
        for item in assignments:
            prop, equals, text = item.partition("=")
            if not equals:
                raise QueryError(f"expected PROP=VALUE, got '{item}'")
            self.check_property(prop)
            if not text:
                self.db.execute("DELETE FROM value WHERE material = ? AND property = ?",
                                (material, prop))
                continue
            try:
                number = float(text)
            except ValueError:
                raise QueryError(f"'{text}' is not a number") from None
            if not math.isfinite(number):
                raise QueryError(f"'{text}' is not finite")
            self.db.execute("INSERT OR REPLACE INTO value VALUES (?, ?, ?)",
                            (material, prop, number))

    # -- conditions are translated into parameterised SQL -------------------

    def condition(self, source: str) -> Fragment:
        stream = Stream(source)
        fragment = self._either(stream)
        stream.finish()
        return fragment

    def _either(self, stream: Stream) -> Fragment:
        sql, params = self._both(stream)
        while stream.accept("or"):
            right, more = self._both(stream)
            sql, params = f"({sql} OR {right})", params + more
        return sql, params

    def _both(self, stream: Stream) -> Fragment:
        sql, params = self._test(stream)
        while stream.accept("and"):
            right, more = self._test(stream)
            sql, params = f"({sql} AND {right})", params + more
        return sql, params

    def _test(self, stream: Stream) -> Fragment:
        if stream.accept("not"):
            sql, params = self._test(stream)
            return f"NOT {sql}", params
        if stream.accept("("):
            fragment = self._either(stream)
            stream.require(")")
            return fragment
        exists = "EXISTS (SELECT 1 FROM value v WHERE v.material = m.id AND v.property = ?{})"
        if stream.accept("has"):
            return exists.format(""), [self.check_property(stream.take().text)]
        subject = stream.take().text
        operator = stream.accept("<", "<=", ">", ">=", "=", "!=", "~")
        if operator is None:
            raise QueryError(f"expected a comparison after '{subject}'")
        operand = stream.take()
        if subject in ("name", "category"):
            if operator not in ("=", "!=", "~"):
                raise QueryError(f"'{subject}' only supports =, != and ~")
            comparator = "GLOB" if operator == "~" else operator
            return f"(m.{subject} {comparator} ?)", [operand.text]
        self.check_property(subject)
        negative = operand.text == "-"
        if negative:
            operand = stream.take()
        if operator == "~" or operand.kind != "number":
            raise QueryError(f"'{subject}' must be compared with a number")
        number = float(operand.text) * (-1 if negative else 1)
        return exists.format(f" AND v.number {operator} ?"), [subject, number]

    def select(self, where: str | None, order: str = "") -> list[tuple[int, str, str]]:
        sql, params = self.condition(where) if where is not None else ("1", [])
        query = f"SELECT m.id, m.name, m.category FROM material m WHERE {sql} {order}"
        return self.db.execute(query, params).fetchall()

    # -- index expressions are compiled into closures -----------------------

    def formula(self, source: str) -> Formula:
        stream = Stream(source)
        result = self._sum(stream)
        stream.finish()
        return result

    def _sum(self, stream: Stream) -> Formula:
        left = self._product(stream)
        while symbol := stream.accept("+", "-"):
            right = self._product(stream)
            sign = 1 if symbol == "+" else -1
            left = lambda p, a=left, b=right, s=sign: a(p) + s * b(p)
        return left

    def _product(self, stream: Stream) -> Formula:
        left = self._factor(stream)
        while symbol := stream.accept("*", "/"):
            right = self._factor(stream)
            if symbol == "*":
                left = lambda p, a=left, b=right: a(p) * b(p)
            else:
                left = lambda p, a=left, b=right: a(p) / b(p)
        return left

    def _factor(self, stream: Stream) -> Formula:
        if stream.accept("-"):
            inner = self._factor(stream)
            return lambda p: -inner(p)
        base = self._primary(stream)
        if stream.accept("^"):
            exponent = self._factor(stream)
            return lambda p: math.pow(base(p), exponent(p))
        return base

    def _primary(self, stream: Stream) -> Formula:
        if stream.accept("("):
            inner = self._sum(stream)
            stream.require(")")
            return inner
        token = stream.take()
        if token.kind == "number":
            constant = float(token.text)
            return lambda p: constant
        if token.text in ("sqrt", "log"):
            function = getattr(math, token.text)
            stream.require("(")
            argument = self._sum(stream)
            stream.require(")")
            return lambda p: function(argument(p))
        if token.kind != "word":
            raise QueryError(f"unexpected '{token.text}'")
        return itemgetter(self.check_property(token.text))


COMMANDS: dict[str, Callable[[Database, str], None]] = {}


def command(function: Callable[[Database, str], None]) -> Callable[[Database, str], None]:
    COMMANDS[function.__name__.removeprefix("do_")] = function
    return function


def table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> Iterator[str]:
    widths = [max(map(len, column)) for column in zip(header, *rows)]
    for row in (header, *rows):
        first, *rest = row
        cells = [first.ljust(widths[0])] + [c.rjust(w) for c, w in zip(rest, widths[1:])]
        yield "  " + "  ".join(cells)


def number_cell(value: float | None) -> str:
    return "-" if value is None else f"{value:.4g}"


def split_clause(text: str, keyword: str) -> tuple[str, str | None]:
    parts = re.split(rf"(?:^|\s){keyword}(?:\s|$)", text, maxsplit=1)
    return parts[0].strip(), parts[1].strip() if len(parts) == 2 else None


def positive_int(text: str | None, default: int) -> int:
    if text is None:
        return default
    if not text.isdecimal() or int(text) == 0:
        raise QueryError(f"'{text}' is not a positive whole number")
    return int(text)


@command
def do_property(db: Database, rest: str) -> None:
    words = rest.split()
    if len(words) != 2 or not NAME_RE.fullmatch(words[0]) or words[0] in RESERVED:
        raise QueryError("usage: property NAME UNIT (NAME must not be a keyword)")
    if words[0] in db.units():
        raise QueryError(f"property '{words[0]}' already exists")
    db.db.execute("INSERT INTO property VALUES (?, ?)", words)


@command
def do_material(db: Database, rest: str) -> None:
    words = rest.split()
    if len(words) < 2 or not all(NAME_RE.fullmatch(w) for w in words[:2]):
        raise QueryError("usage: material NAME CATEGORY [PROP=VALUE ...]")
    try:
        cursor = db.db.execute("INSERT INTO material (name, category) VALUES (?, ?)", words[:2])
    except sqlite3.IntegrityError:
        raise QueryError(f"material '{words[0]}' already exists") from None
    assert cursor.lastrowid is not None
    db.assign(cursor.lastrowid, words[2:])


@command
def do_set(db: Database, rest: str) -> None:
    name, *assignments = rest.split() or [""]
    if not assignments:
        raise QueryError("usage: set NAME PROP=VALUE ...")
    db.assign(db.material_id(name), assignments)


@command
def do_delete(db: Database, rest: str) -> None:
    db.db.execute("DELETE FROM material WHERE id = ?", (db.material_id(rest),))
    print(f"deleted {rest}")


@command
def do_show(db: Database, rest: str) -> None:
    key = db.material_id(rest)
    values = db.values(key)
    (category,) = db.db.execute("SELECT category FROM material WHERE id = ?", (key,)).fetchone()
    print(f"{rest} ({category})")
    for prop, unit in db.units().items():
        if prop in values:
            print(f"  {prop:<12}{values[prop]:>12.5g} {unit}")


@command
def do_compare(db: Database, rest: str) -> None:
    names = rest.split()
    if len(names) != 2:
        raise QueryError("usage: compare A B")
    first, second = (db.values(db.material_id(n)) for n in names)
    rows = []
    for prop in db.units():
        a, b = first.get(prop), second.get(prop)
        if a is None and b is None:
            continue
        ratio = f"{a / b:.2f}" if a is not None and b else "-"
        rows.append([prop, number_cell(a), number_cell(b), ratio])
    print("\n".join(table(["property", *names, "ratio"], rows)))


@command
def do_find(db: Database, rest: str) -> None:
    rest, limit = split_clause(rest, "limit")
    condition, sorting = split_clause(rest, "sort")
    if not condition:
        raise QueryError("find needs a condition")
    matches = db.select(condition, "ORDER BY m.name")
    records = [(name, category, db.values(key)) for key, name, category in matches]
    shown = [p for p in db.units() if re.search(rf"\b{p}\b", condition)]
    if sorting is not None:
        prop, *direction = sorting.split() or [""]
        db.check_property(prop)
        if direction not in ([], ["asc"], ["desc"]):
            raise QueryError("sort direction is asc or desc")
        # Materials without the property always go last.
        sign = -1 if direction == ["desc"] else 1
        records.sort(key=lambda r: (prop not in r[2], sign * r[2].get(prop, 0)))
        if prop not in shown:
            shown.append(prop)
    print(f"find {condition}: {len(records)} match(es)")
    rows = [[name, category, *(number_cell(v.get(p)) for p in shown)]
            for name, category, v in records[:positive_int(limit, len(records) or 1)]]
    if rows:
        print("\n".join(table(["name", "category", *shown], rows)))


@command
def do_index(db: Database, rest: str) -> None:
    name, equals, source = (part.strip() for part in rest.partition("="))
    if not equals or not NAME_RE.fullmatch(name):
        raise QueryError("usage: index NAME = EXPRESSION")
    db.indices[name] = (source, db.formula(source))


@command
def do_rank(db: Database, rest: str) -> None:
    rest, top = split_clause(rest, "top")
    name, where = split_clause(rest, "where")
    if name not in db.indices:
        raise QueryError(f"unknown index '{name}'")
    source, formula = db.indices[name]
    scored: list[tuple[float, str]] = []
    skipped = []
    for key, material, _ in db.select(where, "ORDER BY m.name"):
        try:
            scored.append((formula(db.values(key)), material))
        except (KeyError, ZeroDivisionError, ValueError, OverflowError):
            skipped.append(material)
    scored.sort(key=lambda pair: -pair[0])
    print(f"rank by {name} = {source}" + (f" where {where}" if where else ""))
    for place, (score, material) in enumerate(scored[:positive_int(top, 10)], start=1):
        print(f"  {place:>2}. {material:<12} {score:10.4g}  {score / scored[0][0]:6.1%}"
              if scored[0][0] > 0 else f"  {place:>2}. {material:<12} {score:10.4g}")
    if skipped:
        print(f"  not rankable: {', '.join(skipped)}")


@command
def do_stats(db: Database, rest: str) -> None:
    words = rest.split()
    if len(words) not in (1, 3) or (len(words) == 3 and words[1:] != ["by", "category"]):
        raise QueryError("usage: stats PROP [by category]")
    prop = db.check_property(words[0])
    group = "m.category" if len(words) == 3 else "'all'"
    query = (f"SELECT {group} AS g, v.number FROM value v JOIN material m ON m.id = v.material "
             "WHERE v.property = ? ORDER BY g, v.number")
    rows = []
    for label, members in groupby(db.db.execute(query, (prop,)), key=itemgetter(0)):
        data = [number for _, number in members]
        spread = statistics.stdev(data) if len(data) > 1 else None
        rows.append([label, str(len(data)), *map(number_cell, (
            data[0], statistics.median(data), statistics.fmean(data), data[-1], spread))])
    print(f"stats for {prop} ({db.units()[prop]})")
    if rows:
        print("\n".join(table(["group", "n", "min", "median", "mean", "max", "sd"], rows)))
    else:
        print("  no data")


@command
def do_pareto(db: Database, rest: str) -> None:
    spec, where = split_clause(rest, "where")
    words = spec.split()
    if len(words) != 4 or not {words[1], words[3]} <= {"min", "max"}:
        raise QueryError("usage: pareto PROP min|max PROP min|max [where CONDITION]")
    props = [db.check_property(words[0]), db.check_property(words[2])]
    signs = [1 if goal == "min" else -1 for goal in (words[1], words[3])]
    points = {}
    for key, name, _ in db.select(where):
        values = db.values(key)
        if all(p in values for p in props):
            points[name] = tuple(s * values[p] for s, p in zip(signs, props))

    def dominated(point: tuple[float, ...]) -> bool:
        return any(other != point and all(o <= p for o, p in zip(other, point))
                   for other in points.values())

    front = sorted((point, name) for name, point in points.items() if not dominated(point))
    print(f"pareto front of {spec}: {len(front)} of {len(points)}")
    rows = [[name, *(number_cell(s * x) for s, x in zip(signs, point))] for point, name in front]
    if rows:
        print("\n".join(table(["name", *props], rows)))


def main() -> None:
    database = Database()
    for line_number, raw in enumerate(sys.stdin, start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        word, _, rest = line.partition(" ")
        try:
            if word not in COMMANDS:
                raise QueryError(f"unknown command '{word}'")
            # The transaction rolls back a command that fails half way.
            with database.db:
                COMMANDS[word](database, rest.strip())
        except QueryError as error:
            print(f"line {line_number}: {error}")
        except RecursionError:
            print(f"line {line_number}: expression is nested too deeply")


if __name__ == "__main__":
    main()
