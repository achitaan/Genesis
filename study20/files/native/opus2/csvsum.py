"""csvsum - group and summarise the rows of CSV files."""

import os
import string
import sys

DELIMITERS: dict[str, str] = {"comma": ",", "semicolon": ";", "tab": "\t", "pipe": "|"}
FORMATS = ("text", "csv", "json")
NUMERIC_KINDS = ("sum", "mean", "min", "max")
OPERATOR_CHARS = "!<>=~"

FILE_DIGITS = 6  # numbers in the files have at most so many after the point
UNIT = 10**FILE_DIGITS  # numbers are kept as whole multiples of 1/UNIT
MAX_PLACES = 6

VALUE_OPTIONS = (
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
)

USAGE = "usage: csvsum [options] INPUT..."


class UsageError(Exception):
    """The command line is wrong (exit status 2)."""


class DataError(Exception):
    """The files do not fit (exit status 1); nothing has been written."""


# --- numbers --------------------------------------------------------------


def is_digits(text: str) -> bool:
    if text == "":
        return False
    for char in text:
        if char not in string.digits:
            return False
    return True


def is_number(text: str) -> bool:
    unsigned = text[1:] if text[:1] in ("+", "-") else text
    whole, point, fraction = unsigned.partition(".")
    return is_digits(whole) and (point == "" or is_digits(fraction))


def scaled_number(text: str, digits: int) -> int:
    """The value of a number times 10**digits; it has no more decimals."""
    whole, _, fraction = text.lstrip("+-").partition(".")
    value = int(whole + fraction + "0" * (digits - len(fraction)))
    return -value if text.startswith("-") else value


def decimal_text(numerator: int, denominator: int, places: int) -> str:
    """The quotient rounded to places digits, halves away from zero."""
    shifted = abs(numerator) * 10**places
    rounded = (2 * shifted + denominator) // (2 * denominator)
    digits = str(rounded).rjust(places + 1, "0")
    sign = "-" if numerator < 0 and rounded > 0 else ""
    if places == 0:
        return sign + digits
    return sign + digits[:-places] + "." + digits[-places:]


# --- conditions -----------------------------------------------------------


class Condition:
    """A --where: column, operator and value."""

    def __init__(self, column: str, operator: str, value: str) -> None:
        self.column: str = column
        self.operator: str = operator
        self.value: str = value
        self.numeric: bool = operator in ("<", "<=", ">", ">=")
        self.digits: int = FILE_DIGITS
        self.limit: int = 0  # the value of a numeric comparison, scaled
        if self.numeric:
            if not is_number(value):
                raise UsageError("not a number in condition: " + value)
            self.digits = max(FILE_DIGITS, len(value.partition(".")[2]))
            self.limit = scaled_number(value, self.digits)

    def holds(self, field: str) -> bool:
        if self.operator == "=":
            return field == self.value
        if self.operator == "!=":
            return field != self.value
        if self.operator == "~":
            return self.value.lower() in field.lower()
        if field == "":
            return False
        number = scaled_number(field, self.digits)
        if self.operator == "<":
            return number < self.limit
        if self.operator == "<=":
            return number <= self.limit
        if self.operator == ">":
            return number > self.limit
        return number >= self.limit


def parse_condition(text: str) -> Condition:
    start = 0
    while start < len(text) and text[start] not in OPERATOR_CHARS:
        start += 1
    operator = text[start : start + 2]
    if operator not in ("!=", "<=", ">="):
        operator = text[start : start + 1]
    if start == 0 or operator in ("", "!"):
        raise UsageError("wrong condition: " + text)
    return Condition(text[:start], operator, text[start + len(operator) :])


# --- calculations ---------------------------------------------------------


class Calculation:
    """A --calc: what a column of the result holds."""

    def __init__(self, label: str, kind: str, column: str) -> None:
        self.label: str = label
        self.kind: str = kind
        self.column: str = column  # "" only for count without a column
        self.numeric: bool = kind in NUMERIC_KINDS


def parse_calculation(text: str) -> Calculation:
    before, equals, after = text.partition("=")
    operation = after if equals != "" else text
    label = before if equals != "" else text.replace(":", "_", 1)
    kind, colon, column = operation.partition(":")
    if label == "":
        raise UsageError("empty label: " + text)
    if kind not in NUMERIC_KINDS and kind not in ("count", "distinct"):
        raise UsageError("unknown calculation: " + text)
    if column == "" and (kind != "count" or colon != ""):
        raise UsageError("missing column: " + text)
    return Calculation(label, kind, column)


class Tally:
    """The state of one calculation over the rows of one group."""

    def __init__(self) -> None:
        self.count: int = 0
        self.total: int = 0  # this and the next two are multiples of 1/UNIT
        self.least: int = 0
        self.greatest: int = 0
        self.texts: set[str] = set()

    def add_number(self, number: int) -> None:
        if self.count == 0 or number < self.least:
            self.least = number
        if self.count == 0 or number > self.greatest:
            self.greatest = number
        self.count += 1
        self.total += number

    def add(self, calculation: Calculation, field: str) -> None:
        """Take in the field of a row; "" if the calculation has no column."""
        if calculation.column == "":
            self.count += 1
        elif field == "":
            return
        elif calculation.numeric:
            self.add_number(scaled_number(field, FILE_DIGITS))
        elif calculation.kind == "distinct":
            self.texts.add(field)
        else:
            self.count += 1


class Value:
    """The exact result of a calculation: numerator / denominator."""

    def __init__(self, calculation: Calculation, tally: Tally) -> None:
        self.whole: bool = not calculation.numeric  # printed without decimals
        self.exists: bool = True
        self.numerator: int = tally.count
        self.denominator: int = 1
        kind = calculation.kind
        if kind == "distinct":
            self.numerator = len(tally.texts)
        elif kind == "sum":
            self.numerator = tally.total
            self.denominator = UNIT
        elif calculation.numeric:
            self.exists = tally.count > 0
            self.denominator = UNIT
            if kind == "min":
                self.numerator = tally.least
            elif kind == "max":
                self.numerator = tally.greatest
            else:
                self.numerator = tally.total
                self.denominator = UNIT * max(tally.count, 1)

    def to_text(self, places: int, nothing: str) -> str:
        if not self.exists:
            return nothing
        return decimal_text(self.numerator, self.denominator, 0 if self.whole else places)


# --- command line ---------------------------------------------------------


class SortKey:
    def __init__(self, name: str, descending: bool) -> None:
        self.name: str = name
        self.descending: bool = descending


class Options:
    def __init__(self) -> None:
        self.inputs: list[str] = []
        self.by: list[str] = []
        self.calculations: list[Calculation] = []
        self.conditions: list[Condition] = []
        self.any: bool = False
        self.sort_keys: list[SortKey] = []
        self.top: int = -1  # -1 means all rows
        self.total: bool = False
        self.places: int = 2
        self.delimiter: str = ","
        self.has_source: bool = False
        self.source: str = ""
        self.skip_bad: bool = False
        self.rejects: str = ""  # "" means no such file, as for out
        self.format: str = "text"
        self.out: str = ""
        self.append: bool = False

    def result_columns(self) -> list[str]:
        return self.by + [calculation.label for calculation in self.calculations]


def parse_sort_key(text: str) -> SortKey:
    name, colon, direction = text.partition(":")
    if colon != "" and direction not in ("asc", "desc"):
        raise UsageError("unknown direction: " + text)
    return SortKey(name, direction == "desc")


def parse_whole_number(name: str, value: str) -> int:
    if not is_digits(value):
        raise UsageError("not a whole number for " + name + ": " + value)
    return int(value)


def file_name(name: str, value: str) -> str:
    if value == "":
        raise UsageError("empty file name for " + name)
    return value


def set_value(options: Options, name: str, value: str) -> None:
    if name == "--by":
        options.by.append(value)
    elif name == "--calc":
        options.calculations.append(parse_calculation(value))
    elif name == "--where":
        options.conditions.append(parse_condition(value))
    elif name == "--sort":
        options.sort_keys.append(parse_sort_key(value))
    elif name == "--top":
        options.top = parse_whole_number(name, value)
    elif name == "--places":
        options.places = parse_whole_number(name, value)
        if options.places > MAX_PLACES:
            raise UsageError("too many places: " + value)
    elif name == "--delimiter":
        if value not in DELIMITERS:
            raise UsageError("unknown delimiter: " + value)
        options.delimiter = DELIMITERS[value]
    elif name == "--source":
        options.has_source = True
        options.source = value
    elif name == "--rejects":
        options.rejects = file_name(name, value)
    elif name == "--format":
        if value not in FORMATS:
            raise UsageError("unknown format: " + value)
        options.format = value
    elif name == "--out":
        options.out = file_name(name, value)


def set_flag(options: Options, name: str) -> None:
    if name == "--any":
        options.any = True
    elif name == "--total":
        options.total = True
    elif name == "--skip-bad":
        options.skip_bad = True
    elif name == "--append":
        options.append = True
    else:
        raise UsageError("unknown option: " + name)


def check_options(options: Options) -> None:
    """Check what depends on more than one option."""
    if not options.inputs:
        raise UsageError("no INPUT given")
    if options.total and not options.by:
        raise UsageError("--total needs --by")
    if options.rejects != "" and not options.skip_bad:
        raise UsageError("--rejects needs --skip-bad")
    if options.append and (options.out == "" or options.format != "csv"):
        raise UsageError("--append needs --out and --format csv")
    columns = options.result_columns()
    for column in columns:
        if columns.count(column) > 1:
            raise UsageError("two result columns with the name " + column)
    for sort_key in options.sort_keys:
        if sort_key.name not in columns:
            raise UsageError("no result column to sort by: " + sort_key.name)


def parse_args(args: list[str]) -> Options:
    options = Options()
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if not arg.startswith("-"):
            options.inputs.append(arg)
        elif arg in VALUE_OPTIONS:
            if index == len(args) or args[index].startswith("-"):
                raise UsageError("missing value for " + arg)
            set_value(options, arg, args[index])
            index += 1
        else:
            set_flag(options, arg)
    if not options.calculations:
        options.calculations.append(parse_calculation("count"))
    check_options(options)
    return options


# --- files ----------------------------------------------------------------


def read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8", newline="") as file:
        return file.read()


def write_text(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as file:
        file.write(text)


def append_text(path: str, text: str) -> None:
    with open(path, "a", encoding="utf-8", newline="") as file:
        file.write(text)


def join_lines(lines: list[str]) -> str:
    return "".join([line + "\n" for line in lines])


def prepare_target(path: str) -> None:
    """Make sure that the file path can be written: make its folder."""
    if os.path.isdir(path):
        raise DataError(path + " is a folder")
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)


def collect_below(folder: str, below: str, found: list[str]) -> None:
    """Add the CSV files in folder/below to found, as paths below folder."""
    for name in os.listdir(folder + "/" + below):
        if name.startswith("."):
            continue
        path = below + name
        full_path = folder + "/" + path
        if os.path.isdir(full_path):
            collect_below(folder, path + "/", found)
        elif os.path.isfile(full_path) and name.endswith(".csv"):
            found.append(path)


def find_files(inputs: list[str]) -> list[str]:
    """The files that the INPUTs stand for, each one once."""
    paths: list[str] = []
    for entry in inputs:
        if os.path.isdir(entry):
            found: list[str] = []
            collect_below(entry, "", found)
            found.sort()
            paths.extend([entry + "/" + path for path in found])
        elif os.path.exists(entry):
            paths.append(entry)
        else:
            raise DataError("no such file or folder: " + entry)
    seen: set[str] = set()
    result: list[str] = []
    for path in paths:
        place = os.path.abspath(path)
        if place not in seen:
            seen.add(place)
            result.append(path)
    return result


def split_fields(line: str, delimiter: str) -> list[str]:
    """The fields of a CSV line."""
    if '"' not in line:
        return line.split(delimiter)
    fields: list[str] = []
    start = 0
    while True:
        if line.startswith('"', start):
            end = line.find('"', start + 1)
            while end >= 0 and line.startswith('""', end):
                end = line.find('"', end + 2)
            if end < 0:
                raise DataError("quote without an end: " + line)
            fields.append(line[start + 1 : end].replace('""', '"'))
            end += 1
        else:
            end = line.find(delimiter, start)
            if end < 0:
                end = len(line)
            fields.append(line[start:end])
        if end >= len(line):
            return fields
        start = end + 1


# --- reading and grouping -------------------------------------------------


class Group:
    """The rows with the same values in the --by columns."""

    def __init__(self, keys: list[str], size: int) -> None:
        self.keys: list[str] = keys
        self.tallies: list[Tally] = [Tally() for _ in range(size)]

    def values(self, calculations: list[Calculation]) -> list[Value]:
        return [Value(calculations[i], self.tallies[i]) for i in range(len(calculations))]


class Layout:
    """Where the columns that are needed stand in the rows of one file."""

    def __init__(self, path: str, header: list[str], options: Options) -> None:
        self.path: str = path
        self.positions: dict[str, int] = {}
        self.width: int = len(header)  # without the column of --source
        names = header + [options.source] if options.has_source else header
        for index, name in enumerate(names):
            if name in self.positions:
                raise DataError(path + ": two columns with the name " + name)
            self.positions[name] = index
        self.by: list[int] = [self.position(column) for column in options.by]
        self.conditions: list[int] = [
            self.position(condition.column) for condition in options.conditions
        ]
        self.calculations: list[int] = [
            -1 if calculation.column == "" else self.position(calculation.column)
            for calculation in options.calculations
        ]

    def position(self, column: str) -> int:
        if column not in self.positions:
            raise DataError(self.path + ": no column " + column)
        return self.positions[column]


class Summary:
    """Takes in the files and holds the groups."""

    def __init__(self, options: Options) -> None:
        self.options: Options = options
        self.groups: dict[tuple[str, ...], Group] = {}
        self.overall: Group = Group([], len(options.calculations))
        self.rejects: list[str] = []
        self.numeric_columns: list[str] = []  # in the order they are checked
        for condition in options.conditions:
            if condition.numeric:
                self.add_numeric_column(condition.column)
        for calculation in options.calculations:
            if calculation.numeric:
                self.add_numeric_column(calculation.column)

    def add_numeric_column(self, column: str) -> None:
        if column not in self.numeric_columns:
            self.numeric_columns.append(column)

    def find_fault(self, fields: list[str], layout: Layout) -> str:
        """The REASON why a row is bad, or ""; fields may lack the source."""
        if len(fields) != layout.width:
            return "fields"
        for column in self.numeric_columns:
            index = layout.positions[column]
            field = fields[index] if index < layout.width else layout.path
            if field != "" and not is_number(field):
                return "number " + column
        return ""

    def is_picked(self, fields: list[str], layout: Layout) -> bool:
        conditions = self.options.conditions
        if not conditions:
            return True
        wanted = self.options.any
        for index, condition in enumerate(conditions):
            if condition.holds(fields[layout.conditions[index]]) == wanted:
                return wanted
        return not wanted

    def add_to_group(self, group: Group, fields: list[str], layout: Layout) -> None:
        for index, calculation in enumerate(self.options.calculations):
            position = layout.calculations[index]
            field = fields[position] if position >= 0 else ""
            group.tallies[index].add(calculation, field)

    def add_row(self, fields: list[str], layout: Layout) -> None:
        keys = [fields[index] for index in layout.by]
        key = tuple(keys)
        if key not in self.groups:
            self.groups[key] = Group(keys, len(self.options.calculations))
        self.add_to_group(self.groups[key], fields, layout)
        if self.options.total:
            self.add_to_group(self.overall, fields, layout)

    def add_file(self, path: str) -> None:
        delimiter = self.options.delimiter
        lines = read_text(path).split("\n")
        if lines[0] == "":
            raise DataError(path + ": no header")
        layout = Layout(path, split_fields(lines[0], delimiter), self.options)
        for index in range(1, len(lines)):
            if lines[index] == "":
                continue
            fields = split_fields(lines[index], delimiter)
            fault = self.find_fault(fields, layout)
            if fault != "":
                reject = path + ":" + str(index + 1) + ": " + fault
                if not self.options.skip_bad:
                    raise DataError(reject)
                self.rejects.append(reject)
                continue
            if self.options.has_source:
                fields.append(path)
            if self.is_picked(fields, layout):
                self.add_row(fields, layout)


# --- the result -----------------------------------------------------------


class Row:
    """A row of the result."""

    def __init__(self, keys: list[str], values: list[Value]) -> None:
        self.keys: list[str] = keys
        self.values: list[Value] = values


def sort_by_text(rows: list[Row], column: int, descending: bool) -> None:
    rows.sort(key=lambda row: row.keys[column], reverse=descending)


def sort_by_value(rows: list[Row], column: int, descending: bool) -> list[Row]:
    """The rows sorted by a calculation, those without a result at the end."""
    present = [row for row in rows if row.values[column].exists]
    absent = [row for row in rows if not row.values[column].exists]
    # Two different fractions with denominators up to D are at least 1/D**2
    # apart, so multiplied by D**2 they still differ when rounded down.
    largest = max([row.values[column].denominator for row in present], default=1)
    scale = largest * largest

    def exact_key(row: Row) -> int:
        value = row.values[column]
        return value.numerator * scale // value.denominator

    present.sort(key=exact_key, reverse=descending)
    return present + absent


def result_rows(summary: Summary, options: Options) -> list[Row]:
    """The rows of the result, sorted and cut off, with the total."""
    calculations = options.calculations
    if not options.by and not summary.groups:
        summary.groups[()] = Group([], len(calculations))
    rows: list[Row] = []
    for key in sorted(summary.groups):
        group = summary.groups[key]
        rows.append(Row(group.keys, group.values(calculations)))

    columns = options.result_columns()
    for sort_key in reversed(options.sort_keys):  # the sorts are stable
        column = columns.index(sort_key.name)
        if column < len(options.by):
            sort_by_text(rows, column, sort_key.descending)
        else:
            rows = sort_by_value(rows, column - len(options.by), sort_key.descending)
    if options.top >= 0:
        rows = rows[: options.top]
    if options.total:
        keys = ["TOTAL"] + [""] * (len(options.by) - 1)
        rows.append(Row(keys, summary.overall.values(calculations)))
    return rows


def aligned_line(cells: list[str], widths: list[int], left: int) -> str:
    """A line of a text table; the first left cells are aligned left."""
    parts: list[str] = []
    for index, cell in enumerate(cells):
        width = widths[index]
        parts.append(cell.ljust(width) if index < left else cell.rjust(width))
    return "  ".join(parts).rstrip(" ")


def text_lines(rows: list[Row], options: Options) -> list[str]:
    table = [options.result_columns()]
    for row in rows:
        table.append(row.keys + [value.to_text(options.places, "-") for value in row.values])
    widths = [max([len(cells[i]) for cells in table]) for i in range(len(table[0]))]
    lines = [aligned_line(cells, widths, len(options.by)) for cells in table]
    lines.insert(1, "  ".join(["-" * width for width in widths]))
    return lines


def csv_line(cells: list[str]) -> str:
    fields: list[str] = []
    for cell in cells:
        if "," in cell or '"' in cell:
            fields.append('"' + cell.replace('"', '""') + '"')
        else:
            fields.append(cell)
    return ",".join(fields)


def csv_rows(rows: list[Row], options: Options) -> list[str]:
    """The CSV lines without the header."""
    return [
        csv_line(row.keys + [value.to_text(options.places, "") for value in row.values])
        for row in rows
    ]


def json_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def json_lines(rows: list[Row], options: Options) -> list[str]:
    if not rows:
        return ["[]"]
    names = [json_string(name) for name in options.result_columns()]
    objects: list[str] = []
    for row in rows:
        cells = [json_string(key) for key in row.keys]
        cells.extend([value.to_text(options.places, "null") for value in row.values])
        members = [names[i] + ": " + cells[i] for i in range(len(cells))]
        objects.append("  {" + ", ".join(members) + "}")
    return ["[", ",\n".join(objects), "]"]


def rendered(rows: list[Row], options: Options) -> str:
    if options.format == "json":
        return join_lines(json_lines(rows, options))
    if options.format == "csv":
        return join_lines([csv_line(options.result_columns())] + csv_rows(rows, options))
    return join_lines(text_lines(rows, options))


# --- the whole work -------------------------------------------------------


def text_to_append(rows: list[Row], options: Options) -> str:
    """What to add to the file of --out, whose header is checked."""
    old_text = read_text(options.out)
    header = csv_line(options.result_columns())
    if old_text.partition("\n")[0] != header:
        raise DataError(options.out + ": the first line is not the header " + header)
    start = "" if old_text.endswith("\n") else "\n"
    return start + join_lines(csv_rows(rows, options))


def run(options: Options) -> str:
    """Do everything; returns the text for stdout."""
    summary = Summary(options)
    for path in find_files(options.inputs):
        summary.add_file(path)
    rows = result_rows(summary, options)

    out = options.out
    appending = options.append and os.path.exists(out) and os.path.getsize(out) > 0
    text = text_to_append(rows, options) if appending else rendered(rows, options)
    for target in (options.rejects, out):
        if target != "":
            prepare_target(target)
    if options.rejects != "":
        write_text(options.rejects, join_lines(summary.rejects))
    if out == "":
        return text
    if appending:
        append_text(out, text)
    else:
        write_text(out, text)
    return str(len(rows)) + " rows to " + out + "\n"


def main() -> int:
    try:
        output = run(parse_args(sys.argv[1:]))
    except UsageError as error:
        print("csvsum: " + str(error), file=sys.stderr)
        print(USAGE, file=sys.stderr)
        return 2
    except (DataError, OSError, UnicodeDecodeError) as error:
        print("csvsum: " + str(error), file=sys.stderr)
        return 1
    sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
