#!/usr/bin/env python3
"""csvsum - group and summarise the rows of CSV files.

The command line becomes a Query. Every INPUT is read into groups of
calculators, the groups become a sorted table of exact values, and the table
is formatted as text, csv or json. Files are written only after everything
that can fail has been checked.
"""

import decimal
import operator
import os
import re
import sys
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

EXIT_OK, EXIT_ERROR, EXIT_USAGE = 0, 1, 2

DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t", "pipe": "|"}
MAX_PLACES = 6
TOTAL_LABEL = "TOTAL"

NUMBER = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?")
# More digits than any sum here needs, so that decimal additions are exact.
EXACT_PRECISION = 1_000_000


class UsageError(Exception):
    """The command line is wrong."""


class CsvsumError(Exception):
    """The input cannot be summarised; nothing has been written."""


# === Calculations ===
# A calculator gets the values of one column for the rows of one group, by
# add(), and gives the exact result, or None for no result.

class CountRows:
    def __init__(self):
        self.count = 0

    def add(self, _value):
        self.count += 1

    def result(self):
        return self.count


class CountFilled(CountRows):
    def add(self, value):
        if value:
            self.count += 1


class Distinct:
    def __init__(self):
        self.values = set()

    def add(self, value):
        if value:
            self.values.add(value)

    def result(self):
        return len(self.values)


class Sum:
    def __init__(self):
        self.total = Decimal(0)
        self.count = 0

    def add(self, value):
        if value:
            self.total += Decimal(value)
            self.count += 1

    def result(self):
        return Fraction(self.total)


class Mean(Sum):
    def result(self):
        return Fraction(self.total) / self.count if self.count else None


class Extreme:
    """Base of Min and Max."""
    choose = None

    def __init__(self):
        self.best = None

    def add(self, value):
        if value:
            number = Decimal(value)
            self.best = number if self.best is None else self.choose(self.best, number)

    def result(self):
        return None if self.best is None else Fraction(self.best)


class Min(Extreme):
    choose = staticmethod(min)


class Max(Extreme):
    choose = staticmethod(max)


TEXT_CALCULATORS = {"count": CountFilled, "distinct": Distinct}
NUMERIC_CALCULATORS = {"sum": Sum, "mean": Mean, "min": Min, "max": Max}


@dataclass
class Calculation:
    label: str
    calculator: type
    column: str = None  # None: the calculator needs no column

    @property
    def is_numeric(self):
        return self.calculator in NUMERIC_CALCULATORS.values()


def parse_calculation(argument):
    label, equals, operation = argument.partition("=")
    if not equals:
        operation = argument
        label = argument.replace(":", "_", 1)
    if not label:
        raise UsageError(f"empty LABEL in --calc {argument}")
    if operation == "count":
        return Calculation(label, CountRows)
    name, _, column = operation.partition(":")
    calculator = TEXT_CALCULATORS.get(name) or NUMERIC_CALCULATORS.get(name)
    if calculator is None or not column:
        raise UsageError(f"wrong calculation {argument}")
    return Calculation(label, calculator, column)


# === Conditions ===

CONDITION = re.compile(r"([^!<>=~]+)(!=|<=|>=|=|<|>|~)(.*)", re.DOTALL)
NUMERIC_COMPARISONS = {"<": operator.lt, "<=": operator.le,
                       ">": operator.gt, ">=": operator.ge}


@dataclass
class Condition:
    column: str
    is_numeric: bool
    holds: object  # function: field -> bool


def parse_condition(argument):
    match = CONDITION.fullmatch(argument)
    if not match:
        raise UsageError(f"wrong condition {argument}")
    column, symbol, value = match.groups()
    if symbol not in NUMERIC_COMPARISONS:
        return Condition(column, False, text_test(symbol, value))
    if not NUMBER.fullmatch(value):
        raise UsageError(f"{symbol} needs a number in {argument}")
    return Condition(column, True, numeric_test(symbol, value))


def text_test(symbol, value):
    if symbol == "=":
        return lambda field: field == value
    if symbol == "!=":
        return lambda field: field != value
    lowered = value.lower()
    return lambda field: lowered in field.lower()


def numeric_test(symbol, value):
    compare = NUMERIC_COMPARISONS[symbol]
    limit = Decimal(value)
    return lambda field: field != "" and compare(Decimal(field), limit)


# === Command line ===

FLAG, VALUE, REPEATED = "flag", "value", "repeated"

OPTIONS = {
    "--by": REPEATED,
    "--calc": REPEATED,
    "--where": REPEATED,
    "--any": FLAG,
    "--sort": REPEATED,
    "--top": VALUE,
    "--total": FLAG,
    "--places": VALUE,
    "--delimiter": VALUE,
    "--source": VALUE,
    "--skip-bad": FLAG,
    "--rejects": VALUE,
    "--format": VALUE,
    "--out": VALUE,
    "--append": FLAG,
}


@dataclass
class SortKey:
    column: int  # index in the result
    descending: bool


@dataclass
class Query:
    inputs: list
    by: list
    calculations: list
    conditions: list
    any_condition: bool
    sort_keys: list
    top: int  # None: all rows
    total: bool
    places: int
    delimiter: str
    source: str  # None: no column for the path
    skip_bad: bool
    rejects: str
    format: str
    out: str
    append: bool

    @property
    def column_names(self):
        return self.by + [calculation.label for calculation in self.calculations]

    def used_columns(self):
        """Return the columns that every file must have."""
        users = self.conditions + self.calculations
        return self.by + [user.column for user in users if user.column is not None]

    def numeric_columns(self):
        """Return the columns that must hold numbers, in the order of checking."""
        users = self.conditions + self.calculations
        return list(dict.fromkeys(user.column for user in users if user.is_numeric))

    def picks(self, tests):
        """Combine the results of the conditions."""
        if self.any_condition and self.conditions:
            return any(tests)
        return all(tests)


def read_arguments(args):
    """Return the option values and the INPUTs, which must stand together."""
    values = {name: [] if kind == REPEATED else None for name, kind in OPTIONS.items()}
    inputs = []
    inputs_end = None
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if not arg.startswith("-"):
            if inputs and index != inputs_end + 1:
                raise UsageError(f"INPUT {arg} is apart from the others")
            inputs.append(arg)
            inputs_end = index
            continue
        kind = OPTIONS.get(arg)
        if kind is None:
            raise UsageError(f"unknown option {arg}")
        if kind == FLAG:
            values[arg] = True
            continue
        if index == len(args) or args[index].startswith("-"):
            raise UsageError(f"{arg} needs a value")
        if kind == REPEATED:
            values[arg].append(args[index])
        else:
            values[arg] = args[index]
        index += 1
    return values, inputs


def parse_query(args):
    options, inputs = read_arguments(args)
    if not inputs:
        raise UsageError("no INPUT given")
    query = Query(
        inputs=inputs,
        by=options["--by"],
        calculations=[parse_calculation(text) for text in options["--calc"] or ["count"]],
        conditions=[parse_condition(text) for text in options["--where"]],
        any_condition=bool(options["--any"]),
        sort_keys=[],
        top=parse_whole_number("--top", options["--top"], None),
        total=bool(options["--total"]),
        places=parse_whole_number("--places", options["--places"], 2),
        delimiter=DELIMITERS[
            parse_choice("--delimiter", options["--delimiter"], DELIMITERS, "comma")],
        source=options["--source"],
        skip_bad=bool(options["--skip-bad"]),
        rejects=options["--rejects"],
        format=parse_choice("--format", options["--format"], FORMATTERS, "text"),
        out=options["--out"],
        append=bool(options["--append"]),
    )
    names = query.column_names
    if len(set(names)) < len(names):
        raise UsageError("two result columns have the same name")
    query.sort_keys = [parse_sort_key(text, names) for text in options["--sort"]]
    if query.places > MAX_PLACES:
        raise UsageError(f"--places is at most {MAX_PLACES}")
    if query.total and not query.by:
        raise UsageError("--total needs --by")
    if query.rejects is not None and not query.skip_bad:
        raise UsageError("--rejects needs --skip-bad")
    if query.append and (query.out is None or query.format != "csv"):
        raise UsageError("--append needs --out and --format csv")
    return query


def parse_whole_number(option, text, default):
    if text is None:
        return default
    if not re.fullmatch("[0-9]+", text):
        raise UsageError(f"{option} needs a whole number, not {text}")
    return int(text)


def parse_choice(option, text, choices, default):
    if text is None:
        return default
    if text not in choices:
        raise UsageError(f"{option} is one of {', '.join(choices)}, not {text}")
    return text


def parse_sort_key(argument, names):
    name, colon, direction = argument.partition(":")
    if colon and direction not in ("asc", "desc"):
        raise UsageError(f"unknown direction in --sort {argument}")
    if name not in names:
        raise UsageError(f"--sort {name} is not a column of the result")
    return SortKey(names.index(name), direction == "desc")


# === Reading ===

QUOTED_FIELD = re.compile(r'"([^"]*(?:""[^"]*)*)"')


def split_line(line, delimiter):
    """Split a line of a CSV file into its fields."""
    if '"' not in line:
        return line.split(delimiter)
    fields = []
    start = 0
    while True:
        quoted = QUOTED_FIELD.match(line, start)
        if quoted:
            fields.append(quoted[1].replace('""', '"'))
            end = quoted.end()
        else:
            end = line.find(delimiter, start)
            if end < 0:
                end = len(line)
            fields.append(line[start:end])
        if end >= len(line):
            return fields
        start = end + 1


def find_files(inputs):
    """Return the paths of all files to read, in order and each once."""
    paths = {}  # used as an ordered set
    for name in inputs:
        if os.path.isdir(name):
            for relative in sorted(csv_files_below(name)):
                paths.setdefault(f"{name}/{relative}")
        elif os.path.exists(name):
            paths.setdefault(name)
        else:
            raise CsvsumError(f"{name} does not exist")
    return list(paths)


def csv_files_below(folder, prefix=""):
    """Yield the paths, relative to the first folder, of its CSV files."""
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.startswith("."):
                continue
            if entry.is_dir(follow_symlinks=False):
                yield from csv_files_below(entry.path, f"{prefix}{entry.name}/")
            elif entry.name.endswith(".csv") and entry.is_file():
                yield prefix + entry.name


def read_header(path, line, query):
    """Return the column names of a file after checking them."""
    names = split_line(line, query.delimiter)
    if query.source is not None:
        names.append(query.source)
    if len(set(names)) < len(names):
        raise CsvsumError(f"{path}: a column name is there twice")
    for column in query.used_columns():
        if column not in names:
            raise CsvsumError(f"{path}: there is no column {column}")
    return names


class Summary:
    """Collects the rows of all files in groups."""

    def __init__(self, query):
        self.query = query
        self.groups = {}  # --by values -> calculators
        self.total = self._new_calculators()
        self.rejects = []  # lines about bad rows
        if not query.by:
            self.groups[()] = self._new_calculators()

    def _new_calculators(self):
        return [calculation.calculator() for calculation in self.query.calculations]

    def read_file(self, path):
        with open(path, encoding="utf-8", errors="surrogateescape", newline="\n") as file:
            header = file.readline()
            if not header:
                raise CsvsumError(f"{path} is empty")
            names = read_header(path, header.rstrip("\n"), self.query)
            self._read_rows(path, names, file)

    def _read_rows(self, path, names, lines):
        query = self.query
        delimiter = query.delimiter
        source_fields = [] if query.source is None else [path]
        positions = {name: index for index, name in enumerate(names)}
        numeric = [(name, positions[name]) for name in query.numeric_columns()]
        tests = [(positions[condition.column], condition.holds)
                 for condition in query.conditions]
        by = [positions[name] for name in query.by]
        # A calculation without a column ignores its value: any will do.
        calculated = [positions.get(calculation.column, 0)
                      for calculation in query.calculations]

        for number, line in enumerate(lines, 2):
            line = line.rstrip("\n")
            if not line:
                continue
            fields = split_line(line, delimiter) + source_fields
            reason = find_fault(fields, len(names), numeric)
            if reason:
                self._reject(f"{path}:{number}: {reason}")
                continue
            if not query.picks(holds(fields[index]) for index, holds in tests):
                continue
            values = [fields[index] for index in calculated]
            self._add(tuple(fields[index] for index in by), values)

    def _reject(self, message):
        if not self.query.skip_bad:
            raise CsvsumError(message)
        self.rejects.append(message)

    def _add(self, key, values):
        calculators = self.groups.get(key)
        if calculators is None:
            calculators = self.groups[key] = self._new_calculators()
        for calculator, value in zip(calculators, values):
            calculator.add(value)
        if self.query.total:
            for calculator, value in zip(self.total, values):
                calculator.add(value)


def find_fault(fields, width, numeric):
    """Return the REASON why a row is bad, or None."""
    if len(fields) != width:
        return "fields"
    for name, index in numeric:
        if fields[index] and not NUMBER.fullmatch(fields[index]):
            return f"number {name}"
    return None


# === Result ===

def make_rows(summary):
    """Return the rows of the result: texts, then exact values or None."""
    query = summary.query
    rows = [make_row(key, summary.groups[key]) for key in sorted(summary.groups)]
    for sort_key in reversed(query.sort_keys):
        rows = sort_rows(rows, sort_key)
    if query.top is not None:
        rows = rows[:query.top]
    if query.total:
        labels = [TOTAL_LABEL] + [""] * (len(query.by) - 1)
        rows.append(make_row(labels, summary.total))
    return rows


def make_row(key, calculators):
    return [*key, *(calculator.result() for calculator in calculators)]


def sort_rows(rows, sort_key):
    """Sort by one column, keeping the order of equal rows; no result comes last."""
    column = sort_key.column
    filled = [row for row in rows if row[column] is not None]
    unfilled = [row for row in rows if row[column] is None]
    filled.sort(key=lambda row: row[column], reverse=sort_key.descending)
    return filled + unfilled


def format_value(value, places):
    """Format a cell: texts and counts as they are, exact numbers rounded."""
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, int):
        return str(value)
    return format_rounded(value, places)


def format_rounded(value, places):
    """Round a Fraction half away from zero and write it with all its digits."""
    scaled = abs(value) * 10 ** places
    rounded = (2 * scaled.numerator + scaled.denominator) // (2 * scaled.denominator)
    digits = str(rounded).zfill(places + 1)
    if places:
        digits = f"{digits[:-places]}.{digits[-places:]}"
    return f"-{digits}" if value < 0 and rounded else digits


# Each formatter gets the column names, the rows of texts (None for no result)
# and the number of --by columns, and returns the lines of the output.

def format_text(names, rows, by_count):
    table = [names] + [["-" if cell is None else cell for cell in row] for row in rows]
    widths = [max(map(len, column)) for column in zip(*table)]
    table.insert(1, ["-" * width for width in widths])
    lines = []
    for row in table:
        cells = [cell.ljust(width) if index < by_count else cell.rjust(width)
                 for index, (cell, width) in enumerate(zip(row, widths))]
        lines.append("  ".join(cells).rstrip(" "))
    return lines


def format_csv(names, rows, _by_count):
    return [",".join(quote_csv(cell or "") for cell in row) for row in [names, *rows]]


def quote_csv(field):
    if "," in field or '"' in field:
        return '"' + field.replace('"', '""') + '"'
    return field


def format_json(names, rows, by_count):
    if not rows:
        return ["[]"]
    objects = []
    for row in rows:
        members = []
        for index, (name, cell) in enumerate(zip(names, row)):
            if cell is None:
                cell = "null"
            elif index < by_count:
                cell = quote_json(cell)
            members.append(f"{quote_json(name)}: {cell}")
        objects.append("  {" + ", ".join(members) + "}")
    return ["[", *(line + "," for line in objects[:-1]), objects[-1], "]"]


def quote_json(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


FORMATTERS = {"text": format_text, "csv": format_csv, "json": format_json}


# === Writing ===

def join_lines(lines):
    return "".join(line + "\n" for line in lines)


def write_file(path, text, mode="w"):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, mode, encoding="utf-8", errors="surrogateescape", newline="\n") as file:
        file.write(text)


def prepare_append(path, lines):
    """Return the text to add to the file at path, None if it is to be written anew."""
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8", errors="surrogateescape", newline="\n") as file:
        old_text = file.read()
    if not old_text:
        return None
    header, *rows = lines
    if old_text.split("\n", 1)[0] != header:
        raise CsvsumError(f"the first line of {path} is not the header of the result")
    line_feed = "" if old_text.endswith("\n") else "\n"
    # Without rows there is nothing to separate from the old last line.
    return line_feed + join_lines(rows) if rows else ""


def summarise(query):
    summary = Summary(query)
    for path in find_files(query.inputs):
        summary.read_file(path)

    rows = [[format_value(value, query.places) for value in row]
            for row in make_rows(summary)]
    lines = FORMATTERS[query.format](query.column_names, rows, len(query.by))
    addition = prepare_append(query.out, lines) if query.append else None

    if query.rejects is not None:
        write_file(query.rejects, join_lines(summary.rejects))
    if query.out is None:
        sys.stdout.write(join_lines(lines))
        return
    if addition is None:
        write_file(query.out, join_lines(lines))
    else:
        write_file(query.out, addition, mode="a")
    print(f"{len(rows)} rows to {query.out}")


def main(args):
    # Texts may be any bytes, and numbers may have any length.
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    sys.set_int_max_str_digits(0)
    decimal.getcontext().prec = EXACT_PRECISION
    try:
        summarise(parse_query(args))
    except UsageError as error:
        print(f"csvsum: {error}", file=sys.stderr)
        return EXIT_USAGE
    except (CsvsumError, OSError) as error:
        print(f"csvsum: {error}", file=sys.stderr)
        return EXIT_ERROR
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
