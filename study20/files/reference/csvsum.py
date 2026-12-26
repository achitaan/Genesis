"""csvsum: group and summarise the rows of CSV files."""
import argparse
import csv
import json
import os
import re
import sys
from fractions import Fraction

SCALE = 10 ** 6
DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t", "pipe": "|"}
NUMBER = re.compile(r"[+-]?[0-9]+(\.[0-9]+)?")
OPERATIONS = ("count", "sum", "mean", "min", "max", "distinct")
NUMERIC = ("sum", "mean", "min", "max")


class Problem(Exception):
    """An error in the data; the program ends with status 1."""


def to_scaled(text):
    """A number as a whole count of millionths, or None."""
    if not NUMBER.fullmatch(text):
        return None
    sign = -1 if text[0] == "-" else 1
    whole, _, part = text.lstrip("+-").partition(".")
    return sign * int(whole + part[:6].ljust(6, "0"))


def show_number(value, divisor, places):
    """value / divisor, rounded half away from zero."""
    unit = 10 ** places
    digits = (2 * abs(value) * unit + divisor) // (2 * divisor)
    text = str(digits // unit)
    if places:
        text += "." + str(digits % unit).zfill(places)
    return "-" + text if value < 0 and digits else text


# ---------------------------------------------------------- calculations

class Calc:
    """One --calc option."""

    def __init__(self, text):
        label, equals, rest = text.partition("=")
        if not equals:
            label, rest = None, text
        self.operation, colon, self.column = rest.partition(":")
        if self.operation not in OPERATIONS or label == "":
            raise argparse.ArgumentTypeError("bad calculation " + text)
        if bool(colon) != bool(self.column) or (
                not colon and self.operation != "count"):
            raise argparse.ArgumentTypeError("bad column in " + text)
        self.label = label or rest.replace(":", "_")

    @property
    def is_numeric(self):
        return self.operation in NUMERIC


class Cell:
    """The state of one calculation in one group."""

    def __init__(self, calc):
        self.calc = calc
        self.count = 0
        self.sum = 0
        self.low = None
        self.high = None
        self.seen = set()

    def add(self, row):
        calc = self.calc
        if not calc.column:
            self.count += 1
            return
        text = row[calc.column]
        if text == "":
            return
        self.count += 1
        if calc.operation == "distinct":
            self.seen.add(text)
        elif calc.is_numeric:
            value = to_scaled(text)
            self.sum += value
            self.low = value if self.low is None else min(self.low, value)
            self.high = value if self.high is None else max(self.high, value)

    def result(self):
        """(numerator, denominator), or None if there is no value."""
        operation = self.calc.operation
        if operation == "count":
            return self.count, 1
        if operation == "distinct":
            return len(self.seen), 1
        if operation == "sum":
            return self.sum, SCALE
        if not self.count:
            return None
        if operation == "mean":
            return self.sum, SCALE * self.count
        return (self.low if operation == "min" else self.high), SCALE

    def text(self, places):
        value = self.result()
        if value is None:
            return None
        return show_number(*value, places if self.calc.is_numeric else 0)


# ------------------------------------------------------------ conditions

class Condition:
    """One --where option."""

    def __init__(self, text):
        found = re.fullmatch(r"([^!<>=~]+)(!=|<=|>=|=|<|>|~)(.*)", text)
        if not found:
            raise argparse.ArgumentTypeError("bad condition " + text)
        self.column, self.operator, self.value = found.groups()
        self.is_numeric = self.operator[0] in "<>"
        if self.is_numeric:
            self.limit = to_scaled(self.value)
            if self.limit is None:
                raise argparse.ArgumentTypeError("not a number in " + text)

    def holds(self, row):
        text = row[self.column]
        if self.operator == "=":
            return text == self.value
        if self.operator == "!=":
            return text != self.value
        if self.operator == "~":
            return self.value.lower() in text.lower()
        if text == "":
            return False
        value = to_scaled(text)
        return {"<": value < self.limit, "<=": value <= self.limit,
                ">": value > self.limit, ">=": value >= self.limit
                }[self.operator]


# ----------------------------------------------------------------- input

def walk(folder):
    """The CSV files below folder, as sorted relative paths."""
    found = []
    for name in os.listdir(folder):
        if name.startswith("."):
            continue
        path = os.path.join(folder, name)
        if os.path.isdir(path):
            found += [name + "/" + rest for rest in walk(path)]
        elif name.endswith(".csv"):
            found.append(name)
    return sorted(found)


def find_files(inputs):
    files = {}
    for path in inputs:
        if os.path.isdir(path):
            for rest in walk(path):
                files[path + "/" + rest] = True
        elif os.path.isfile(path):
            files[path] = True
        else:
            raise Problem("cannot find " + path)
    return list(files)


def read_file(path, args, needed):
    """Yield (line number, fields by name or None if the count is wrong)."""
    with open(path, newline="") as handle:
        rows = list(csv.reader(handle, delimiter=DELIMITERS[args.delimiter]))
    if not rows or not rows[0]:
        raise Problem("no header in " + path)
    header = rows[0]
    if len(set(header)) != len(header) or args.source in header:
        raise Problem("column twice in " + path)
    for column in needed:
        if column not in header and column != args.source:
            raise Problem("no column %s in %s" % (column, path))
    for number, fields in enumerate(rows[1:], 2):
        if not fields:
            continue
        if len(fields) != len(header):
            yield number, None
            continue
        row = dict(zip(header, fields))
        if args.source:
            row[args.source] = path
        yield number, row


class Table:
    """The groups, filled row by row."""

    def __init__(self, args):
        self.args = args
        self.groups = {}
        self.total = [Cell(calc) for calc in args.calc]
        self.rejects = []
        if not args.by:
            self.groups[()] = self.total
        users = [c for c in args.where + args.calc if c.is_numeric]
        self.numbers = [user.column for user in users]
        self.needed = args.by + [c.column for c in args.where] + [
            c.column for c in args.calc if c.column]

    def fault(self, row):
        """What is wrong with the row, or None."""
        if row is None:
            return "fields"
        for column in self.numbers:
            if row[column] != "" and to_scaled(row[column]) is None:
                return "number " + column
        return None

    def read(self, path):
        for number, row in read_file(path, self.args, self.needed):
            fault = self.fault(row)
            if fault:
                message = "%s:%d: %s" % (path, number, fault)
                if not self.args.skip_bad:
                    raise Problem(message)
                self.rejects.append(message)
            elif self.wanted(row):
                self.add(row)

    def wanted(self, row):
        if not self.args.where:
            return True
        test = any if self.args.any else all
        return test(condition.holds(row) for condition in self.args.where)

    def add(self, row):
        key = tuple(row[column] for column in self.args.by)
        cells = self.groups.get(key)
        if cells is None:
            cells = [Cell(calc) for calc in self.args.calc]
            self.groups[key] = cells
        for cell in cells:
            cell.add(row)
        if self.args.by:
            for cell in self.total:
                cell.add(row)

    def rows(self):
        """The rows of the result; every value is a text or None."""
        order = sorted(self.groups)
        for column, descending in reversed(self.args.sort):
            order = self.sort(order, column, descending)
        if self.args.top is not None:
            order = order[:self.args.top]
        places = self.args.places
        rows = [list(key) + [c.text(places) for c in self.groups[key]]
                for key in order]
        if self.args.total:
            first = ["TOTAL"] + [""] * (len(self.args.by) - 1)
            rows.append(first + [c.text(places) for c in self.total])
        return rows

    def sort(self, keys, column, descending):
        if column in self.args.by:
            index = self.args.by.index(column)
            return sorted(keys, key=lambda k: k[index], reverse=descending)
        index = [calc.label for calc in self.args.calc].index(column)
        values = {key: self.groups[key][index].result() for key in keys}
        present = [key for key in keys if values[key] is not None]
        present.sort(key=lambda k: Fraction(*values[k]), reverse=descending)
        return present + [key for key in keys if values[key] is None]


# ---------------------------------------------------------------- output

def csv_line(fields):
    texts = []
    for field in fields:
        field = field or ""
        if "," in field or '"' in field:
            field = '"' + field.replace('"', '""') + '"'
        texts.append(field)
    return ",".join(texts)


def format_csv(columns, rows, _):
    return [csv_line(columns)] + [csv_line(row) for row in rows]


def format_json(columns, rows, texts):
    objects = []
    for row in rows:
        parts = []
        for index, (column, value) in enumerate(zip(columns, row)):
            if index < texts:
                value = json.dumps(value)
            parts.append("%s: %s" % (json.dumps(column), value or "null"))
        objects.append("  {" + ", ".join(parts) + "}")
    if not objects:
        return ["[]"]
    return ["["] + ",\n".join(objects).split("\n") + ["]"]


def format_text(columns, rows, texts):
    table = [columns] + [["-" if v is None else v for v in r] for r in rows]
    widths = [max(len(row[i]) for row in table) for i in range(len(columns))]
    table.insert(1, ["-" * width for width in widths])
    return ["  ".join(v.ljust(w) if i < texts else v.rjust(w)
                      for i, (v, w) in enumerate(zip(row, widths))).rstrip()
            for row in table]


FORMATS = {"text": format_text, "csv": format_csv, "json": format_json}


def write_file(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="") as handle:
        handle.write(text)


def appended(path, lines):
    """The new contents of a CSV file that gets more rows."""
    old = ""
    if os.path.isfile(path):
        with open(path, newline="") as handle:
            old = handle.read()
    if not old:
        return lines
    present = old.split("\n")
    if present[-1] == "":
        present.pop()
    if present[0] != lines[0]:
        raise Problem("other columns in " + path)
    return present + lines[1:]


# ---------------------------------------------------------- command line

def whole(text):
    if not re.fullmatch("[0-9]+", text):
        raise argparse.ArgumentTypeError("not a whole number: " + text)
    return int(text)


def sort_key(text):
    name, colon, direction = text.partition(":")
    if colon and direction not in ("asc", "desc"):
        raise argparse.ArgumentTypeError("bad sort key " + text)
    return name, direction == "desc"


def parse(argv):
    parser = argparse.ArgumentParser(prog="csvsum", allow_abbrev=False)
    parser.add_argument("input", nargs="+")
    parser.add_argument("--by", action="append", default=[])
    parser.add_argument("--calc", action="append", type=Calc)
    parser.add_argument("--where", action="append", type=Condition, default=[])
    parser.add_argument("--any", action="store_true")
    parser.add_argument("--sort", action="append", type=sort_key, default=[])
    parser.add_argument("--top", type=whole)
    parser.add_argument("--total", action="store_true")
    parser.add_argument("--places", type=whole, default=2)
    parser.add_argument("--delimiter", choices=DELIMITERS, default="comma")
    parser.add_argument("--source")
    parser.add_argument("--skip-bad", action="store_true")
    parser.add_argument("--rejects")
    parser.add_argument("--format", choices=FORMATS, default="text")
    parser.add_argument("--out")
    parser.add_argument("--append", action="store_true")
    args = parser.parse_args(argv)
    args.calc = args.calc or [Calc("count")]
    args.columns = args.by + [calc.label for calc in args.calc]
    if len(set(args.columns)) != len(args.columns):
        parser.error("the result would have a column twice")
    if any(name not in args.columns for name, _ in args.sort):
        parser.error("--sort needs a column of the result")
    if args.places > 6:
        parser.error("--places is at most 6")
    if args.total and not args.by:
        parser.error("--total needs --by")
    if args.rejects and not args.skip_bad:
        parser.error("--rejects needs --skip-bad")
    if args.append and not (args.out and args.format == "csv"):
        parser.error("--append needs --out and --format csv")
    return args


def main():
    args = parse(sys.argv[1:])
    try:
        table = Table(args)
        for path in find_files(args.input):
            table.read(path)
        rows = table.rows()
        lines = FORMATS[args.format](args.columns, rows, len(args.by))
        if args.append:
            lines = appended(args.out, lines)
    except Problem as problem:
        print("csvsum: %s" % problem, file=sys.stderr)
        return 1
    if args.rejects:
        write_file(args.rejects, "".join(r + "\n" for r in table.rejects))
    text = "\n".join(lines) + "\n"
    if args.out:
        write_file(args.out, text)
        print("%d rows to %s" % (len(rows), args.out))
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
