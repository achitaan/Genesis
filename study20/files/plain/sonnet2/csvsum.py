#!/usr/bin/env python3
"""csvsum - group and summarise the rows of CSV files."""
import json
import math
import os
import re
import sys
from dataclasses import dataclass, field
from fractions import Fraction

NUMBER = re.compile(r"[+-]?[0-9]+(\.[0-9]+)?")
DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t", "pipe": "|"}
FORMATS = ("text", "csv", "json")
NUMERIC_CALCS = ("sum", "mean", "min", "max")
NUMERIC_COMPARE = {
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
}


class UsageError(Exception):
    pass


class DataError(Exception):
    """An error that ends the program with status 1; nothing has been written."""


@dataclass
class Condition:
    column: str
    operator: str
    value: str

    def holds(self, text):
        if self.operator == "=":
            return text == self.value
        if self.operator == "!=":
            return text != self.value
        if self.operator == "~":
            return self.value.casefold() in text.casefold()
        return (text != "" and
                NUMERIC_COMPARE[self.operator](Fraction(text), Fraction(self.value)))


@dataclass
class Calculation:
    label: str
    kind: str
    column: str = None

    def result(self, rows):
        """An int for the counts, a Fraction for numbers, None for no result."""
        if self.column is None:
            return len(rows)
        texts = [row[self.column] for row in rows if row[self.column] != ""]
        if self.kind == "count":
            return len(texts)
        if self.kind == "distinct":
            return len(set(texts))
        numbers = [Fraction(text) for text in texts]
        if self.kind == "sum":
            return sum(numbers, Fraction(0))
        if not numbers:
            return None
        if self.kind == "mean":
            return sum(numbers) / len(numbers)
        return min(numbers) if self.kind == "min" else max(numbers)


@dataclass
class Options:
    inputs: list = field(default_factory=list)
    by: list = field(default_factory=list)
    calcs: list = field(default_factory=list)
    conditions: list = field(default_factory=list)
    sorts: list = field(default_factory=list)       # (name, descending)
    any: bool = False
    total: bool = False
    skip_bad: bool = False
    append: bool = False
    top: int = None
    places: int = 2
    delimiter: str = ","
    source: str = None
    rejects: str = None
    format: str = "text"
    out: str = None

    @property
    def columns(self):
        return self.by + [calc.label for calc in self.calcs]


# ----------------------------------------------------------------- command line

def parse_condition(text):
    match = re.search(r"[!<>=~]", text)
    if not match or match.start() == 0:
        raise UsageError(f"wrong condition: {text}")
    column, rest = text[:match.start()], text[match.start():]
    for operator in ("!=", "<=", ">=", "=", "<", ">", "~"):
        if rest.startswith(operator):
            value = rest[len(operator):]
            if operator in NUMERIC_COMPARE and not NUMBER.fullmatch(value):
                raise UsageError(f"not a number in condition: {text}")
            return Condition(column, operator, value)
    raise UsageError(f"wrong condition: {text}")


def parse_calculation(text):
    label, equals, operation = text.partition("=")
    if not equals:
        label, operation = None, text
    elif not label:
        raise UsageError(f"empty label: {text}")
    kind, colon, column = operation.partition(":")
    if colon:
        valid = kind in ("count", "distinct", *NUMERIC_CALCS) and column != ""
    else:
        valid = kind == "count"
        column = None
    if not valid:
        raise UsageError(f"wrong calculation: {text}")
    return Calculation(label or operation.replace(":", "_", 1), kind, column)


def parse_sort(text):
    name, colon, direction = text.partition(":")
    if colon and direction not in ("asc", "desc"):
        raise UsageError(f"wrong direction: {text}")
    return name, direction == "desc"


def parse_whole(text):
    if not re.fullmatch(r"[0-9]+", text):
        raise UsageError(f"not a whole number: {text}")
    return int(text)


def parse_places(text):
    number = parse_whole(text)
    if number > 6:
        raise UsageError("--places is at most 6")
    return number


def one_of(choices):
    def check(text):
        if text not in choices:
            raise UsageError(f"{text!r} is not one of {', '.join(choices)}")
        return text
    return check


def parse_delimiter(text):
    return DELIMITERS[one_of(DELIMITERS)(text)]


FLAGS = {"--any": "any", "--total": "total", "--skip-bad": "skip_bad",
         "--append": "append"}
# option -> (attribute, converter)
REPEATABLE = {"--by": ("by", str), "--calc": ("calcs", parse_calculation),
              "--where": ("conditions", parse_condition),
              "--sort": ("sorts", parse_sort)}
SINGLE = {"--top": ("top", parse_whole), "--places": ("places", parse_places),
          "--delimiter": ("delimiter", parse_delimiter),
          "--source": ("source", str), "--rejects": ("rejects", str),
          "--format": ("format", one_of(FORMATS)), "--out": ("out", str)}


def parse_args(argv):
    options = Options()
    closed = False
    args = iter(argv)
    for arg in args:
        if not arg.startswith("-"):
            if closed:
                raise UsageError("the INPUTs must stand together")
            options.inputs.append(arg)
            continue
        closed = bool(options.inputs)
        if arg in FLAGS:
            setattr(options, FLAGS[arg], True)
            continue
        if arg not in REPEATABLE and arg not in SINGLE:
            raise UsageError(f"unknown option {arg}")
        value = next(args, None)
        if value is None or value.startswith("-"):
            raise UsageError(f"missing value for {arg}")
        if arg in REPEATABLE:
            attribute, convert = REPEATABLE[arg]
            getattr(options, attribute).append(convert(value))
        else:
            attribute, convert = SINGLE[arg]
            setattr(options, attribute, convert(value))
    check_options(options)
    return options


def check_options(options):
    if not options.inputs:
        raise UsageError("no INPUT given")
    if not options.calcs:
        options.calcs = [Calculation("count", "count")]
    if options.rejects is not None and not options.skip_bad:
        raise UsageError("--rejects needs --skip-bad")
    if options.append and (options.out is None or options.format != "csv"):
        raise UsageError("--append needs --out and --format csv")
    if options.total and not options.by:
        raise UsageError("--total needs --by")
    columns = options.columns
    if len(set(columns)) != len(columns):
        raise UsageError("two result columns have the same name")
    for name, _ in options.sorts:
        if name not in columns:
            raise UsageError(f"--sort {name}: no such result column")


# ------------------------------------------------------------------------ input

def walk_csv(folder):
    """The .csv files below folder, ordered by their path below it."""
    def fail(error):
        raise error

    found = []
    for directory, subfolders, names in os.walk(folder, onerror=fail):
        subfolders[:] = [s for s in subfolders if not s.startswith(".")]
        prefix = os.path.relpath(directory, folder)
        prefix = "" if prefix == "." else prefix + "/"
        found += [prefix + n for n in names
                  if n.endswith(".csv") and not n.startswith(".")
                  and os.path.isfile(os.path.join(directory, n))]
    return [f"{folder}/{relative}" for relative in sorted(found)]


def find_inputs(names):
    paths = []
    seen = set()
    for name in names:
        if os.path.isdir(name):
            found = walk_csv(name)
        elif os.path.isfile(name):
            found = [name]
        else:
            raise DataError(f"no such INPUT: {name}")
        for path in found:
            key = os.path.realpath(path)
            if key not in seen:
                seen.add(key)
                paths.append(path)
    return paths


def split_fields(line, delimiter):
    fields = []
    start = 0
    while True:
        if line.startswith('"', start):
            text = []
            position = start + 1
            while True:
                quote = line.find('"', position)
                if quote < 0:
                    text.append(line[position:])
                    end = len(line)
                    break
                text.append(line[position:quote])
                if line.startswith('""', quote):
                    text.append('"')
                    position = quote + 2
                else:
                    end = quote + 1
                    break
            fields.append("".join(text))
        else:
            end = line.find(delimiter, start)
            if end < 0:
                end = len(line)
            fields.append(line[start:end])
        if end >= len(line):
            return fields
        start = end + 1


def numeric_columns(options):
    """The columns that must hold numbers, in the order in which they are checked."""
    return ([c.column for c in options.conditions if c.operator in NUMERIC_COMPARE]
            + [c.column for c in options.calcs if c.kind in NUMERIC_CALCS])


def used_columns(options):
    return (options.by
            + [c.column for c in options.conditions]
            + [c.column for c in options.calcs if c.column is not None])


def read_rows(options):
    """Return (rows as dicts, lines of the rejects file)."""
    numeric = numeric_columns(options)
    rows = []
    rejects = []
    for path in find_inputs(options.inputs):
        with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
            lines = f.read().split("\n")
        if lines[-1] == "":
            lines.pop()
        if not lines or not lines[0]:
            raise DataError(f"{path}: no header")
        header = split_fields(lines[0], options.delimiter)
        if len(set(header)) != len(header):
            raise DataError(f"{path}: the header has a name twice")
        if options.source is not None and options.source in header:
            raise DataError(f"{path}: the header already has {options.source}")
        available = set(header)
        if options.source is not None:
            available.add(options.source)
        for column in used_columns(options):
            if column not in available:
                raise DataError(f"{path}: no column {column}")

        for number, line in enumerate(lines[1:], 2):
            if not line:
                continue
            fields = split_fields(line, options.delimiter)
            reason = None
            if len(fields) != len(header):
                reason = "fields"
            else:
                row = dict(zip(header, fields))
                if options.source is not None:
                    row[options.source] = path
                for column in numeric:
                    if row[column] != "" and not NUMBER.fullmatch(row[column]):
                        reason = f"number {column}"
                        break
            if reason is None:
                rows.append(row)
            elif options.skip_bad:
                rejects.append(f"{path}:{number}: {reason}\n")
            else:
                raise DataError(f"{path}:{number}: bad row ({reason})")
    return rows, rejects


# ----------------------------------------------------------------------- result

def build_table(rows, options):
    """The rows of the result, each a list in the order of options.columns."""
    if options.conditions:
        combine = any if options.any else all
        rows = [row for row in rows
                if combine(c.holds(row[c.column]) for c in options.conditions)]

    groups = {} if options.by else {(): []}
    for row in rows:
        key = tuple(row[column] for column in options.by)
        groups.setdefault(key, []).append(row)
    table = [[*key, *(calc.result(groups[key]) for calc in options.calcs)]
             for key in sorted(groups)]

    # Stable sorts, the least important first. Rows without a result go last.
    columns = options.columns
    for name, descending in reversed(options.sorts):
        index = columns.index(name)
        present = [row for row in table if row[index] is not None]
        missing = [row for row in table if row[index] is None]
        present.sort(key=lambda row: row[index], reverse=descending)
        table = present + missing

    if options.top is not None:
        table = table[:options.top]
    if options.total:
        first = ["TOTAL"] + [""] * (len(options.by) - 1)
        table.append(first + [calc.result(rows) for calc in options.calcs])
    return table


def format_number(value, places):
    """Round halves away from zero; counts stay whole numbers."""
    if isinstance(value, int):
        return str(value)
    scaled = math.floor(abs(value) * 10 ** places + Fraction(1, 2))
    sign = "-" if value < 0 and scaled else ""
    digits = str(scaled).rjust(places + 1, "0")
    if places:
        digits = digits[:-places] + "." + digits[-places:]
    return sign + digits


def printed_cells(table, options):
    """The table with every calculation as text; None stays None."""
    keys = len(options.by)
    return [row[:keys] + [None if value is None else format_number(value, options.places)
                          for value in row[keys:]]
            for row in table]


def render_text(columns, rows, keys):
    grid = [columns] + [["-" if cell is None else cell for cell in row] for row in rows]
    widths = [max(len(row[i]) for row in grid) for i in range(len(columns))]
    grid.insert(1, ["-" * width for width in widths])
    lines = []
    for row in grid:
        cells = [cell.ljust(width) if i < keys else cell.rjust(width)
                 for i, (cell, width) in enumerate(zip(row, widths))]
        lines.append("  ".join(cells).rstrip(" "))
    return lines


def csv_line(cells):
    result = []
    for cell in cells:
        text = "" if cell is None else cell
        if "," in text or '"' in text:
            text = '"' + text.replace('"', '""') + '"'
        result.append(text)
    return ",".join(result)


def json_string(text):
    return json.dumps(text, ensure_ascii=False)


def render_json(columns, rows, keys):
    if not rows:
        return ["[]"]
    objects = []
    for row in rows:
        members = []
        for i, (name, cell) in enumerate(zip(columns, row)):
            if i < keys:
                value = json_string(cell)
            else:
                value = "null" if cell is None else cell
            members.append(f"{json_string(name)}: {value}")
        objects.append("  {" + ", ".join(members) + "}")
    return ["[", *(o + "," for o in objects[:-1]), objects[-1], "]"]


def render(table, options):
    rows = printed_cells(table, options)
    keys = len(options.by)
    if options.format == "csv":
        return [csv_line(options.columns)] + [csv_line(row) for row in rows]
    if options.format == "json":
        return render_json(options.columns, rows, keys)
    return render_text(options.columns, rows, keys)


# ----------------------------------------------------------------------- output

def check_writable(path):
    if os.path.isdir(path):
        raise DataError(f"{path} is a folder")
    parent = os.path.dirname(path)
    while parent and not os.path.exists(parent):
        parent = os.path.dirname(parent)
    if parent and not os.path.isdir(parent):
        raise DataError(f"{parent} is a file")


def write_file(path, text, mode="w"):
    if os.path.dirname(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode, encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(text)


def prepare_output(lines, options):
    """Return (mode, text) for the --out file."""
    path = options.out
    check_writable(path)
    if options.append and os.path.exists(path) and os.path.getsize(path):
        with open(path, "rb") as f:
            old = f.read()
        header = lines[0].encode("utf-8", "surrogateescape")
        if old.split(b"\n")[0] != header:
            raise DataError(f"the first line of {path} is not the header of the result")
        text = "" if old.endswith(b"\n") else "\n"
        return "a", text + "".join(line + "\n" for line in lines[1:])
    return "w", "".join(line + "\n" for line in lines)


def run(options):
    rows, rejects = read_rows(options)
    table = build_table(rows, options)
    lines = render(table, options)

    # Check everything before the first write.
    if options.out is not None:
        mode, text = prepare_output(lines, options)
    if options.rejects is not None:
        check_writable(options.rejects)
        write_file(options.rejects, "".join(rejects))
    if options.out is None:
        for line in lines:
            print(line)
    else:
        write_file(options.out, text, mode)
        print(f"{len(table)} rows to {options.out}")


def main(argv):
    try:
        run(parse_args(argv))
    except UsageError as e:
        print(f"csvsum: {e}", file=sys.stderr)
        return 2
    except (DataError, OSError) as e:
        print(f"csvsum: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.exit(main(sys.argv[1:]))
