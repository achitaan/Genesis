"""Render ASCII tables and charts from inline data blocks.

    data NAME                   CSV block with a header row, closed by "end"
    table NAME [sort=COL] [desc=yes] [style=plain|grid|markdown]
    bar NAME LABELCOL VALUECOL [width=N]
    hist NAME COL [bins=N]
    scatter NAME XCOL YCOL [width=N] [height=N]
    spark NAME COL
    summary NAME
    title TEXT ...
"""
import csv
import math
import shlex
import sys
from collections import namedtuple
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from functools import singledispatch
from itertools import accumulate, repeat
from statistics import fmean, median
from string import Template

Dataset = namedtuple("Dataset", "header rows")
MESSAGE = Template("line $line: $problem")
STYLES = {
    #            horizontal, vertical, corner
    "plain": ("-", " ", " "),
    "grid": ("-", "|", "+"),
    "markdown": ("-", "|", "|"),
}


class ChartError(Exception):
    pass


@singledispatch
def render_cell(value):
    return str(value)


@render_cell.register
def _(value: Decimal):
    return f"{value:,f}"


@render_cell.register
def _(value: type(None)):
    return "-"


def convert(text):
    """Turn a CSV field into None, a finite Decimal, or leave it as text."""
    text = text.strip()
    if not text:
        return None
    try:
        number = Decimal(text)
    except InvalidOperation:
        return text
    return number if number.is_finite() and abs(number.adjusted()) < 15 else text


def load(lines):
    records = list(csv.reader(lines, skipinitialspace=True))
    if not records:
        raise ChartError("data block is empty")
    header, *body = records
    if len(set(header)) != len(header):
        raise ChartError("duplicate column names")
    rows = []
    for number, record in enumerate(body, 1):
        if len(record) != len(header):
            raise ChartError(f"row {number} has {len(record)} fields, "
                             f"expected {len(header)}")
        rows.append([convert(field) for field in record])
    return Dataset(header, rows)


def column(data, name):
    try:
        index = data.header.index(name)
    except ValueError:
        raise ChartError(f"no column {name!r}") from None
    return [row[index] for row in data.rows]


def numbers(data, name):
    values = column(data, name)
    if any(isinstance(v, str) for v in values):
        raise ChartError(f"column {name!r} is not numeric")
    present = [float(v) for v in values if v is not None]
    if not present:
        raise ChartError(f"column {name!r} has no values")
    return present


def bounded(options, key, default, low, high):
    raw = options.pop(key, str(default))
    if not raw.isdecimal() or not low <= int(raw) <= high:
        raise ChartError(f"{key} must be between {low} and {high}")
    return int(raw)


@contextmanager
def consuming(options):
    """Complain about any option the chart did not use."""
    yield options
    if options:
        raise ChartError(f"unknown option(s): {', '.join(sorted(options))}")


def sort_key(value):
    # Blanks last, numbers before text.
    match value:
        case None:
            return (2, 0, "")
        case Decimal():
            return (0, value, "")
        case _:
            return (1, 0, value.casefold())


def table(data, *, options):
    with consuming(options):
        style = options.pop("style", "grid")
        sort = options.pop("sort", None)
        descending = options.pop("desc", "no") == "yes"
    if style not in STYLES:
        raise ChartError(f"unknown style {style!r}")
    rows = data.rows
    if sort is not None:
        column(data, sort)
        position = data.header.index(sort)
        rows = sorted(rows, key=lambda r: sort_key(r[position]), reverse=descending)
    cells = [[render_cell(v) for v in row] for row in rows]
    widths = [max(len(c) for c in col) for col in zip(data.header, *cells)]
    numeric = [all(isinstance(r[i], (Decimal, type(None))) for r in data.rows)
               for i in range(len(data.header))]
    line, bar, corner = STYLES[style]
    rule = corner + corner.join(line * (w + 2) for w in widths) + corner

    def format_row(values):
        padded = (f" {v:{'>' if right else '<'}{w}} "
                  for v, w, right in zip(values, widths, numeric))
        return f"{bar}{bar.join(padded)}{bar}".rstrip()

    if style == "markdown":
        rule = "|" + "|".join(
            "-" * (w + 1) + (":" if right else "-")
            for w, right in zip(widths, numeric)) + "|"
        return [format_row(data.header), rule, *map(format_row, cells)]
    return [rule, format_row(data.header), rule, *map(format_row, cells), rule]


def bar_chart(data, label_column, value_column, *, options):
    with consuming(options):
        width = bounded(options, "width", 40, 10, 100)
    labels = [render_cell(v) for v in column(data, label_column)]
    numbers(data, value_column)
    values = [float(v or 0) for v in column(data, value_column)]
    if min(values) < 0:
        raise ChartError("bar charts need non-negative values")
    scale = width / (max(values) or 1)
    margin = max(map(len, labels))
    for label, value in zip(labels, values):
        whole, part = divmod(round(value * scale * 2), 2)
        yield f"{label:>{margin}} | {'=' * whole}{'-' * part} {value:g}"


def histogram(data, name, *, options):
    with consuming(options):
        bins = bounded(options, "bins", 8, 1, 40)
    values = numbers(data, name)
    low, high = min(values), max(values)
    step = (high - low) / bins or 1.0
    counts = [0] * bins
    for v in values:
        counts[min(int((v - low) / step), bins - 1)] += 1
    peak = max(counts)
    edges = accumulate(repeat(step, bins - 1), initial=low)
    for index, (edge, count) in enumerate(zip(edges, counts)):
        closing = "]" if index == bins - 1 else ")"
        stars = "*" * math.ceil(count * 30 / peak)
        yield f"[{edge:9.2f}, {edge + step:9.2f}{closing} {count:>3} {stars}"


def scatter(data, x_name, y_name, *, options):
    with consuming(options):
        width = bounded(options, "width", 50, 10, 100)
        height = bounded(options, "height", 12, 4, 40)
    numbers(data, x_name), numbers(data, y_name)
    points = [(float(x), float(y))
              for x, y in zip(column(data, x_name), column(data, y_name))
              if x is not None and y is not None]
    if not points:
        raise ChartError("no complete points")
    xs, ys = zip(*points)
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)

    def scale(v, low, high, size):
        return round((v - low) / (high - low) * (size - 1)) if high > low else 0

    grid = [[0] * width for _ in range(height)]
    for x, y in points:
        grid[height - 1 - scale(y, y0, y1, height)][scale(x, x0, x1, width)] += 1
    for index, row in enumerate(grid):
        label = {0: f"{y1:g}", height - 1: f"{y0:g}"}.get(index, "")
        marks = "".join(" " if n == 0 else "o" if n == 1 else "@" for n in row)
        yield f"{label:>9} |{marks}".rstrip()
    yield " " * 10 + "+" + "-" * width
    yield " " * 11 + f"{x0:g}".ljust(width - len(f"{x1:g}")) + f"{x1:g}"


def sparkline(data, name, *, options):
    with consuming(options):
        pass
    values = numbers(data, name)
    levels = "_.-~=+*#"
    low, span = min(values), max(values) - min(values)
    picks = (int((v - low) / span * (len(levels) - 1)) if span else 0 for v in values)
    yield f"{name}: {''.join(levels[i] for i in picks)}  ({low:g}..{max(values):g})"


def summary(data, *, options):
    with consuming(options):
        pass
    yield f"{len(data.rows)} rows, {len(data.header)} columns"
    for name in data.header:
        values = column(data, name)
        blank = values.count(None)
        if all(isinstance(v, Decimal) for v in values if v is not None) and blank < len(values):
            found = numbers(data, name)
            yield (f"  {name}: min {min(found):g}, median {median(found):g}, "
                   f"mean {fmean(found):.2f}, max {max(found):g}, blank {blank}")
        else:
            distinct = dict.fromkeys(v for v in values if v is not None)
            yield f"  {name}: {len(distinct)} distinct, blank {blank}"


# command name -> (renderer, number of positional arguments after the dataset)
CHARTS = {
    "table": (table, 0),
    "bar": (bar_chart, 2),
    "hist": (histogram, 1),
    "scatter": (scatter, 2),
    "spark": (sparkline, 1),
    "summary": (summary, 0),
}


def dispatch(words, datasets):
    command, *rest = words
    if command == "title":
        heading = " ".join(rest)
        return ["", heading.upper(), "=" * len(heading)]
    if command not in CHARTS:
        raise ChartError(f"unknown command {command!r}")
    renderer, arity = CHARTS[command]
    positional = [w for w in rest if "=" not in w]
    options = dict(w.split("=", 1) for w in rest if "=" in w)
    if len(positional) != arity + 1:
        raise ChartError(f"{command} takes {arity + 1} argument(s)")
    name, *columns = positional
    if name not in datasets:
        raise ChartError(f"no dataset {name!r}")
    if not datasets[name].rows:
        raise ChartError(f"dataset {name!r} has no rows")
    return list(renderer(datasets[name], *columns, options=options))


def main():
    datasets = {}
    stream = enumerate(sys.stdin.read().splitlines(), 1)
    for number, line in stream:
        try:
            words = shlex.split(line, comments=True)
            if not words:
                continue
            if words[0] != "data":
                print(*dispatch(words, datasets), sep="\n")
                continue
            block = []
            for _, row in stream:
                if row.strip() == "end":
                    break
                block.append(row)
            else:
                raise ChartError("data block is missing 'end'")
            if len(words) != 2:
                raise ChartError("usage: data NAME")
            datasets[words[1]] = load(block)
        except (ChartError, ValueError, csv.Error) as problem:
            print(MESSAGE.substitute(line=number, problem=problem))


if __name__ == "__main__":
    main()
