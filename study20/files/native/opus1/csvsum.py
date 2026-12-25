"""csvsum - group and summarise the rows of CSV files.

The command line is parsed into Options, the INPUTs are read into a Summary (one Group for each
combination of --by values), and the sorted groups become a Table that is printed or written.
Numbers are calculated exactly: they are read as whole numbers of units of 10 ** -SCALE, and
results are Fractions that are rounded only for printing.
"""

import os
import sys
from fractions import Fraction
from typing import Optional

SCALE = 6  # the files have at most this many digits after the point
MAX_PLACES = 6
DIGITS = "0123456789"

OPERATOR_CHARACTERS = "!<>=~"
OPERATORS = ["!=", "<=", ">=", "=", "<", ">", "~"]  # the longer ones first
NUMERIC_OPERATORS = ["<", "<=", ">", ">="]
CALCULATIONS = ["count", "sum", "mean", "min", "max", "distinct"]
NUMERIC_CALCULATIONS = ["sum", "mean", "min", "max"]
DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t", "pipe": "|"}
FORMATS = ["text", "csv", "json"]

FLAGS = ["--any", "--total", "--skip-bad", "--append"]
VALUE_OPTIONS = [
    "--by",
    "--calc",
    "--where",
    "--sort",
    "--top",
    "--places",
    "--delimiter",
    "--source",
    "--rejects",
    "--format",
    "--out",
]


class UsageError(Exception):
    """The command line is wrong (exit status 2)."""


class InputError(Exception):
    """The files do not fit (exit status 1)."""


# ---------------------------------------------------------------- numbers


def is_digits(text: str) -> bool:
    for character in text:
        if character not in DIGITS:
            return False
    return text != ""


def is_number(text: str) -> bool:
    """Tell whether text is [+-]digits[.digits]."""
    unsigned = text[1:] if text.startswith("+") or text.startswith("-") else text
    point = unsigned.find(".")
    if point < 0:
        return is_digits(unsigned)
    return is_digits(unsigned[:point]) and is_digits(unsigned[point + 1 :])


def scaled(text: str, scale: int) -> int:
    """The value of a number as a multiple of 10 ** -scale; it has at most scale decimals."""
    point = text.find(".")
    if point < 0:
        return int(text) * 10**scale
    decimals = len(text) - point - 1
    return int(text[:point] + text[point + 1 :]) * 10 ** (scale - decimals)


def rounded(value: Fraction, places: int) -> str:
    """The value with the given number of digits after the point, halves away from zero."""
    denominator = value.denominator
    units = (2 * abs(value.numerator) * 10**places + denominator) // (2 * denominator)
    digits = str(units)
    while len(digits) <= places:
        digits = "0" + digits
    if places > 0:
        digits = digits[:-places] + "." + digits[-places:]
    return "-" + digits if value.numerator < 0 and units > 0 else digits


# ---------------------------------------------------------------- command line


class Condition:
    """A --where option."""

    def __init__(self, column: str, operator: str, value: str) -> None:
        self.column = column
        self.operator = operator
        self.value = value
        self.is_numeric = operator in NUMERIC_OPERATORS
        self.scale = SCALE
        self.limit = 0
        if self.is_numeric:
            if not is_number(value):
                raise UsageError("not a number: " + value)
            if "." in value:
                self.scale = max(SCALE, len(value) - value.find(".") - 1)
            self.limit = scaled(value, self.scale)

    def holds(self, field: str) -> bool:
        if self.operator == "=":
            return field == self.value
        if self.operator == "!=":
            return field != self.value
        if self.operator == "~":
            return self.value.lower() in field.lower()
        if field == "":
            return False
        number = scaled(field, self.scale)
        if self.operator == "<":
            return number < self.limit
        if self.operator == "<=":
            return number <= self.limit
        if self.operator == ">":
            return number > self.limit
        return number >= self.limit


class Calculation:
    """A --calc option; column is empty only for the count of rows."""

    def __init__(self, label: str, kind: str, column: str) -> None:
        self.label = label
        self.kind = kind
        self.column = column
        self.is_numeric = kind in NUMERIC_CALCULATIONS


class SortKey:
    """A --sort option; column is an index into the result columns."""

    def __init__(self, column: int, descending: bool) -> None:
        self.column = column
        self.descending = descending


class Options:
    """The command line."""

    def __init__(self) -> None:
        self.inputs: list[str] = []
        self.by: list[str] = []
        self.calculations: list[Calculation] = []
        self.conditions: list[Condition] = []
        self.any_condition = False
        self.sort_texts: list[str] = []
        self.sort_keys: list[SortKey] = []
        self.top = -1  # below 0: all rows
        self.total = False
        self.places = 2
        self.delimiter = ","
        self.has_source = False
        self.source = ""
        self.skip_bad = False
        self.rejects = ""  # empty: not wanted
        self.format = "text"
        self.out = ""  # empty: stdout
        self.append = False

    def result_columns(self) -> list[str]:
        names = list(self.by)
        for calculation in self.calculations:
            names.append(calculation.label)
        return names


def parse_condition(text: str) -> Condition:
    start = 0
    while start < len(text) and text[start] not in OPERATOR_CHARACTERS:
        start += 1
    if start == 0:
        raise UsageError("condition without a column: " + text)
    for operator in OPERATORS:
        if text.startswith(operator, start):
            return Condition(text[:start], operator, text[start + len(operator) :])
    raise UsageError("condition without an operator: " + text)


def parse_calculation(text: str) -> Calculation:
    label = ""
    operation = text
    equals = text.find("=")
    if equals == 0:
        raise UsageError("empty label: " + text)
    if equals > 0:
        label = text[:equals]
        operation = text[equals + 1 :]
    colon = operation.find(":")
    kind = operation if colon < 0 else operation[:colon]
    column = "" if colon < 0 else operation[colon + 1 :]
    if kind not in CALCULATIONS:
        raise UsageError("unknown calculation: " + text)
    if column == "" and (colon >= 0 or kind != "count"):
        raise UsageError("calculation without a column: " + text)
    if label == "":
        label = kind if colon < 0 else kind + "_" + column
    return Calculation(label, kind, column)


def parse_sort_key(text: str, names: list[str]) -> SortKey:
    colon = text.find(":")
    name = text if colon < 0 else text[:colon]
    direction = "asc" if colon < 0 else text[colon + 1 :]
    if direction != "asc" and direction != "desc":
        raise UsageError("unknown direction: " + text)
    if name not in names:
        raise UsageError("--sort needs a result column: " + text)
    return SortKey(names.index(name), direction == "desc")


def parse_whole(option: str, text: str) -> int:
    if not is_digits(text):
        raise UsageError(option + " needs a whole number")
    return int(text)


def set_flag(options: Options, name: str) -> None:
    if name == "--any":
        options.any_condition = True
    elif name == "--total":
        options.total = True
    elif name == "--skip-bad":
        options.skip_bad = True
    else:
        options.append = True


def set_option(options: Options, name: str, value: str) -> None:
    if name == "--by":
        options.by.append(value)
    elif name == "--calc":
        options.calculations.append(parse_calculation(value))
    elif name == "--where":
        options.conditions.append(parse_condition(value))
    elif name == "--sort":
        options.sort_texts.append(value)
    elif name == "--top":
        options.top = parse_whole(name, value)
    elif name == "--places":
        options.places = parse_whole(name, value)
        if options.places > MAX_PLACES:
            raise UsageError("--places is at most " + str(MAX_PLACES))
    elif name == "--delimiter":
        if value not in DELIMITERS:
            raise UsageError("unknown delimiter " + value)
        options.delimiter = DELIMITERS[value]
    elif name == "--source":
        options.source = value
        options.has_source = True
    elif name == "--rejects":
        options.rejects = value
    elif name == "--format":
        if value not in FORMATS:
            raise UsageError("unknown format " + value)
        options.format = value
    else:
        options.out = value


def check_options(options: Options) -> None:
    """Check what depends on several options, and resolve the --sort options."""
    if len(options.inputs) == 0:
        raise UsageError("no INPUT")
    if options.total and len(options.by) == 0:
        raise UsageError("--total needs --by")
    if options.rejects != "" and not options.skip_bad:
        raise UsageError("--rejects needs --skip-bad")
    if options.append and (options.out == "" or options.format != "csv"):
        raise UsageError("--append needs --out and --format csv")
    names = options.result_columns()
    if len(set(names)) < len(names):
        raise UsageError("two result columns have the same name")
    for text in options.sort_texts:
        options.sort_keys.append(parse_sort_key(text, names))


def parse_command_line(args: list[str]) -> Options:
    options = Options()
    inputs_end = -1  # position behind the last INPUT seen
    position = 0
    while position < len(args):
        word = args[position]
        if not word.startswith("-"):
            if inputs_end >= 0 and inputs_end != position:
                raise UsageError("the INPUTs have to stand together: " + word)
            options.inputs.append(word)
            position += 1
            inputs_end = position
        elif word in FLAGS:
            set_flag(options, word)
            position += 1
        elif word in VALUE_OPTIONS:
            if position + 1 >= len(args) or args[position + 1].startswith("-"):
                raise UsageError("missing value for " + word)
            set_option(options, word, args[position + 1])
            position += 2
        else:
            raise UsageError("unknown option " + word)
    if len(options.calculations) == 0:
        options.calculations.append(parse_calculation("count"))
    check_options(options)
    return options


# ---------------------------------------------------------------- input files


def csv_files_below(folder: str, prefix: str) -> list[str]:
    """The ".csv" files below folder, each path relative and preceded by prefix."""
    found: list[str] = []
    for name in os.listdir(folder):
        if name.startswith("."):
            continue
        path = folder + "/" + name
        if os.path.isdir(path):
            found.extend(csv_files_below(path, prefix + name + "/"))
        elif name.endswith(".csv"):
            found.append(prefix + name)
    return found


def list_input_files(inputs: list[str]) -> list[str]:
    paths: list[str] = []
    for name in inputs:
        if os.path.isdir(name):
            for relative in sorted(csv_files_below(name, "")):
                paths.append(name + "/" + relative)
        elif os.path.isfile(name):
            paths.append(name)
        else:
            raise InputError("no such file or folder: " + name)
    unique: list[str] = []
    seen: set[str] = set()
    for path in paths:
        if path not in seen:
            seen.add(path)
            unique.append(path)
    return unique


def read_text(path: str) -> str:
    try:
        with open(path, "rb") as file:
            return file.read().decode("utf-8")
    except (OSError, ValueError):
        raise InputError("cannot read " + path)


def split_fields(line: str, delimiter: str) -> list[str]:
    """Split a CSV line into its fields."""
    if '"' not in line:
        return line.split(delimiter)
    fields: list[str] = []
    position = 0
    while True:
        if line.startswith('"', position):
            field = ""
            position += 1
            while True:
                quote = line.find('"', position)
                if quote < 0:
                    quote = len(line)
                field += line[position:quote]
                position = quote + 1
                if not line.startswith('"', position):
                    break
                field += '"'
                position += 1
            fields.append(field)
        else:
            end = line.find(delimiter, position)
            if end < 0:
                end = len(line)
            fields.append(line[position:end])
            position = end
        if position >= len(line):
            return fields
        position += 1  # the separator


# ---------------------------------------------------------------- summary


class Tally:
    """The running state of one calculation in one group."""

    def __init__(self, kind: str) -> None:
        self.kind = kind
        self.count = 0
        self.number = 0  # sum, minimum or maximum, as a scaled number
        self.texts: set[str] = set()

    def add_row(self) -> None:
        self.count += 1

    def add_field(self, field: str) -> None:
        if field == "":
            return
        self.count += 1
        if self.kind == "distinct":
            self.texts.add(field)
        elif self.kind != "count":
            self.add_number(scaled(field, SCALE))

    def add_number(self, number: int) -> None:
        if self.kind == "min":
            if self.count == 1 or number < self.number:
                self.number = number
        elif self.kind == "max":
            if self.count == 1 or number > self.number:
                self.number = number
        else:
            self.number += number

    def result(self) -> Optional[Fraction]:
        if self.kind == "count":
            return Fraction(self.count, 1)
        if self.kind == "distinct":
            return Fraction(len(self.texts), 1)
        if self.kind == "sum":
            return Fraction(self.number, 10**SCALE)
        if self.count == 0:
            return None
        if self.kind == "mean":
            return Fraction(self.number, self.count * 10**SCALE)
        return Fraction(self.number, 10**SCALE)


class Group:
    """The rows with the same --by values."""

    def __init__(self, by_values: list[str], calculations: list[Calculation]) -> None:
        self.by_values = by_values
        self.tallies: list[Tally] = []
        for calculation in calculations:
            self.tallies.append(Tally(calculation.kind))
        self.results: list[Optional[Fraction]] = []

    def finish(self) -> None:
        for tally in self.tallies:
            self.results.append(tally.result())


class Layout:
    """Where the columns that are used stand in the rows of one file."""

    def __init__(self, path: str, header: list[str], options: Options) -> None:
        self.path = path
        self.header = header
        self.by: list[int] = []
        self.conditions: list[int] = []
        self.calculations: list[int] = []  # -1 for the count of rows
        self.numeric: list[int] = []  # in the order in which they are checked
        for name in options.by:
            self.by.append(self.index_of(name))
        for condition in options.conditions:
            index = self.index_of(condition.column)
            self.conditions.append(index)
            if condition.is_numeric:
                self.numeric.append(index)
        for calculation in options.calculations:
            index = -1 if calculation.column == "" else self.index_of(calculation.column)
            self.calculations.append(index)
            if calculation.is_numeric:
                self.numeric.append(index)

    def index_of(self, name: str) -> int:
        if name not in self.header:
            raise InputError(self.path + ": no column " + name)
        return self.header.index(name)

    def fault(self, row: list[str]) -> str:
        """The reason why a row is bad, or an empty text."""
        if len(row) != len(self.header):
            return "fields"
        for index in self.numeric:
            if row[index] != "" and not is_number(row[index]):
                return "number " + self.header[index]
        return ""


class Summary:
    """Collects the rows of all files."""

    def __init__(self, options: Options) -> None:
        self.options = options
        self.groups: dict[str, Group] = {}
        self.total = Group([], options.calculations)
        self.rejects: list[str] = []
        if len(options.by) == 0:
            self.group_of([])

    def group_of(self, by_values: list[str]) -> Group:
        key = "\n".join(by_values)  # fields never contain a line feed
        if key not in self.groups:
            self.groups[key] = Group(by_values, self.options.calculations)
        return self.groups[key]

    def add_file(self, path: str) -> None:
        text = read_text(path)
        if text == "":
            raise InputError(path + ": the file is empty")
        lines = text.split("\n")
        header = split_fields(lines[0], self.options.delimiter)
        if self.options.has_source:
            header.append(self.options.source)
        if len(set(header)) < len(header):
            raise InputError(path + ": two columns have the same name")
        layout = Layout(path, header, self.options)
        for index in range(1, len(lines)):
            if lines[index] == "":
                continue
            row = split_fields(lines[index], self.options.delimiter)
            if self.options.has_source:
                row.append(path)
            fault = layout.fault(row)
            if fault == "":
                self.add_row(row, layout)
                continue
            message = path + ":" + str(index + 1) + ": " + fault
            if not self.options.skip_bad:
                raise InputError("bad row " + message)
            self.rejects.append(message)

    def is_picked(self, row: list[str], layout: Layout) -> bool:
        if len(layout.conditions) == 0:
            return True
        for number, condition in enumerate(self.options.conditions):
            if condition.holds(row[layout.conditions[number]]) == self.options.any_condition:
                return self.options.any_condition
        return not self.options.any_condition

    def add_row(self, row: list[str], layout: Layout) -> None:
        if not self.is_picked(row, layout):
            return
        by_values: list[str] = []
        for index in layout.by:
            by_values.append(row[index])
        group = self.group_of(by_values)
        for number, index in enumerate(layout.calculations):
            if index < 0:
                group.tallies[number].add_row()
                self.total.tallies[number].add_row()
            else:
                group.tallies[number].add_field(row[index])
                self.total.tallies[number].add_field(row[index])

    def result_groups(self) -> list[Group]:
        """The groups to show: sorted, cut off after --top, with the total."""
        groups = sorted(self.groups.values(), key=lambda group: group.by_values)
        for group in groups:
            group.finish()
        for sort_key in reversed(self.options.sort_keys):
            groups = sort_groups(groups, sort_key, len(self.options.by))
        if self.options.top >= 0:
            groups = groups[: self.options.top]
        if self.options.total:
            self.total.by_values = ["TOTAL"] + [""] * (len(self.options.by) - 1)
            self.total.finish()
            groups.append(self.total)
        return groups


def result_or_zero(group: Group, index: int) -> Fraction:
    result = group.results[index]
    return Fraction(0, 1) if result is None else result


def sort_groups(groups: list[Group], sort_key: SortKey, by_count: int) -> list[Group]:
    """Sort by one column; equal groups keep their order."""
    column = sort_key.column
    if column < by_count:
        return sorted(
            groups, key=lambda group: group.by_values[column], reverse=sort_key.descending
        )
    index = column - by_count
    with_result: list[Group] = []
    without_result: list[Group] = []
    for group in groups:
        if group.results[index] is None:
            without_result.append(group)
        else:
            with_result.append(group)
    with_result.sort(key=lambda group: result_or_zero(group, index), reverse=sort_key.descending)
    return with_result + without_result


# ---------------------------------------------------------------- result


class Table:
    """The result as texts; an empty text in a calculated column stands for no result."""

    def __init__(self, options: Options, groups: list[Group]) -> None:
        self.names = options.result_columns()
        self.by_count = len(options.by)
        self.rows: list[list[str]] = []
        for group in groups:
            row = list(group.by_values)
            for index, calculation in enumerate(options.calculations):
                result = group.results[index]
                if result is None:
                    row.append("")
                else:
                    places = options.places if calculation.is_numeric else 0
                    row.append(rounded(result, places))
            self.rows.append(row)

    def with_mark(self, row: list[str], mark: str) -> list[str]:
        """The row with mark in the calculated columns that have no result."""
        cells: list[str] = []
        for index, cell in enumerate(row):
            cells.append(mark if index >= self.by_count and cell == "" else cell)
        return cells

    def text_lines(self) -> list[str]:
        rows = [self.names]
        for row in self.rows:
            rows.append(self.with_mark(row, "-"))
        widths: list[int] = []
        for index in range(len(self.names)):
            widths.append(max([len(row[index]) for row in rows]))
        rows.insert(1, ["-" * width for width in widths])
        lines: list[str] = []
        for row in rows:
            cells: list[str] = []
            for index, cell in enumerate(row):
                padding = " " * (widths[index] - len(cell))
                cells.append(cell + padding if index < self.by_count else padding + cell)
            lines.append("  ".join(cells).rstrip(" "))
        return lines

    def csv_header(self) -> str:
        return csv_line(self.names)

    def csv_rows(self) -> list[str]:
        return [csv_line(row) for row in self.rows]

    def json_lines(self) -> list[str]:
        if len(self.rows) == 0:
            return ["[]"]
        lines = ["["]
        for number, row in enumerate(self.rows):
            members: list[str] = []
            for index, cell in enumerate(self.with_mark(row, "null")):
                value = json_string(cell) if index < self.by_count else cell
                members.append(json_string(self.names[index]) + ": " + value)
            comma = "," if number + 1 < len(self.rows) else ""
            lines.append("  {" + ", ".join(members) + "}" + comma)
        lines.append("]")
        return lines

    def lines(self, format_name: str) -> list[str]:
        if format_name == "csv":
            return [self.csv_header()] + self.csv_rows()
        if format_name == "json":
            return self.json_lines()
        return self.text_lines()


def csv_line(fields: list[str]) -> str:
    cells: list[str] = []
    for field in fields:
        if "," in field or '"' in field:
            cells.append('"' + field.replace('"', '""') + '"')
        else:
            cells.append(field)
    return ",".join(cells)


def json_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


# ---------------------------------------------------------------- output


def joined_lines(lines: list[str]) -> str:
    return "".join([line + "\n" for line in lines])


def write_text(path: str, text: str) -> None:
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)
    with open(path, "wb") as file:
        file.write(text.encode("utf-8"))


def extended_text(path: str, table: Table) -> str:
    """The new contents of the --out file for --append."""
    old = read_text(path) if os.path.exists(path) else ""
    if old == "":
        return joined_lines(table.lines("csv"))
    if old.split("\n")[0] != table.csv_header():
        raise InputError(path + ": the first line does not fit")
    if not old.endswith("\n"):
        old += "\n"
    return old + joined_lines(table.csv_rows())


def summarise(options: Options) -> None:
    summary = Summary(options)
    for path in list_input_files(options.inputs):
        summary.add_file(path)
    table = Table(options, summary.result_groups())
    if options.append:
        output = extended_text(options.out, table)
    else:
        output = joined_lines(table.lines(options.format))
    for path in [options.rejects, options.out]:
        if os.path.isdir(path):
            raise InputError("is a folder: " + path)

    if options.rejects != "":
        write_text(options.rejects, joined_lines(summary.rejects))
    if options.out != "":
        write_text(options.out, output)
        print(f"{len(table.rows)} rows to {options.out}")
    else:
        sys.stdout.write(output)


def main(args: list[str]) -> int:
    try:
        summarise(parse_command_line(args))
        return 0
    except UsageError as error:
        print("csvsum: " + str(error), file=sys.stderr)
        return 2
    except (InputError, OSError) as error:
        print("csvsum: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
