"""Summarise CSV sales records as filtered pivot tables.

The input holds query lines, then a blank line, then a CSV table with a header.

    where COLUMN OP VALUE
    derive NAME = COLUMN * COLUMN      (also + - /)
    pivot ROWFIELD by COLFIELD sum|count|avg|min|max VALUE
    group FIELD[,FIELD] sum|count|avg|min|max VALUE
    top N FIELD VALUE
"""
import csv
import io
import operator
import sys
from itertools import groupby
from operator import itemgetter

COMPARE = {
    "==": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "has": lambda a, b: str(b).lower() in str(a).lower(),
}
ARITHMETIC = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}
AGGREGATES = {
    "sum": sum,
    "count": len,
    "avg": lambda values: sum(values) / len(values),
    "min": min,
    "max": max,
}


class QueryError(Exception):
    pass


def convert(text):
    """Numbers become int or float; everything else stays a stripped string."""
    text = text.strip()
    for kind in (int, float):
        try:
            number = kind(text)
        except ValueError:
            continue
        if number - number == 0:  # rejects inf and nan
            return number
    return text


def load_table(text):
    reader = csv.reader(io.StringIO(text), skipinitialspace=True)
    header = [h.strip() for h in next(reader, [])]
    if not header or len(set(header)) != len(header):
        raise QueryError("table needs a header with distinct column names")
    rows, rejected = [], []
    for record in reader:
        if not record:
            continue
        if len(record) != len(header):
            rejected.append((reader.line_num, f"{len(record)} fields, expected {len(header)}"))
        elif any(not cell.strip() for cell in record):
            rejected.append((reader.line_num, "empty field"))
        else:
            rows.append(dict(zip(header, map(convert, record))))
    return header, rows, rejected


def require(columns, *names):
    for name in names:
        if name not in columns:
            raise QueryError(f"no column '{name}'")


def numbers(rows, field):
    values = [row[field] for row in rows]
    for value in values:
        if isinstance(value, str):
            raise QueryError(f"'{field}' holds text such as '{value}'")
    return values


def aggregate(rows, how, field):
    if how not in AGGREGATES:
        raise QueryError(f"unknown aggregate '{how}'")
    if how == "count":
        return len(rows)
    return AGGREGATES[how](numbers(rows, field))


def show(value):
    match value:
        case None:
            return "-"
        case float() if value.is_integer():
            return f"{int(value):,}"
        case float():
            return f"{value:,.2f}"
        case int():
            return f"{value:,}"
        case _:
            return str(value)


def draw(header, body, footer=None, left=1):
    """Print a boxed table; the first `left` columns are left aligned."""
    cells = [[show(v) for v in line] for line in [header, *body, *([footer] if footer else [])]]
    widths = [max(len(line[i]) for line in cells) for i in range(len(header))]
    rule = "+" + "+".join("-" * (w + 2) for w in widths) + "+"

    def row(line):
        parts = (c.ljust(w) if i < left else c.rjust(w) for i, (c, w) in enumerate(zip(line, widths)))
        return "| " + " | ".join(parts) + " |"

    print(rule)
    print(row(cells[0]))
    print(rule)
    for line in cells[1:len(body) + 1]:
        print(row(line))
    if footer:
        print(rule)
        print(row(cells[-1]))
    print(rule)


def sort_key(value):
    return (isinstance(value, str), value)


def run_where(columns, rows, args):
    if len(args) < 3 or args[1] not in COMPARE:
        raise QueryError("usage: where COLUMN OP VALUE")
    column, symbol = args[0], args[1]
    require(columns, column)
    wanted = convert(" ".join(args[2:]))
    test = COMPARE[symbol]
    try:
        kept = [r for r in rows if test(r[column], wanted)]
    except TypeError:
        raise QueryError(f"cannot compare {column} with {wanted!r}") from None
    print(f"{len(kept)} of {len(rows)} rows match")
    return kept


def run_derive(columns, rows, args):
    match args:
        case [name, "=", first, symbol, second] if symbol in ARITHMETIC:
            require(columns, first, second)
            if name in columns:
                raise QueryError(f"column '{name}' already exists")
        case _:
            raise QueryError("usage: derive NAME = A op B")
    numbers(rows, first)
    numbers(rows, second)
    try:
        computed = [ARITHMETIC[symbol](r[first], r[second]) for r in rows]
    except ZeroDivisionError:
        raise QueryError(f"division by zero computing {name}") from None
    for record, value in zip(rows, computed):
        record[name] = round(value, 2)
    columns.append(name)
    return rows


def run_pivot(columns, rows, args):
    match args:
        case [down, "by", across, how, field]:
            require(columns, down, across, field)
        case _:
            raise QueryError("usage: pivot ROW by COLUMN AGG VALUE")
    headings = sorted({r[across] for r in rows}, key=sort_key)
    labels = sorted({r[down] for r in rows}, key=sort_key)
    body = []
    for label in labels:
        mine = [r for r in rows if r[down] == label]
        line = [label]
        for heading in headings:
            cell = [r for r in mine if r[across] == heading]
            line.append(aggregate(cell, how, field) if cell else None)
        line.append(aggregate(mine, how, field))
        body.append(line)
    if not body:
        print("(no rows)")
        return rows
    footer = ["all"]
    footer += [aggregate([r for r in rows if r[across] == h], how, field) for h in headings]
    footer.append(aggregate(rows, how, field))
    draw([f"{down} \\ {across}", *headings, how], body, footer)
    return rows


def run_group(columns, rows, args):
    if len(args) != 3:
        raise QueryError("usage: group FIELDS AGG VALUE")
    fields, how, field = args[0].split(","), args[1], args[2]
    require(columns, *fields, field)
    key = itemgetter(*fields)

    def ordering(record):
        return tuple(sort_key(record[f]) for f in fields)

    body = []
    for names, members in groupby(sorted(rows, key=ordering), key=key):
        members = list(members)
        names = names if len(fields) > 1 else (names,)
        body.append([*names, len(members), aggregate(members, how, field)])
    draw([*fields, "rows", f"{how}({field})"], body, left=len(fields))
    return rows


def run_top(columns, rows, args):
    if len(args) != 3 or not args[0].isdigit():
        raise QueryError("usage: top N FIELD VALUE")
    limit, field, value = int(args[0]), args[1], args[2]
    require(columns, field, value)
    totals = {}
    for record, amount in zip(rows, numbers(rows, value)):
        totals[record[field]] = totals.get(record[field], 0) + amount
    ranked = sorted(totals.items(), key=lambda p: (-p[1], sort_key(p[0])))
    overall = sum(totals.values())
    body = [[name, total, f"{total / overall:.1%}" if overall else "-"]
            for name, total in ranked[:limit]]
    draw([field, value, "share"], body)
    return rows


COMMANDS = {
    "where": run_where,
    "derive": run_derive,
    "pivot": run_pivot,
    "group": run_group,
    "top": run_top,
}


def main():
    queries, _, table = sys.stdin.read().partition("\n\n")
    try:
        columns, rows, rejected = load_table(table)
    except (QueryError, csv.Error) as error:
        sys.exit(f"error: {error}")
    print(f"loaded {len(rows)} rows, {len(columns)} columns")
    selected = rows
    for line in queries.splitlines():
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        print(f"\n> {' '.join(words)}")
        if words == ["reset"]:
            selected = rows
            print(f"{len(rows)} rows selected")
            continue
        command = COMMANDS.get(words[0])
        try:
            if command is None:
                raise QueryError(f"unknown command '{words[0]}'")
            selected = command(columns, selected, words[1:])
        except QueryError as error:
            print(f"error: {error}")
    for number, reason in rejected:
        print(f"skipped table line {number}: {reason}")


if __name__ == "__main__":
    main()
