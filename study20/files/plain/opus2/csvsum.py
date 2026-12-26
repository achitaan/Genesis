#!/usr/bin/env python3
"""csvsum - group and summarise the rows of CSV files.

The program reads and checks all input, builds the result table, renders it
in one of three formats, and writes files only when nothing can go wrong with
the input any more.
"""

import argparse
import json
import operator
import os
import re
import sys
from dataclasses import dataclass
from fractions import Fraction

EXIT_OK = 0
EXIT_FAILED = 1

INPUT_ENDING = ".csv"
DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t", "pipe": "|"}
TOTAL_LABEL = "TOTAL"
MAX_PLACES = 6

NUMBER = re.compile(r"[+-]?[0-9]+(\.[0-9]+)?")
CONDITION = re.compile(r"([^!<>=~]+)(!=|<=|>=|=|<|>|~)(.*)", re.DOTALL)


class CsvsumError(Exception):
    """An error in the input; it ends the program before anything is written."""


class BadRow(Exception):
    """The reason why a row is bad."""


# --- Files -----------------------------------------------------------------

def read_text(path):
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as file:
        return file.read()


def write_text(path, text, mode="w"):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, mode, encoding="utf-8", errors="surrogateescape", newline="") as file:
        file.write(text)


def check_writable(path):
    """Raise CsvsumError if path is a folder or cannot get its folders."""
    if os.path.isdir(path):
        raise CsvsumError(f"{path} is a folder")
    folder = os.path.dirname(path)
    while folder and not os.path.exists(folder):
        folder = os.path.dirname(folder)
    if folder and not os.path.isdir(folder):
        raise CsvsumError(f"{folder} is not a folder")


def files_below(folder):
    """Return the visible CSV files below folder, ordered by path."""
    found = []
    for parent, folders, names in os.walk(folder):
        folders[:] = [name for name in folders if not name.startswith(".")]
        found += [os.path.join(parent, name) for name in names
                  if name.endswith(INPUT_ENDING) and not name.startswith(".")]
    return sorted(found)  # all share the prefix "folder/"


def find_input_files(inputs):
    """Return the paths of all input files, each file only once."""
    first = {}
    for path in inputs:
        if not os.path.exists(path):
            raise CsvsumError(f"{path} does not exist")
        for file in files_below(path) if os.path.isdir(path) else [path]:
            first.setdefault(os.path.abspath(file), file)
    return list(first.values())


# --- CSV -------------------------------------------------------------------

def split_line(line, delimiter):
    """Split a line into its fields, removing quotes around them."""
    if '"' not in line:
        return line.split(delimiter)
    fields = []
    start = 0
    while True:
        if line.startswith('"', start):
            end = closing_quote(line, start + 1)
            fields.append(line[start + 1:end].replace('""', '"'))
            end += 1
        else:
            end = line.find(delimiter, start)
            if end < 0:
                end = len(line)
            fields.append(line[start:end])
        if end >= len(line):
            return fields
        start = end + 1


def closing_quote(line, position):
    """Return the index of the quote that ends a field; "" does not end it."""
    while True:
        end = line.find('"', position)
        if end < 0:
            return len(line)
        if not line.startswith('""', end):
            return end
        position = end + 2


def csv_line(fields):
    return ",".join('"' + text.replace('"', '""') + '"' if "," in text or '"' in text else text
                    for text in fields)


# --- Conditions ------------------------------------------------------------

TEXT_TESTS = {
    "=": operator.eq,
    "!=": operator.ne,
    "~": lambda text, value: value.lower() in text.lower(),
}
NUMERIC_TESTS = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


@dataclass
class Condition:
    column: str
    operator: str
    value: object  # a Fraction for numeric conditions, otherwise a text

    @property
    def is_numeric(self):
        return self.operator in NUMERIC_TESTS

    def holds(self, row):
        if self.is_numeric:
            number = row.number(self.column)
            return number is not None and NUMERIC_TESTS[self.operator](number, self.value)
        return TEXT_TESTS[self.operator](row.text(self.column), self.value)


def parse_condition(argument):
    match = CONDITION.fullmatch(argument)
    if not match:
        raise argparse.ArgumentTypeError(f"wrong condition: {argument!r}")
    condition = Condition(*match.groups())
    if condition.is_numeric:
        if not NUMBER.fullmatch(condition.value):
            raise argparse.ArgumentTypeError(f"not a number: {condition.value!r}")
        condition.value = Fraction(condition.value)
    return condition


# --- Calculations ----------------------------------------------------------
# An accumulator takes the rows of one group and then gives the result: an int
# or a Fraction, or None for no result.

class CountRows:
    def __init__(self, _column):
        self.result = 0

    def add(self, _row):
        self.result += 1


class CountFilled:
    def __init__(self, column):
        self.column = column
        self.result = 0

    def add(self, row):
        if row.text(self.column):
            self.result += 1


class CountDistinct:
    def __init__(self, column):
        self.column = column
        self.texts = set()

    def add(self, row):
        text = row.text(self.column)
        if text:
            self.texts.add(text)

    @property
    def result(self):
        return len(self.texts)


class NumericAccumulator:
    """Passes the numbers of a column, without the empty fields, to add_number."""

    def __init__(self, column):
        self.column = column
        self.result = None

    def add(self, row):
        number = row.number(self.column)
        if number is not None:
            self.add_number(number)


class Sum(NumericAccumulator):
    def __init__(self, column):
        super().__init__(column)
        self.result = Fraction(0)

    def add_number(self, number):
        self.result += number


class Mean(NumericAccumulator):
    def __init__(self, column):
        self.column = column
        self.sum = Fraction(0)
        self.count = 0

    def add_number(self, number):
        self.sum += number
        self.count += 1

    @property
    def result(self):
        return self.sum / self.count if self.count else None


class Minimum(NumericAccumulator):
    def add_number(self, number):
        if self.result is None or number < self.result:
            self.result = number


class Maximum(NumericAccumulator):
    def add_number(self, number):
        if self.result is None or number > self.result:
            self.result = number


COLUMN_OPERATIONS = {
    "count": CountFilled,
    "distinct": CountDistinct,
    "sum": Sum,
    "mean": Mean,
    "min": Minimum,
    "max": Maximum,
}


@dataclass
class Calculation:
    label: str
    accumulator: type
    column: str = None  # None only for the plain count

    @property
    def is_numeric(self):
        return issubclass(self.accumulator, NumericAccumulator)

    def start(self):
        return self.accumulator(self.column)


def parse_calculation(argument):
    label, equals, operation = argument.partition("=")
    if not equals:
        operation = argument
        label = operation.replace(":", "_", 1)
    name, _, column = operation.partition(":")
    if not label:
        raise argparse.ArgumentTypeError(f"empty label: {argument!r}")
    if operation == "count":
        return Calculation(label, CountRows)
    if name not in COLUMN_OPERATIONS or not column:
        raise argparse.ArgumentTypeError(f"wrong calculation: {argument!r}")
    return Calculation(label, COLUMN_OPERATIONS[name], column)


# --- Reading rows ----------------------------------------------------------

class Row:
    """The fields of one row, by column name."""

    def __init__(self, fields):
        self.fields = fields
        self.numbers = {}

    def text(self, column):
        return self.fields[column]

    def number(self, column):
        """Return the number in a column, None if it is empty; raise BadRow for other texts."""
        if column not in self.numbers:
            text = self.fields[column]
            if text and not NUMBER.fullmatch(text):
                raise BadRow(f"number {column}")
            self.numbers[column] = Fraction(text) if text else None
        return self.numbers[column]


class Reader:
    """Reads the rows of CSV files and checks them."""

    def __init__(self, options):
        self.delimiter = DELIMITERS[options.delimiter]
        self.source = options.source
        self.skip_bad = options.skip_bad
        self.needed_columns = [*options.by, *(condition.column for condition in options.where),
                               *(calc.column for calc in options.calc if calc.column is not None)]
        numeric = [part.column for part in [*options.where, *options.calc] if part.is_numeric]
        self.numeric_columns = list(dict.fromkeys(numeric))
        self.rejects = []  # lines about the bad rows

    def rows(self, path):
        """Yield the good rows of a file."""
        text = read_text(path)
        if not text:
            raise CsvsumError(f"{path} is empty")
        lines = text.split("\n")
        header = split_line(lines[0], self.delimiter)
        self.check_header(path, header)
        for number, line in enumerate(lines[1:], 2):
            if not line:
                continue
            try:
                yield self.parse_row(path, header, line)
            except BadRow as reason:
                message = f"{path}:{number}: {reason}"
                if not self.skip_bad:
                    raise CsvsumError(message) from reason
                self.rejects.append(message)

    def check_header(self, path, header):
        columns = header if self.source is None else [*header, self.source]
        if len(set(columns)) < len(columns):
            raise CsvsumError(f"{path} has a column name twice")
        for column in self.needed_columns:
            if column not in columns:
                raise CsvsumError(f"{path} has no column {column}")

    def parse_row(self, path, header, line):
        values = split_line(line, self.delimiter)
        if len(values) != len(header):
            raise BadRow("fields")
        fields = dict(zip(header, values))
        if self.source is not None:
            fields[self.source] = path
        row = Row(fields)
        for column in self.numeric_columns:
            row.number(column)
        return row


# --- The result table ------------------------------------------------------

@dataclass
class ResultRow:
    keys: list    # texts of the --by columns
    values: list  # results of the calculations, not rounded


@dataclass
class SortKey:
    name: str
    descending: bool = False


class Group:
    """The accumulators of all calculations for one group of rows."""

    def __init__(self, calculations):
        self.accumulators = [calculation.start() for calculation in calculations]

    def add(self, row):
        for accumulator in self.accumulators:
            accumulator.add(row)

    def results(self):
        return [accumulator.result for accumulator in self.accumulators]


def result_columns(options):
    return [*options.by, *(calculation.label for calculation in options.calc)]


def summarise(options, rows):
    """Pick and group the rows and return the rows of the result."""
    groups = {}
    if not options.by:
        groups[()] = Group(options.calc)
    total = Group(options.calc) if options.total else None
    matches = any if options.any and options.where else all

    for row in rows:
        if not matches(condition.holds(row) for condition in options.where):
            continue
        keys = tuple(row.text(column) for column in options.by)
        if keys not in groups:
            groups[keys] = Group(options.calc)
        groups[keys].add(row)
        if total:
            total.add(row)

    result = [ResultRow(list(keys), groups[keys].results()) for keys in sorted(groups)]
    result = sort_rows(result, options.sort, result_columns(options))[:options.top]
    if total:
        keys = [TOTAL_LABEL] + [""] * (len(options.by) - 1)
        result.append(ResultRow(keys, total.results()))
    return result


def sort_rows(rows, sort_keys, columns):
    """Sort by several columns, relying on the stable sort of Python."""
    for sort_key in reversed(sort_keys):
        index = columns.index(sort_key.name)
        decorated = [((row.keys + row.values)[index], row) for row in rows]
        present = [pair for pair in decorated if pair[0] is not None]
        present.sort(key=lambda pair: pair[0], reverse=sort_key.descending)
        rows = [row for _, row in present] + [row for value, row in decorated if value is None]
    return rows


# --- Output formats --------------------------------------------------------

def format_value(value, places):
    """Return the digits of a result, or None for no result."""
    if value is None:
        return None
    if isinstance(value, int):
        return str(value)
    scale = 10 ** places
    # Half away from zero: round the absolute value half up.
    digits = int(abs(value) * scale + Fraction(1, 2))
    sign = "-" if value < 0 and digits else ""
    whole, rest = divmod(digits, scale)
    return f"{sign}{whole}.{rest:0{places}d}" if places else f"{sign}{whole}"


# Each renderer gets the column names, the number of --by columns, and the rows
# as pairs of --by texts and printed results; it returns lines.

def render_text(columns, by_count, rows):
    table = [columns]
    table += [keys + ["-" if value is None else value for value in values]
              for keys, values in rows]
    widths = [max(map(len, column)) for column in zip(*table)]
    table.insert(1, ["-" * width for width in widths])
    lines = []
    for entries in table:
        cells = [entry.ljust(width) if index < by_count else entry.rjust(width)
                 for index, (entry, width) in enumerate(zip(entries, widths))]
        lines.append("  ".join(cells).rstrip(" "))
    return lines


def render_csv(columns, _by_count, rows):
    return [csv_line(columns)] + [csv_line(keys + [value or "" for value in values])
                                  for keys, values in rows]


def render_json(columns, _by_count, rows):
    if not rows:
        return ["[]"]
    names = [json_string(column) for column in columns]
    objects = []
    for keys, values in rows:
        entries = [json_string(key) for key in keys] + [value or "null" for value in values]
        members = ", ".join(f"{name}: {entry}" for name, entry in zip(names, entries))
        objects.append("  {" + members + "}")
    return ["[", *(line + "," for line in objects[:-1]), objects[-1], "]"]


def json_string(text):
    return json.dumps(text, ensure_ascii=False)


RENDERERS = {"text": render_text, "csv": render_csv, "json": render_json}


def join_lines(lines):
    return "".join(line + "\n" for line in lines)


def text_to_append(path, lines):
    """Return what has to be added to an existing CSV file for the given table."""
    old = read_text(path)
    if old.split("\n", 1)[0] != lines[0]:
        raise CsvsumError(f"the first line of {path} is not the header of the result")
    return ("" if old.endswith("\n") else "\n") + join_lines(lines[1:])


# --- Command line ----------------------------------------------------------

def parse_sort_key(argument):
    name, colon, direction = argument.partition(":")
    if colon and direction not in ("asc", "desc"):
        raise argparse.ArgumentTypeError(f"wrong direction: {argument!r}")
    return SortKey(name, direction == "desc")


def parse_whole_number(argument):
    if not re.fullmatch(r"[0-9]+", argument):
        raise argparse.ArgumentTypeError(f"not a whole number: {argument!r}")
    return int(argument)


def parse_places(argument):
    places = parse_whole_number(argument)
    if places > MAX_PLACES:
        raise argparse.ArgumentTypeError(f"more than {MAX_PLACES} places: {argument}")
    return places


def parse_arguments(arguments):
    parser = argparse.ArgumentParser(prog="csvsum", add_help=False, allow_abbrev=False)
    parser.add_argument("inputs", nargs="+", metavar="INPUT")
    parser.add_argument("--by", action="append", default=[], metavar="COL")
    parser.add_argument("--calc", action="append", type=parse_calculation, metavar="[LABEL=]OP")
    parser.add_argument("--where", action="append", default=[], type=parse_condition, metavar="COND")
    parser.add_argument("--any", action="store_true")
    parser.add_argument("--sort", action="append", default=[], type=parse_sort_key,
                        metavar="NAME[:asc|:desc]")
    parser.add_argument("--top", type=parse_whole_number, metavar="N")
    parser.add_argument("--total", action="store_true")
    parser.add_argument("--places", type=parse_places, default=2, metavar="N")
    parser.add_argument("--delimiter", choices=DELIMITERS, default="comma")
    parser.add_argument("--source", metavar="NAME")
    parser.add_argument("--skip-bad", action="store_true")
    parser.add_argument("--rejects", metavar="FILE")
    parser.add_argument("--format", choices=RENDERERS, default="text")
    parser.add_argument("--out", metavar="FILE")
    parser.add_argument("--append", action="store_true")
    options = parser.parse_args(arguments)
    options.calc = options.calc or [parse_calculation("count")]

    if options.total and not options.by:
        parser.error("--total needs --by")
    if options.rejects is not None and not options.skip_bad:
        parser.error("--rejects needs --skip-bad")
    if options.append and (options.out is None or options.format != "csv"):
        parser.error("--append needs --out and --format csv")
    columns = result_columns(options)
    if len(set(columns)) < len(columns):
        parser.error("two result columns have the same name")
    for sort_key in options.sort:
        if sort_key.name not in columns:
            parser.error(f"--sort {sort_key.name}: no such result column")
    return options


def run(options):
    """Do the work and return the lines to print."""
    reader = Reader(options)
    paths = find_input_files(options.inputs)
    result = summarise(options, (row for path in paths for row in reader.rows(path)))
    printed = [(row.keys, [format_value(value, options.places) for value in row.values])
               for row in result]
    lines = RENDERERS[options.format](result_columns(options), len(options.by), printed)

    for path in (options.out, options.rejects):
        if path is not None:
            check_writable(path)
    if options.out is not None:
        if options.append and os.path.exists(options.out) and os.path.getsize(options.out) > 0:
            write_text(options.out, text_to_append(options.out, lines), "a")
        else:
            write_text(options.out, join_lines(lines))
        lines = [f"{len(result)} rows to {options.out}"]
    if options.rejects is not None:
        write_text(options.rejects, join_lines(reader.rejects))
    return lines


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    options = parse_arguments(sys.argv[1:])
    try:
        lines = run(options)
    except (CsvsumError, OSError) as error:
        print(f"csvsum: {error}", file=sys.stderr)
        return EXIT_FAILED
    sys.stdout.write(join_lines(lines))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
