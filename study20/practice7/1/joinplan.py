"""Cost-based query planner for select-project-join queries.

    table NAME ROWS col:distinct[:min..max] ...
    index NAME COLUMN
    select col, ... from table [alias], ... [where cond and ...] [order by col]

A condition compares a column with a column, a number or a 'string'.  For each
query the planner searches all join orders (dynamic programming over sets of
tables, keeping the cheapest plan per set and per useful sort order) and prints
the winning plan as a tree with estimated rows and cost.
"""

from __future__ import annotations

import math
import re
import sys
from dataclasses import dataclass, field
from functools import cached_property, reduce
from itertools import combinations

PAGE_ROWS = 100         # rows that fit in one page
PAGE_COST = 1.0         # reading a page sequentially
SEEK_COST = 4.0         # reading a page through an index
ROW_COST = 0.01         # handling one row


class QueryError(ValueError):
    pass


@dataclass
class Column:
    name: str
    distinct: int
    low: float | None = None
    high: float | None = None


@dataclass
class Table:
    name: str
    rows: int
    columns: dict[str, Column]
    indexes: set[str] = field(default_factory=set)

    @property
    def pages(self) -> int:
        return max(1, math.ceil(self.rows / PAGE_ROWS))


@dataclass(frozen=True)
class Ref:
    alias: str
    column: str

    def __str__(self) -> str:
        return f"{self.alias}.{self.column}"


@dataclass(frozen=True)
class Condition:
    left: Ref
    op: str
    right: Ref | float | str

    @cached_property
    def aliases(self) -> frozenset[str]:
        refs = [side for side in (self.left, self.right) if isinstance(side, Ref)]
        return frozenset(ref.alias for ref in refs)

    @property
    def is_equijoin(self) -> bool:
        return self.op == "=" and len(self.aliases) == 2

    def side(self, aliases: frozenset[str]) -> Ref:
        """The column of an equijoin that belongs to one of `aliases`."""
        assert isinstance(self.right, Ref)
        return self.left if self.left.alias in aliases else self.right

    def __str__(self) -> str:
        right = self.right
        if isinstance(right, float):
            shown = f"{right:g}"
        else:
            shown = str(right) if isinstance(right, Ref) else f"'{right}'"
        return f"{self.left} {self.op} {shown}"


@dataclass(frozen=True)
class Plan:
    label: str
    cost: float
    rows: float
    order: Ref | None = None
    children: tuple[Plan, ...] = ()

    def lines(self, depth: int = 0) -> list[str]:
        text = f"{'  ' * depth}{self.label}"
        own = [f"  {text:<62} rows={self.rows:<9.0f} cost={self.cost:.1f}"]
        return reduce(lambda acc, child: acc + child.lines(depth + 1), self.children, own)


@dataclass
class Query:
    columns: list[Ref]
    tables: dict[str, Table]
    conditions: list[Condition]
    order: Ref | None


# ---------------------------------------------------------------- parsing

TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?)|'([^']*)'|([A-Za-z_]\w*)|(<=|>=|<>|[=<>.,*]))")
RESERVED = {"select", "from", "where", "and", "order", "by"}
FLIPPED = {"<": ">", ">": "<", "<=": ">=", ">=": "<=", "=": "=", "<>": "<>"}


class QueryParser:
    def __init__(self, text: str, catalog: dict[str, Table]) -> None:
        self.catalog = catalog
        self.tokens: list[tuple[str, str]] = []
        pos, text = 0, text.rstrip().rstrip(";")
        while pos < len(text):
            match = TOKEN.match(text, pos)
            if not match:
                raise QueryError(f"cannot read {text[pos:].strip()!r}")
            kind = ("number", "string", "name", "op")[(match.lastindex or 1) - 1]
            value = match[match.lastindex or 0]
            if kind == "name":
                value = value.lower()
                kind = "word" if value in RESERVED else kind
            self.tokens.append((kind, value))
            pos = match.end()
        self.tokens.append(("end", "end of query"))
        self.tables: dict[str, Table] = {}

    def take(self, *wanted: str) -> str:
        kind, value = self.tokens[0]
        if value not in wanted and kind not in wanted:
            raise QueryError(f"expected {' or '.join(wanted)}, found {value!r}")
        self.tokens.pop(0)
        return value

    def next_is(self, value: str) -> bool:
        if self.tokens[0] in (("op", value), ("word", value)):
            self.tokens.pop(0)
            return True
        return False

    def parse(self) -> Query:
        self.take("select")
        names = [] if self.next_is("*") else [self.raw_ref()]
        while names and self.next_is(","):
            names.append(self.raw_ref())
        self.take("from")
        self.table()
        while self.next_is(","):
            self.table()
        conditions: list[Condition] = []
        if self.next_is("where"):
            conditions.append(self.condition())
            while self.next_is("and"):
                conditions.append(self.condition())
        order = None
        if self.next_is("order"):
            self.take("by")
            order = self.resolve(*self.raw_ref())
        self.take("end")
        return Query([self.resolve(*name) for name in names], self.tables, conditions, order)

    def table(self) -> None:
        name = self.take("name")
        if name not in self.catalog:
            raise QueryError(f"no table called {name}")
        alias = self.take("name") if self.tokens[0][0] == "name" else name
        if alias in self.tables:
            raise QueryError(f"{alias} appears twice in from")
        self.tables[alias] = self.catalog[name]

    def raw_ref(self) -> tuple[str | None, str]:
        first = self.take("name")
        return (first, self.take("name")) if self.next_is(".") else (None, first)

    def resolve(self, alias: str | None, column: str) -> Ref:
        if alias is not None and alias not in self.tables:
            raise QueryError(f"{alias} is not in the from list")
        owners = [a for a, t in self.tables.items() if column in t.columns and alias in (None, a)]
        if len(owners) != 1:
            problem = "is ambiguous" if owners else "does not exist"
            raise QueryError(f"column {alias + '.' if alias else ''}{column} {problem}")
        return Ref(owners[0], column)

    def operand(self) -> Ref | float | str:
        kind, value = self.tokens[0]
        if kind == "name":
            return self.resolve(*self.raw_ref())
        self.take("number", "string", "name")
        return float(value) if kind == "number" else value

    def condition(self) -> Condition:
        left, op, right = self.operand(), self.take("=", "<", ">", "<=", ">=", "<>"), self.operand()
        if not isinstance(left, Ref):
            left, op, right = right, FLIPPED[op], left
        if not isinstance(left, Ref):
            raise QueryError("a condition must mention a column")
        return Condition(left, op, right)


# --------------------------------------------------------------- planning

class Planner:
    def __init__(self, query: Query) -> None:
        self.query = query
        self.single: dict[str, list[Condition]] = {alias: [] for alias in query.tables}
        self.joins: list[Condition] = []
        for condition in query.conditions:
            if len(condition.aliases) == 1:
                self.single[condition.left.alias].append(condition)
            else:
                self.joins.append(condition)
        self.considered = 0

    def column(self, ref: Ref) -> Column:
        return self.query.tables[ref.alias].columns[ref.column]

    def selectivity(self, condition: Condition) -> float:
        column = self.column(condition.left)
        if isinstance(condition.right, Ref):
            equal = 1 / max(column.distinct, self.column(condition.right).distinct)
            return {"=": equal, "<>": 1 - equal}.get(condition.op, 1 / 3)
        equal = 1 / column.distinct
        if condition.op in ("=", "<>"):
            value = condition.right
            outside = (isinstance(value, float) and column.low is not None
                       and not column.low <= value <= (column.high or 0))
            equal = 0.0 if outside else equal
            return equal if condition.op == "=" else 1 - equal
        if isinstance(condition.right, str) or column.low is None or column.high is None:
            return 1 / 3
        below = (condition.right - column.low) / ((column.high - column.low) or 1)
        below = min(1.0, max(0.0, below))
        return below if condition.op[0] == "<" else 1 - below

    def interesting(self, order: Ref | None) -> Ref | None:
        """Forget sort orders that neither a merge join nor the query can use."""
        if order == self.query.order or any(order in (j.left, j.right) for j in self.joins if j.is_equijoin):
            return order
        return None

    def scans(self, alias: str) -> list[Plan]:
        table, filters = self.query.tables[alias], self.single[alias]
        name = table.name if alias == table.name else f"{table.name} {alias}"
        rows = table.rows * math.prod(map(self.selectivity, filters))

        def describe(kind: str, rest: list[Condition]) -> str:
            return f"{kind} {name}" + (f" [{' and '.join(map(str, rest))}]" if rest else "")

        plans = [Plan(describe("scan", filters), table.pages * PAGE_COST + table.rows * ROW_COST, rows)]
        for column in sorted(table.indexes):
            order = self.interesting(Ref(alias, column))
            usable = [c for c in filters if c.left.column == column and c.op != "<>"
                      and not isinstance(c.right, Ref)]
            if not usable and order is None:
                continue
            matched = table.rows * math.prod(map(self.selectivity, usable))
            cost = SEEK_COST + matched * (SEEK_COST + ROW_COST)
            rest = [c for c in filters if c not in usable]
            keys = f" for {' and '.join(map(str, usable))}" if usable else ""
            plans.append(Plan(describe(f"index {column}{keys} on", rest), cost, rows, order))
        return plans

    def sort(self, plan: Plan, key: Ref) -> Plan:
        if plan.order == key:
            return plan
        compare = plan.rows * math.log2(plan.rows + 2) * ROW_COST
        return Plan(f"sort by {key}", plan.cost + compare, plan.rows, key, (plan,))

    def join(self, left: Plan, right: Plan, left_set: frozenset[str], right_set: frozenset[str],
             rows: float, conditions: list[Condition]) -> list[Plan]:
        """All physical joins of two plans, `left` being the outer input."""
        both, emit = left.cost + right.cost, rows * ROW_COST
        text = " and ".join(map(str, conditions))
        plans = [Plan(f"nested loop on {text}" if text else "cross product",
                      both + left.rows * max(1.0, right.rows) * ROW_COST + emit,
                      rows, left.order, (left, right))]
        equijoins = [c for c in conditions if c.is_equijoin]
        if equijoins:
            # The right input is hashed, the left one streams past it.
            plans.append(Plan(f"hash join on {text}",
                              both + (left.rows + 2 * right.rows) * ROW_COST + emit,
                              rows, left.order, (left, right)))
        for condition in equijoins:
            a = self.sort(left, condition.side(left_set))
            b = self.sort(right, condition.side(right_set))
            plans.append(Plan(f"merge join on {text}",
                              a.cost + b.cost + (a.rows + b.rows) * ROW_COST + emit,
                              rows, self.interesting(a.order), (a, b)))
        if len(right_set) == 1:
            (alias,) = right_set
            table = self.query.tables[alias]
            for condition in equijoins:
                key = condition.side(right_set)
                if key.column not in table.indexes:
                    continue
                per_probe = table.rows / table.columns[key.column].distinct
                cost = left.cost + left.rows * (SEEK_COST + per_probe * (SEEK_COST + ROW_COST)) + emit
                probe = self.scans(alias)[0].label.replace("scan", f"probe {key.column} of", 1)
                inner = Plan(probe, SEEK_COST, per_probe)
                plans.append(Plan(f"index join on {text}", cost, rows, left.order, (left, inner)))
        return plans

    def keep_best(self, plans: list[Plan]) -> list[Plan]:
        self.considered += len(plans)
        best: dict[Ref | None, Plan] = {}
        for plan in sorted(plans, key=lambda p: p.cost):
            if None not in best or (plan.order is not None and plan.order not in best):
                best.setdefault(plan.order, plan)
        cheapest = min(best.values(), key=lambda p: p.cost)
        return [p for p in best.values() if p is cheapest or p.order is not None]

    def optimise(self) -> Plan:
        aliases = sorted(self.query.tables)
        table: dict[frozenset[str], list[Plan]] = {
            frozenset([alias]): self.keep_best(self.scans(alias)) for alias in aliases}
        for size in range(2, len(aliases) + 1):
            for group in map(frozenset, combinations(aliases, size)):
                inside = [c for c in self.joins if c.aliases <= group]
                rows = math.prod(table[frozenset([a])][0].rows for a in group)
                rows *= math.prod(map(self.selectivity, inside))
                linked, crossed = [], []
                for count in range(1, size):
                    for left in map(frozenset, combinations(sorted(group), count)):
                        right = group - left
                        here = [c for c in inside if not c.aliases <= left and not c.aliases <= right]
                        target = linked if here else crossed
                        for a in table[left]:
                            for b in table[right]:
                                target += self.join(a, b, left, right, rows, here)
                table[group] = self.keep_best(linked or crossed)
        finals = table[frozenset(aliases)]
        if self.query.order:
            finals = [self.sort(plan, self.query.order) for plan in finals]
        best = min(finals, key=lambda p: p.cost)
        shown = ", ".join(map(str, self.query.columns)) or "*"
        return Plan(f"project {shown}", best.cost + best.rows * ROW_COST, best.rows, best.order, (best,))


# --------------------------------------------------------------- commands

def declare_table(words: list[str], catalog: dict[str, Table]) -> str:
    if len(words) < 3 or not words[1].isdigit() or int(words[1]) == 0:
        raise QueryError("usage: table NAME ROWS col:distinct[:min..max] ...")
    name, rows = words[0].lower(), int(words[1])
    columns: dict[str, Column] = {}
    for word in words[2:]:
        match = re.fullmatch(r"([a-z_]\w*):(\d+)(?::(-?[\d.]+?)\.\.(-?[\d.]+))?", word.lower())
        if not match or not 0 < int(match[2]) <= rows:
            raise QueryError(f"bad column {word!r}")
        low, high = (float(match[3]), float(match[4])) if match[3] else (None, None)
        columns[match[1]] = Column(match[1], int(match[2]), low, high)
    catalog[name] = Table(name, rows, columns)
    return f"{name}: {rows} rows, {catalog[name].pages} pages"


def main() -> None:
    catalog: dict[str, Table] = {}
    for line in sys.stdin:
        words = line.split("--")[0].split()
        if not words:
            continue
        print(" ".join(words))
        try:
            match words[0].lower(), words[1:]:
                case "table", rest:
                    print(f"  {declare_table(rest, catalog)}")
                case "index", [name, column]:
                    if name not in catalog or column not in catalog[name].columns:
                        raise QueryError(f"no column {name}.{column}")
                    catalog[name].indexes.add(column)
                case "select", _:
                    planner = Planner(QueryParser(" ".join(words), catalog).parse())
                    plan = planner.optimise()
                    print("\n".join(plan.lines()))
                    print(f"  ({planner.considered} plans considered)")
                case command, _:
                    raise QueryError(f"cannot understand {command!r}")
        except QueryError as exc:
            print(f"  error: {exc}")


if __name__ == "__main__":
    main()
