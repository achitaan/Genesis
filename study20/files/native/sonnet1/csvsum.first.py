#!/usr/bin/env python3
"""csvsum - group and summarise the rows of CSV files."""

import os
import re
import sys
from fractions import Fraction

DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t", "pipe": "|"}
FORMATS = ("text", "csv", "json")
DIRECTIONS = ("asc", "desc")
# Longer operators first, so that the longest one is found.
OPERATORS = ("!=", "<=", ">=", "=", "<", ">", "~")
OPERATOR_STARTS = "!<>=~"
NUMERIC_OPERATORS = ("<", "<=", ">", ">=")
COLUMN_OPERATIONS = ("count", "sum", "mean", "min", "max", "distinct")
NUMERIC_OPERATIONS = ("sum", "mean", "min", "max")
MAX_PLACES = 6
NUMBER_PATTERN = re.compile(r"[+-]?[0-9]+(\.[0-9]+)?")
DIGITS_PATTERN = re.compile(r"[0-9]+")

VALUE_OPTIONS = ("--by", "--calc", "--where", "--sort", "--top", "--places",
                 "--delimiter", "--source", "--rejects", "--format", "--out")
FLAG_OPTIONS = ("--any", "--total", "--skip-bad", "--append")


class UsageError(Exception):
    """The command line is wrong (exit status 2)."""


class DataError(Exception):
    """The inputs or files are wrong (exit status 1)."""


def is_number(text):
    return NUMBER_PATTERN.fullmatch(text) is not None


def whole_number(text, option):
    if DIGITS_PATTERN.fullmatch(text) is None:
        raise UsageError(option + " needs a whole number")
    return int(text)


# ---------------------------------------------------------------------------
# Conditions and calculations

class Condition:
    """One --where COND."""

    def __init__(self, text):
        start = 0
        while start < len(text) and text[start] not in OPERATOR_STARTS:
            start += 1
        self.column = text[:start]
        self.operator = ""
        for operator in OPERATORS:
            if text.startswith(operator, start):
                self.operator = operator
                break
        if self.column == "" or self.operator == "":
            raise UsageError("bad condition: " + text)
        self.value = text[start + len(self.operator):]
        self.numeric = self.operator in NUMERIC_OPERATORS
        self.limit = Fraction(0)
        if self.numeric:
            if not is_number(self.value):
                raise UsageError("not a number in condition: " + text)
            self.limit = Fraction(self.value)

    def holds(self, field):
        if self.operator == "=":
            return field == self.value
        if self.operator == "!=":
            return field != self.value
        if self.operator == "~":
            return self.value.lower() in field.lower()
        if field == "":
            return False
        number = Fraction(field)
        if self.operator == "<":
            return number < self.limit
        if self.operator == "<=":
            return number <= self.limit
        if self.operator == ">":
            return number > self.limit
        return number >= self.limit


class Calculation:
    """One --calc [LABEL=]OP."""

    def __init__(self, text):
        operation = text
        label = None
        if "=" in text:
            label, operation = text.split("=", 1)
            if label == "":
                raise UsageError("empty label: " + text)
        if operation == "count":
            self.kind = "count"
            self.column = None
        else:
            kind, colon, column = operation.partition(":")
            if kind not in COLUMN_OPERATIONS or colon == "" or column == "":
                raise UsageError("unknown calculation: " + text)
            self.kind = kind
            self.column = column
        if label is None:
            label = operation.replace(":", "_", 1)
        self.label = label
        self.numeric = self.kind in NUMERIC_OPERATIONS
        self.whole = not self.numeric

    def result(self, rows):
        """The exact value over rows, or None if there is none."""
        if self.column is None:
            return Fraction(len(rows))
        texts = [row[self.column] for row in rows if row[self.column] != ""]
        if self.kind == "count":
            return Fraction(len(texts))
        if self.kind == "distinct":
            return Fraction(len(set(texts)))
        total = Fraction(0)
        if self.kind == "sum":
            for text in texts:
                total += Fraction(text)
            return total
        if not texts:
            return None
        numbers = [Fraction(text) for text in texts]
        if self.kind == "min":
            return min(numbers)
        if self.kind == "max":
            return max(numbers)
        for number in numbers:
            total += number
        return total / len(numbers)


# ---------------------------------------------------------------------------
# Command line

class SortKey:
    def __init__(self, text):
        name, colon, direction = text.partition(":")
        if colon == "":
            direction = "asc"
        if direction not in DIRECTIONS:
            raise UsageError("unknown direction: " + text)
        self.name = name
        self.descending = direction == "desc"


class Options:
    def __init__(self):
        self.inputs = []
        self.by = []
        self.calculations = []
        self.conditions = []
        self.any_condition = False
        self.sort_keys = []
        self.top = None
        self.total = False
        self.places = 2
        self.delimiter = ","
        self.source = None
        self.skip_bad = False
        self.rejects = None
        self.format = "text"
        self.out = None
        self.append = False

    def set_flag(self, name):
        if name == "--any":
            self.any_condition = True
        elif name == "--total":
            self.total = True
        elif name == "--skip-bad":
            self.skip_bad = True
        else:
            self.append = True

    def set_value(self, name, value):
        if name == "--by":
            self.by.append(value)
        elif name == "--calc":
            self.calculations.append(Calculation(value))
        elif name == "--where":
            self.conditions.append(Condition(value))
        elif name == "--sort":
            self.sort_keys.append(SortKey(value))
        elif name == "--top":
            self.top = whole_number(value, name)
        elif name == "--places":
            self.places = whole_number(value, name)
            if self.places > MAX_PLACES:
                raise UsageError("--places is at most 6")
        elif name == "--delimiter":
            if value not in DELIMITERS:
                raise UsageError("unknown delimiter: " + value)
            self.delimiter = DELIMITERS[value]
        elif name == "--source":
            self.source = value
        elif name == "--rejects":
            self.rejects = value
        elif name == "--format":
            if value not in FORMATS:
                raise UsageError("unknown format: " + value)
            self.format = value
        else:
            self.out = value

    def column_names(self):
        """The names of the result columns."""
        return self.by + [calc.label for calc in self.calculations]

    def check(self):
        if not self.inputs:
            raise UsageError("no INPUT")
        if not self.calculations:
            self.calculations.append(Calculation("count"))
        names = self.column_names()
        if len(set(names)) != len(names):
            raise UsageError("two result columns with the same name")
        for key in self.sort_keys:
            if key.name not in names:
                raise UsageError("no result column " + key.name)
        if self.total and not self.by:
            raise UsageError("--total needs --by")
        if self.rejects is not None and not self.skip_bad:
            raise UsageError("--rejects needs --skip-bad")
        if self.append and (self.out is None or self.format != "csv"):
            raise UsageError("--append needs --out and --format csv")


def parse_command_line(args):
    options = Options()
    index = 0
    while index < len(args):
        name = args[index]
        if name in VALUE_OPTIONS:
            if index + 1 >= len(args) or args[index + 1].startswith("-"):
                raise UsageError("missing value for " + name)
            options.set_value(name, args[index + 1])
            index += 2
            continue
        if name in FLAG_OPTIONS:
            options.set_flag(name)
        elif name.startswith("-"):
            raise UsageError("unknown option " + name)
        else:
            options.inputs.append(name)
        index += 1
    options.check()
    return options


# ---------------------------------------------------------------------------
# Reading

def csv_files_below(folder):
    """Relative paths of the .csv files below folder, in reading order."""
    found = []
    pending = [""]
    while pending:
        prefix = pending.pop()
        directory = folder + "/" + prefix if prefix else folder
        for name in os.listdir(directory):
            if name.startswith("."):
                continue
            full = folder + "/" + prefix + name
            if os.path.isdir(full):
                if not os.path.islink(full):
                    pending.append(prefix + name + "/")
            elif name.endswith(".csv"):
                found.append(prefix + name)
    return sorted(found)


def input_files(inputs):
    paths = []
    seen = set()
    for given in inputs:
        if os.path.isdir(given):
            candidates = [given + "/" + name for name in csv_files_below(given)]
        elif os.path.exists(given):
            candidates = [given]
        else:
            raise DataError("no such input: " + given)
        for path in candidates:
            identity = os.path.realpath(path)
            if identity not in seen:
                seen.add(identity)
                paths.append(path)
    return paths


def split_line(line, delimiter):
    """Split one line into fields, honouring double quotes."""
    fields = []
    position = 0
    while True:
        if line.startswith('"', position):
            field = ""
            position += 1
            while position < len(line):
                if line[position] != '"':
                    field += line[position]
                    position += 1
                elif line.startswith('""', position):
                    field += '"'
                    position += 2
                else:
                    position += 1
                    break
            end = line.find(delimiter, position)
            if end < 0:
                end = len(line)
            field += line[position:end]
        else:
            end = line.find(delimiter, position)
            if end < 0:
                end = len(line)
            field = line[position:end]
        fields.append(field)
        if end >= len(line):
            return fields
        position = end + 1


def read_lines(path):
    try:
        with open(path, "r", encoding="utf-8", newline="") as handle:
            text = handle.read()
    except (OSError, UnicodeError):
        raise DataError("cannot read " + path)
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


class Reader:
    """Collects the picked rows and the bad rows of all files."""

    def __init__(self, options):
        self.options = options
        self.rows = []
        self.rejects = []
        self.used = list(options.by)
        self.used += [cond.column for cond in options.conditions]
        self.used += [calc.column for calc in options.calculations
                      if calc.column is not None]
        self.numeric = [cond.column for cond in options.conditions
                        if cond.numeric]
        self.numeric += [calc.column for calc in options.calculations
                         if calc.numeric]

    def read(self, path):
        lines = read_lines(path)
        if not lines or lines[0] == "":
            raise DataError("no header in " + path)
        header = split_line(lines[0], self.options.delimiter)
        self.check_header(path, header)
        for index in range(1, len(lines)):
            if lines[index] != "":
                self.add_line(path, index + 1, header, lines[index])

    def check_header(self, path, header):
        source = self.options.source
        if len(set(header)) != len(header):
            raise DataError("a column name twice in " + path)
        if source is not None and source in header:
            raise DataError("column " + source + " already in " + path)
        for column in self.used:
            if column != source and column not in header:
                raise DataError("no column " + column + " in " + path)

    def add_line(self, path, number, header, line):
        fields = split_line(line, self.options.delimiter)
        reason = ""
        row = {}
        if len(fields) != len(header):
            reason = "fields"
        else:
            for position in range(len(header)):
                row[header[position]] = fields[position]
            if self.options.source is not None:
                row[self.options.source] = path
            reason = self.number_problem(row)
        if reason:
            message = path + ":" + str(number) + ": " + reason
            if not self.options.skip_bad:
                raise DataError(message)
            self.rejects.append(message)
        elif self.picks(row):
            self.rows.append(row)

    def number_problem(self, row):
        for column in self.numeric:
            if row[column] != "" and not is_number(row[column]):
                return "number " + column
        return ""

    def picks(self, row):
        conditions = self.options.conditions
        if not conditions:
            return True
        results = [cond.holds(row[cond.column]) for cond in conditions]
        if self.options.any_condition:
            return any(results)
        return all(results)


# ---------------------------------------------------------------------------
# The result

class ResultRow:
    def __init__(self, keys, values):
        self.keys = keys      # texts of the --by columns
        self.values = values  # exact results, None where there is none


def calculate(options, keys, rows):
    return ResultRow(keys, [calc.result(rows) for calc in options.calculations])


def group_rows(options, rows):
    """One ResultRow for each group, in ascending order of the --by texts."""
    if not options.by:
        return [calculate(options, [], rows)]
    groups = {}
    for row in rows:
        keys = tuple([row[column] for column in options.by])
        if keys not in groups:
            groups[keys] = []
        groups[keys].append(row)
    return [calculate(options, list(keys), groups[keys])
            for keys in sorted(groups)]


def sort_rows(options, rows):
    """Apply --sort, the least important key first (sorting is stable)."""
    names = options.column_names()
    for key in reversed(options.sort_keys):
        column = names.index(key.name)
        if column < len(options.by):
            rows = sorted(rows, key=lambda row: row.keys[column],
                          reverse=key.descending)
        else:
            position = column - len(options.by)
            present = [r for r in rows if r.values[position] is not None]
            missing = [r for r in rows if r.values[position] is None]
            present = sorted(present, key=lambda row: row.values[position],
                             reverse=key.descending)
            rows = present + missing
    return rows


def result_rows(options, rows):
    result = sort_rows(options, group_rows(options, rows))
    if options.top is not None:
        result = result[:options.top]
    if options.total:
        keys = ["TOTAL"] + [""] * (len(options.by) - 1)
        result.append(calculate(options, keys, rows))
    return result


# ---------------------------------------------------------------------------
# Formatting

def format_number(value, places):
    """Round halves away from zero; never print minus zero."""
    scaled = abs(value) * 10 ** places
    rounded = ((2 * scaled.numerator + scaled.denominator)
               // (2 * scaled.denominator))
    digits = str(rounded).zfill(places + 1)
    if places > 0:
        digits = digits[:-places] + "." + digits[-places:]
    if value < 0 and rounded != 0:
        digits = "-" + digits
    return digits


def printed_values(options, row, missing):
    """The calculated cells of a row as texts."""
    cells = []
    for calc, value in zip(options.calculations, row.values):
        if value is None:
            cells.append(missing)
        else:
            places = 0 if calc.whole else options.places
            cells.append(format_number(value, places))
    return cells


def format_text(options, rows):
    header = options.column_names()
    table = [header]
    for row in rows:
        table.append(row.keys + printed_values(options, row, "-"))
    widths = [max([len(line[i]) for line in table])
              for i in range(len(header))]
    table.insert(1, ["-" * width for width in widths])
    lines = []
    for line in table:
        cells = []
        for i in range(len(header)):
            if i < len(options.by):
                cells.append(line[i].ljust(widths[i]))
            else:
                cells.append(line[i].rjust(widths[i]))
        lines.append("  ".join(cells).rstrip(" "))
    return lines


def csv_line(cells):
    quoted = []
    for cell in cells:
        if "," in cell or '"' in cell:
            cell = '"' + cell.replace('"', '""') + '"'
        quoted.append(cell)
    return ",".join(quoted)


def format_csv(options, rows):
    lines = [csv_line(options.column_names())]
    for row in rows:
        lines.append(csv_line(row.keys + printed_values(options, row, "")))
    return lines


def json_string(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def format_json(options, rows):
    if not rows:
        return ["[]"]
    names = options.column_names()
    lines = ["["]
    for number, row in enumerate(rows):
        values = [json_string(key) for key in row.keys]
        values += printed_values(options, row, "null")
        members = [json_string(name) + ": " + value
                   for name, value in zip(names, values)]
        comma = "," if number + 1 < len(rows) else ""
        lines.append("  {" + ", ".join(members) + "}" + comma)
    lines.append("]")
    return lines


def format_result(options, rows):
    if options.format == "csv":
        return format_csv(options, rows)
    if options.format == "json":
        return format_json(options, rows)
    return format_text(options, rows)


# ---------------------------------------------------------------------------
# Writing

def write_file(path, mode, text):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, mode, encoding="utf-8", newline="") as handle:
        handle.write(text)


def text_of(lines):
    return "".join([line + "\n" for line in lines])


def appended_text(path, lines):
    """What --append has to add to path, or None to write it anew."""
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return None
    with open(path, "rb") as handle:
        old = handle.read()
    if old.split(b"\n")[0] != lines[0].encode("utf-8"):
        raise DataError("the header of " + path + " does not fit")
    start = "" if old.endswith(b"\n") else "\n"
    return start + text_of(lines[1:])


def run(options):
    reader = Reader(options)
    for path in input_files(options.inputs):
        reader.read(path)
    rows = result_rows(options, reader.rows)
    lines = format_result(options, rows)

    # Every check comes before the first write.
    addition = None
    if options.append:
        addition = appended_text(options.out, lines)
    if options.rejects is not None:
        write_file(options.rejects, "w", text_of(reader.rejects))
    if options.out is None:
        sys.stdout.write(text_of(lines))
        return
    if addition is None:
        write_file(options.out, "w", text_of(lines))
    else:
        write_file(options.out, "a", addition)
    print(str(len(rows)) + " rows to " + options.out)


def main(args):
    try:
        run(parse_command_line(args))
    except UsageError as error:
        print("csvsum: " + str(error), file=sys.stderr)
        return 2
    except (DataError, OSError) as error:
        print("csvsum: " + str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
