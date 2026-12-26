"""sift: run small data pipelines over delimited records.

Input is a sequence of blocks.  `table NAME` is followed by CSV text (header
first) up to a blank line.  `run TABLE` is followed by indented steps, one per
line, each beginning with `|`:

    | where amount > 100 [and region = north ...]
    | derive total = price * qty
    | select region, total as revenue
    | sort -total, region          (- means descending)
    | group region: sum total, count, avg price
    | join customers on customer_id
    | distinct region
    | head 5
    | tee LABEL                    (report the number of records passing here)

Every step is a generator function wrapped by `Step`, and steps compose with
the `|` operator, so records stream except where an operation must see all.
"""

import csv
import io
import operator
import shlex
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from fractions import Fraction
from functools import partial, reduce, wraps
from itertools import chain, groupby, islice, takewhile

type Record = dict[str, object]
type Stream = Iterable[Record]

STEPS: dict[str, Callable[[str, "Context"], "Step"]] = {}
COMPARE = {
    "=": operator.eq, "!=": operator.ne, "<": operator.lt,
    ">": operator.gt, "<=": operator.le, ">=": operator.ge,
    "contains": lambda left, right: str(right) in str(left),
}
ARITHMETIC = {
    "+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv,
}


class PipelineError(Exception):
    pass


class Step:
    """A function from stream to stream; `a | b` feeds a's output to b."""

    def __init__(self, func: Callable[[Stream], Stream]):
        self.func = func

    def __call__(self, records: Stream) -> Stream:
        return self.func(records)

    def __or__(self, other: "Step") -> "Step":
        return Step(lambda records: other(self(records)))


class Context:
    """What steps may touch besides the records: other tables, and notes."""

    def __init__(self, tables: dict[str, list[Record]]):
        self.tables = tables
        self.notes: Counter[str] = Counter()

    def table(self, name: str) -> list[Record]:
        try:
            return self.tables[name]
        except KeyError:
            known = ", ".join(sorted(self.tables)) or "none"
            raise PipelineError(f"unknown table '{name}' (have: {known})") from None


def step(name: str):
    """Register a generator function taking (args, context, records)."""

    def decorate(func):
        @wraps(func)
        def build(args: str, context: Context) -> Step:
            return Step(partial(func, args.strip(), context))

        STEPS[name] = build
        return func

    return decorate


def field(record: Record, name: str) -> object:
    if name not in record:
        raise PipelineError(f"no field '{name}' (have: {', '.join(record)})")
    return record[name]


def convert(text: str) -> object:
    """Numbers become exact fractions, empty cells None, the rest stays text."""
    text = text.strip()
    if not text:
        return None
    try:
        return Fraction(text)
    except (ValueError, ZeroDivisionError):
        return text


def render(value: object) -> str:
    if value is None:
        return "-"
    if isinstance(value, Fraction):
        return str(value) if value.denominator == 1 else f"{float(value):.2f}"
    return str(value)


def sort_key(value: object) -> tuple:
    """Total order over mixed cells: missing, then numbers, then text."""
    if value is None:
        return (0,)
    return (1, value) if isinstance(value, Fraction) else (2, value)


def split_list(args: str, usage: str) -> list[str]:
    names = [part.strip() for part in args.split(",")]
    if not all(names):
        raise PipelineError(f"usage: {usage}")
    return names


def parse_count(args: str) -> int:
    if not args.isdecimal():
        raise PipelineError(f"expected a count, got '{args}'")
    return int(args)


@step("where")
def where(args: str, context: Context, records: Stream) -> Iterator[Record]:
    words = shlex.split(args)
    tests = []
    for is_and, group in groupby(words, key=lambda word: word == "and"):
        if is_and:
            continue
        match list(group):
            case [name, symbol, literal] if symbol in COMPARE:
                tests.append((name, COMPARE[symbol], symbol, convert(literal)))
            case other:
                raise PipelineError(f"bad condition '{' '.join(other)}'")

    def passes(record: Record) -> bool:
        for name, compare, symbol, literal in tests:
            value = field(record, name)
            if value is None and literal is not None:
                context.notes["records skipped for a missing value"] += 1
                return False
            if symbol[0] in "<>" and type(value) is not type(literal):
                raise PipelineError(f"cannot order {render(value)} against {render(literal)}")
            if not compare(value, literal):
                return False
        return True

    yield from filter(passes, records)


@step("derive")
def derive(args: str, context: Context, records: Stream) -> Iterator[Record]:
    match args.split():
        case [target, "=", left, symbol, right] if symbol in ARITHMETIC:
            combine = ARITHMETIC[symbol]
        case _:
            raise PipelineError("usage: derive NAME = A op B")

    def operand(record: Record, word: str) -> object:
        constant = convert(word)
        value = constant if isinstance(constant, Fraction) else field(record, word)
        if isinstance(value, str):
            raise PipelineError(f"'{value}' in {word} is not a number")
        return value

    for record in records:
        a, b = operand(record, left), operand(record, right)
        if a is None or b is None or (symbol == "/" and b == 0):
            context.notes[f"empty results in {target}"] += 1
            yield record | {target: None}
        else:
            yield record | {target: combine(a, b)}


@step("select")
def select(args: str, context: Context, records: Stream) -> Iterator[Record]:
    renames = {}
    for column in split_list(args, "select A, B as C"):
        match column.split():
            case [name] | [name, "as", _] as words:
                renames[words[-1]] = name
            case _:
                raise PipelineError(f"bad column '{column}'")
    for record in records:
        yield {new: field(record, old) for new, old in renames.items()}


@step("sort")
def sort(args: str, context: Context, records: Stream) -> Iterator[Record]:
    rows = list(records)
    # Stable sorts applied from the least significant key to the first.
    for name in reversed(split_list(args, "sort [-]A, B")):
        bare = name.removeprefix("-")
        rows.sort(key=lambda row: sort_key(field(row, bare)), reverse=name != bare)
    yield from rows


AGGREGATES: dict[str, Callable[[list], object]] = {
    "sum": sum,
    "avg": lambda values: sum(values) / len(values) if values else None,
    "min": lambda values: min(values, key=sort_key, default=None),
    "max": lambda values: max(values, key=sort_key, default=None),
}


@step("group")
def group(args: str, context: Context, records: Stream) -> Iterator[Record]:
    keys, colon, aggregates = args.partition(":")
    if not colon:
        raise PipelineError("usage: group KEYS: AGG FIELD, ...")
    names = split_list(keys, "group KEYS: AGG FIELD, ...")
    specs = []
    for spec in split_list(aggregates, "group KEYS: AGG FIELD, ..."):
        match spec.split():
            case ["count"]:
                specs.append(("count", None, lambda rows: Fraction(len(rows))))
            case [func, column] if func in AGGREGATES:
                specs.append((f"{func}_{column}", column, AGGREGATES[func]))
            case _:
                raise PipelineError(f"unknown aggregate '{spec}'")

    def key(record: Record) -> tuple:
        return tuple(sort_key(field(record, name)) for name in names)

    for _, members in groupby(sorted(records, key=key), key=key):
        rows = list(members)
        result = {name: rows[0][name] for name in names}
        for label, column, func in specs:
            values = rows if column is None else [
                value for row in rows if (value := field(row, column)) is not None
            ]
            if label.startswith(("sum_", "avg_")) and any(isinstance(v, str) for v in values):
                raise PipelineError(f"{label.replace('_', ' ', 1)}: field holds text")
            result[label] = func(values)
        yield result


@step("join")
def join(args: str, context: Context, records: Stream) -> Iterator[Record]:
    match args.split():
        case [other, "on", key]:
            pass
        case _:
            raise PipelineError("usage: join TABLE on FIELD")
    index: dict[object, list[Record]] = {}
    for row in context.table(other):
        index.setdefault(field(row, key), []).append(row)
    for record in records:
        matches = index.get(field(record, key), [])
        if not matches:
            context.notes[f"records without a match in {other}"] += 1
        # Fields already present on the left win over the joined ones.
        yield from (row | record for row in matches)


@step("distinct")
def distinct(args: str, context: Context, records: Stream) -> Iterator[Record]:
    names = split_list(args, "distinct A, B")
    seen = set()
    for record in records:
        key = tuple(field(record, name) for name in names)
        if key not in seen:
            seen.add(key)
            yield record


@step("head")
def head(args: str, context: Context, records: Stream) -> Iterator[Record]:
    yield from islice(records, parse_count(args))


@step("tee")
def tee(args: str, context: Context, records: Stream) -> Iterator[Record]:
    for record in records:
        context.notes[f"records at {args or 'tee'}"] += 1
        yield record


def build(lines: list[str], context: Context) -> Step:
    steps = []
    for line in lines:
        name, _, args = line.strip().removeprefix("|").strip().partition(" ")
        if name not in STEPS:
            raise PipelineError(f"unknown step '{name}'")
        steps.append(STEPS[name](args, context))
    return reduce(operator.or_, steps, Step(iter))


def read_table(name: str, lines: Iterable[str]) -> list[Record]:
    rows = csv.DictReader(io.StringIO("\n".join(lines)), restkey="?extra")
    table = []
    for row in rows:
        if "?extra" in row or None in row.values():
            print(f"table {name}: line {rows.line_num} has the wrong number of cells, ignored")
            continue
        table.append({key.strip(): convert(cell) for key, cell in row.items()})
    print(f"table {name}: {len(table)} records")
    return table


def print_records(records: list[Record]) -> None:
    if not records:
        print("  (no records)")
        return
    names = list(records[0])
    cells = [[render(record[name]) for name in names] for record in records]
    widths = [max(map(len, column)) for column in zip(names, *cells)]
    numeric = [any(isinstance(r[name], Fraction) for r in records) for name in names]
    for row in chain([names], [["-" * width for width in widths]], cells):
        padded = (
            cell.rjust(width) if right else cell.ljust(width)
            for cell, width, right in zip(row, widths, numeric)
        )
        print("  " + "  ".join(padded).rstrip())


def run(source: str, steps: list[str], tables: dict[str, list[Record]]) -> None:
    context = Context(tables)
    print(f"\nrun {source} " + " ".join(line.strip() for line in steps))
    try:
        pipeline = build(steps, context)
        print_records(list(pipeline(context.table(source))))
    except (PipelineError, ValueError) as error:
        print(f"  error: {error}")
        return
    for note, count in sorted(context.notes.items()):
        print(f"  note: {count} {note}")


def main() -> None:
    tables: dict[str, list[Record]] = {}
    lines = (line.rstrip() for line in sys.stdin)
    for line in lines:
        if not line or line.startswith("#"):
            continue
        block = list(takewhile(bool, lines))
        match line.split():
            case ["table", name]:
                tables[name] = read_table(name, block)
            case ["run", source]:
                run(source, block, tables)
            case _:
                print(f"\nerror: expected 'table NAME' or 'run TABLE', got '{line}'")


if __name__ == "__main__":
    main()
