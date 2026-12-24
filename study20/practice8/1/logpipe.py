"""Query web access logs with small pipelines.

The input has two sections separated by a line of dashes. The first holds
log records: ``TIME METHOD PATH STATUS MILLISECONDS``. The second holds one
query per line, made of stages joined with '|', for example::

    where status >= 500 | group path count | sort -count | take 3

Every stage is a function from an iterator of rows (dicts) to an iterator of
rows, so a query is just the composition of its stages.
"""

import operator
import sys
from collections import deque
from functools import reduce
from itertools import islice

SEPARATOR = "---"
FIELDS = ("time", "method", "path", "status", "ms")
INTEGER_FIELDS = {"status", "ms"}

COMPARISONS = {
    "==": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "has": operator.contains,
}


class QueryError(Exception):
    """The query text is wrong or does not fit the data."""


def parse_clock(text):
    """Convert HH:MM:SS to seconds since midnight."""
    hours, minutes, seconds = (int(part) for part in text.split(":"))
    if not (0 <= hours < 24 and 0 <= minutes < 60 and 0 <= seconds < 60):
        raise ValueError(f"time out of range: {text}")
    return hours * 3600 + minutes * 60 + seconds


def read_records(lines, report):
    """Yield a row for each good line; pass complaints to report."""
    for number, line in enumerate(lines, start=1):
        parts = line.split()
        if not parts:
            continue
        if len(parts) != len(FIELDS):
            report(f"line {number}: expected {len(FIELDS)} fields, got {len(parts)}")
            continue
        row = dict(zip(FIELDS, parts))
        try:
            parse_clock(row["time"])
            for field in INTEGER_FIELDS:
                row[field] = int(row[field])
        except ValueError:
            report(f"line {number}: malformed record")
            continue
        yield row


def getter(field):
    """Return a function that fetches field from a row, or complains."""

    def get(row):
        try:
            return row[field]
        except KeyError:
            raise QueryError(f"no field {field!r} at this point") from None

    return get


def literal(text):
    try:
        return int(text)
    except ValueError:
        return text


# Stage factories: each takes the words after the stage name and returns a
# function from rows to rows.


def where(args):
    if len(args) != 3 or args[1] not in COMPARISONS:
        raise QueryError("usage: where FIELD OP VALUE")
    field, symbol, text = args
    get = getter(field)
    compare = COMPARISONS[symbol]
    wanted = text if symbol == "has" else literal(text)

    def matches(row):
        try:
            return compare(get(row), wanted)
        except TypeError:
            raise QueryError(f"cannot apply {symbol} to {field}") from None

    def stage(rows):
        return (row for row in rows if matches(row))

    return stage


def select(args):
    if not args:
        raise QueryError("usage: select FIELD...")
    getters = [(name, getter(name)) for name in args]

    def stage(rows):
        for row in rows:
            yield {name: get(row) for name, get in getters}

    return stage


def take(args):
    if len(args) != 1 or not args[0].isdigit():
        raise QueryError("usage: take COUNT")
    count = int(args[0])
    return lambda rows: islice(rows, count)


def sort(args):
    if len(args) != 1:
        raise QueryError("usage: sort [-]FIELD")
    descending = args[0].startswith("-")
    get = getter(args[0].lstrip("-"))

    def stage(rows):
        # Defer the sort until the first row is requested.
        yield from sorted(rows, key=get, reverse=descending)

    return stage


def counter():
    total = 0

    def add(_row=None):
        nonlocal total
        total += 1
        return total

    return add


def summer(field):
    get = getter(field)
    total = 0

    def add(row):
        nonlocal total
        total += get(row)
        return total

    return add


def averager(field):
    add_value = summer(field)
    add_one = counter()
    return lambda row: round(add_value(row) / add_one(), 1)


def highest(field):
    get = getter(field)
    best = None

    def add(row):
        nonlocal best
        value = get(row)
        if best is None or value > best:
            best = value
        return best

    return add


# Each accumulator takes a row and returns the running result.
ACCUMULATORS = {"sum": summer, "avg": averager, "max": highest}


def accumulator_factory(spec):
    """Turn 'count' or 'avg:ms' into a zero-argument accumulator maker."""
    name, _, field = spec.partition(":")
    if name == "count" and not field:
        return counter
    if name not in ACCUMULATORS or field not in INTEGER_FIELDS:
        raise QueryError(f"bad aggregate {spec!r}")
    return lambda: ACCUMULATORS[name](field)


def group(args):
    if len(args) < 2:
        raise QueryError("usage: group FIELD AGGREGATE...")
    key_name, *specs = args
    get_key = getter(key_name)
    factories = {spec.replace(":", "_"): accumulator_factory(spec) for spec in specs}

    def stage(rows):
        running = {}
        results = {}
        for row in rows:
            key = get_key(row)
            if key not in running:
                running[key] = {name: make() for name, make in factories.items()}
            results[key] = {name: add(row) for name, add in running[key].items()}
        for key, values in results.items():
            yield {key_name: key, **values}

    return stage


def moving(args):
    """Add the average of FIELD over the last SIZE rows."""
    if len(args) != 2 or not args[1].isdigit() or int(args[1]) == 0:
        raise QueryError("usage: moving FIELD SIZE")
    field, size = args[0], int(args[1])
    get = getter(field)

    def stage(rows):
        window = deque(maxlen=size)
        for row in rows:
            window.append(get(row))
            try:
                average = sum(window) / len(window)
            except TypeError:
                raise QueryError(f"{field} is not numeric") from None
            yield {**row, f"{field}_avg": round(average, 1)}

    return stage


def gaps(args):
    """Add the number of seconds since the previous row."""
    if args:
        raise QueryError("gaps takes no arguments")
    get = getter("time")

    def stage(rows):
        previous = None
        for row in rows:
            now = parse_clock(get(row))
            yield {**row, "gap": 0 if previous is None else now - previous}
            previous = now

    return stage


STAGES = {
    stage.__name__: stage
    for stage in (where, select, take, sort, group, moving, gaps)
}


def compile_query(text):
    """Return a function from rows to rows for the whole query."""
    stages = []
    for part in text.split("|"):
        words = part.split()
        if not words:
            raise QueryError("empty stage")
        name, *args = words
        if name not in STAGES:
            raise QueryError(f"unknown stage {name!r}")
        stages.append(STAGES[name](args))
    return lambda rows: reduce(lambda flow, stage: stage(flow), stages, iter(rows))


def format_row(row):
    return "  " + " ".join(f"{name}={value}" for name, value in row.items())


def split_sections(lines):
    remaining = iter(lines)
    records = list(iter(lambda: next(remaining, SEPARATOR).strip(), SEPARATOR))
    return records, [line.strip() for line in remaining if line.strip()]


def main():
    record_lines, queries = split_sections(sys.stdin.read().splitlines())
    problems = []
    rows = list(read_records(record_lines, problems.append))
    print(f"{len(rows)} records read, {len(problems)} rejected")
    for problem in problems:
        print(f"  {problem}")
    if not queries:
        print("no queries")
    for query in queries:
        print(f"> {query}")
        try:
            output = list(compile_query(query)(rows))
        except QueryError as error:
            print(f"  error: {error}")
            continue
        for row in output:
            print(format_row(row))
        if not output:
            print("  (no rows)")


if __name__ == "__main__":
    main()
