#!/usr/bin/env python3
"""csvsum - group and summarise the rows of CSV files."""

import os
import re
import sys
from dataclasses import dataclass
from fractions import Fraction

DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t", "pipe": "|"}
FORMATS = ("text", "csv", "json")
NUMERIC_KINDS = ("sum", "mean", "min", "max")
ENCODING = {"encoding": "utf-8", "errors": "surrogateescape"}
NUMBER = re.compile(r"[+-]?[0-9]+(\.[0-9]+)?")
QUOTED_FIELD = re.compile(r'"((?:[^"]|"")*)"')


class UsageError(Exception):
    """The command line is wrong (exit status 2)."""


class CsvsumError(Exception):
    """Something else is wrong (exit status 1)."""


# ---------------------------------------------------------------- command line

@dataclass
class Calc:
    label: str
    kind: str    # "count", "distinct" or one of NUMERIC_KINDS
    column: str  # None for a plain count


@dataclass
class Condition:
    column: str
    operator: str
    value: str

    @property
    def numeric(self):
        return self.operator[0] in "<>"


def parse_calc(text):
    label, equals, op = text.partition("=")
    if not equals:
        label, op = None, text
    elif not label:
        raise UsageError(f"empty label in {text!r}")
    kind, colon, column = op.partition(":")
    valid = (op == "count"
             or (kind in ("count", "distinct") + NUMERIC_KINDS and colon and column))
    if not valid:
        raise UsageError(f"bad calculation {text!r}")
    if label is None:
        label = op.replace(":", "_", 1)
    return Calc(label, kind, column if colon else None)


def parse_condition(text):
    found = re.match(r"([^!<>=~]+)(!=|<=|>=|=|<|>|~)(.*)", text, re.DOTALL)
    if not found:
        raise UsageError(f"bad condition {text!r}")
    condition = Condition(*found.groups())
    if condition.numeric and not NUMBER.fullmatch(condition.value):
        raise UsageError(f"not a number in {text!r}")
    return condition


def parse_sort(text):
    """Return (column name, descending)."""
    name, colon, direction = text.partition(":")
    if colon and direction not in ("asc", "desc"):
        raise UsageError(f"bad direction in {text!r}")
    return name, direction == "desc"


def parse_whole(text):
    if not re.fullmatch("[0-9]+", text):
        raise UsageError(f"not a whole number: {text!r}")
    return int(text)


def parse_places(text):
    places = parse_whole(text)
    if places > 6:
        raise UsageError("at most 6 places")
    return places


def one_of(choices):
    def parse(text):
        if text not in choices:
            raise UsageError(f"bad value {text!r}")
        return text
    return parse


FLAGS = ("--any", "--total", "--skip-bad", "--append")
REPEATABLE = {
    "--by": str,
    "--calc": parse_calc,
    "--where": parse_condition,
    "--sort": parse_sort,
}
SINGLE = {
    "--top": parse_whole,
    "--places": parse_places,
    "--delimiter": one_of(DELIMITERS),
    "--source": str,
    "--rejects": str,
    "--format": one_of(FORMATS),
    "--out": str,
}


def parse_command_line(argv):
    """Return (options, inputs); options maps names to parsed values."""
    options = {name: [] for name in REPEATABLE}
    inputs = []
    words = iter(argv)
    for word in words:
        if not word.startswith("-"):
            inputs.append(word)
        elif word in FLAGS:
            options[word] = True
        elif word in REPEATABLE or word in SINGLE:
            value = next(words, None)
            if value is None or value.startswith("-"):
                raise UsageError(f"{word} needs a value")
            if word in REPEATABLE:
                options[word].append(REPEATABLE[word](value))
            else:
                options[word] = SINGLE[word](value)
        else:
            raise UsageError(f"unknown option {word}")

    if not inputs:
        raise UsageError("no INPUT")
    if "--total" in options and not options["--by"]:
        raise UsageError("--total needs --by")
    if "--rejects" in options and "--skip-bad" not in options:
        raise UsageError("--rejects needs --skip-bad")
    if "--append" in options and ("--out" not in options
                                  or options.get("--format") != "csv"):
        raise UsageError("--append needs --out and --format csv")

    if not options["--calc"]:
        options["--calc"] = [parse_calc("count")]
    names = options["--by"] + [calc.label for calc in options["--calc"]]
    if len(set(names)) != len(names):
        raise UsageError("two result columns with the same name")
    for name, _ in options["--sort"]:
        if name not in names:
            raise UsageError(f"--sort {name}: no such result column")
    return options, inputs


# ---------------------------------------------------------------- input

def find_files(inputs):
    """The paths of all files to read, each file once."""
    paths = []
    for entry in inputs:
        if os.path.isdir(entry):
            found = []
            for folder, subfolders, names in os.walk(entry):
                subfolders[:] = [d for d in subfolders if not d.startswith(".")]
                for name in names:
                    path = os.path.join(folder, name)
                    if (name.endswith(".csv") and not name.startswith(".")
                            and os.path.isfile(path)):
                        found.append(os.path.relpath(path, entry))
            paths.extend(f"{entry}/{relative}" for relative in sorted(found))
        elif os.path.exists(entry):
            paths.append(entry)
        else:
            raise CsvsumError(f"{entry} does not exist")
    unique = {}
    for path in paths:
        unique.setdefault(os.path.realpath(path), path)
    return list(unique.values())


def split_fields(line, delimiter):
    fields = []
    position = 0
    while True:
        quoted = QUOTED_FIELD.match(line, position)
        if quoted:
            fields.append(quoted.group(1).replace('""', '"'))
            end = quoted.end()
        else:
            end = line.find(delimiter, position)
            if end < 0:
                end = len(line)
            fields.append(line[position:end])
        if end >= len(line):
            return fields
        position = end + 1


def read_lines(path):
    with open(path, newline="", **ENCODING) as file:
        lines = file.read().split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def bad_reason(header, fields, numeric_columns):
    """Why the row is bad, or None."""
    if len(fields) != len(header):
        return "fields"
    row = dict(zip(header, fields))
    for column in numeric_columns:
        if row[column] and not NUMBER.fullmatch(row[column]):
            return f"number {column}"
    return None


def read_rows(options, inputs):
    """Return (rows as dicts, list of bad-row lines)."""
    delimiter = DELIMITERS[options.get("--delimiter", "comma")]
    source = options.get("--source")
    conditions, calcs = options["--where"], options["--calc"]
    needed = (options["--by"] + [c.column for c in conditions]
              + [c.column for c in calcs if c.column is not None])
    numeric = ([c.column for c in conditions if c.numeric]
               + [c.column for c in calcs if c.kind in NUMERIC_KINDS])
    rows, rejects = [], []
    for path in find_files(inputs):
        lines = read_lines(path)
        if not lines or not lines[0]:
            raise CsvsumError(f"{path} has no header")
        header = split_fields(lines[0], delimiter)
        if len(set(header)) != len(header):
            raise CsvsumError(f"{path}: a column name is there twice")
        columns = set(header)
        if source is not None:
            if source in columns:
                raise CsvsumError(f"{path} already has a column {source}")
            columns.add(source)
        for column in needed:
            if column not in columns:
                raise CsvsumError(f"{path} has no column {column}")
        for number, line in enumerate(lines[1:], 2):
            if not line:
                continue
            fields = split_fields(line, delimiter)
            names = header
            if source is not None and len(fields) == len(header):
                names, fields = header + [source], fields + [path]
            reason = bad_reason(names, fields, numeric)
            if reason is None:
                rows.append(dict(zip(names, fields)))
            elif "--skip-bad" in options:
                rejects.append(f"{path}:{number}: {reason}")
            else:
                raise CsvsumError(f"bad row {path}:{number}: {reason}")
    return rows, rejects


# ---------------------------------------------------------------- computing

def holds(condition, row):
    field = row[condition.column]
    operator, value = condition.operator, condition.value
    if operator == "=":
        return field == value
    if operator == "!=":
        return field != value
    if operator == "~":
        return value.lower() in field.lower()
    if not field:
        return False
    left, right = Fraction(field), Fraction(value)
    return {"<": left < right, "<=": left <= right,
            ">": left > right, ">=": left >= right}[operator]


def calculate(calc, rows):
    """An int for counts, else a Fraction or None."""
    if calc.column is None:
        return len(rows)
    texts = [row[calc.column] for row in rows if row[calc.column]]
    if calc.kind == "count":
        return len(texts)
    if calc.kind == "distinct":
        return len(set(texts))
    numbers = [Fraction(text) for text in texts]
    if calc.kind == "sum":
        return sum(numbers, Fraction(0))
    if not numbers:
        return None
    if calc.kind == "mean":
        return sum(numbers) / len(numbers)
    return min(numbers) if calc.kind == "min" else max(numbers)


def build_table(options, rows):
    """Return the result rows: --by texts followed by calculation values."""
    conditions, by, calcs = options["--where"], options["--by"], options["--calc"]
    if conditions:
        test = any if "--any" in options else all
        rows = [row for row in rows if test(holds(c, row) for c in conditions)]

    groups = {} if by else {(): []}
    for row in rows:
        groups.setdefault(tuple(row[column] for column in by), []).append(row)

    def result_row(key, group):
        return list(key) + [calculate(calc, group) for calc in calcs]

    table = [result_row(key, groups[key]) for key in sorted(groups)]

    # Stable sorts, the least important first; rows without a result go last.
    names = by + [calc.label for calc in calcs]
    for name, descending in reversed(options["--sort"]):
        index = names.index(name)
        present = [line for line in table if line[index] is not None]
        present.sort(key=lambda line: line[index], reverse=descending)
        table = present + [line for line in table if line[index] is None]

    if "--top" in options:
        table = table[:options["--top"]]
    if "--total" in options:
        key = ["TOTAL"] + [""] * (len(by) - 1)
        table.append(result_row(key, rows))
    return table


# ---------------------------------------------------------------- output

def format_number(value, places):
    """Round halves away from zero; never prints minus zero."""
    scale = 10 ** places
    units = int(abs(value) * scale + Fraction(1, 2))
    sign = "-" if value < 0 and units else ""
    whole, part = divmod(units, scale)
    return f"{sign}{whole}.{part:0{places}d}" if places else f"{sign}{whole}"


def format_cells(table, options):
    """Turn every value into text; None stays None."""
    places = options.get("--places", 2)

    def cell(value):
        if value is None or isinstance(value, str):
            return value
        if isinstance(value, int):
            return str(value)
        return format_number(value, places)

    return [[cell(value) for value in line] for line in table]


def render_text(header, cells, key_count):
    lines = [["-" if value is None else value for value in line] for line in cells]
    widths = [max(map(len, column)) for column in zip(header, *lines)]
    dashes = ["-" * width for width in widths]
    result = []
    for line in [header, dashes] + lines:
        padded = [value.ljust(width) if index < key_count else value.rjust(width)
                  for index, (value, width) in enumerate(zip(line, widths))]
        result.append("  ".join(padded).rstrip(" "))
    return result


def csv_line(values):
    fields = []
    for value in values:
        value = value or ""
        if "," in value or '"' in value:
            value = '"' + value.replace('"', '""') + '"'
        fields.append(value)
    return ",".join(fields)


def json_string(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def render_json(header, cells, key_count):
    if not cells:
        return ["[]"]
    objects = []
    for line in cells:
        members = []
        for index, (name, value) in enumerate(zip(header, line)):
            if value is None:
                value = "null"
            elif index < key_count:
                value = json_string(value)
            members.append(f"{json_string(name)}: {value}")
        objects.append("  {" + ", ".join(members) + "}")
    return ["["] + [o + "," for o in objects[:-1]] + [objects[-1], "]"]


def check_writable(path):
    """Fail early if path cannot become a file."""
    if os.path.isdir(path):
        raise CsvsumError(f"{path} is a folder")
    parent = os.path.dirname(path)
    while parent and parent != os.path.dirname(parent):
        if os.path.exists(parent) and not os.path.isdir(parent):
            raise CsvsumError(f"{parent} is not a folder")
        parent = os.path.dirname(parent)


def write_file(path, text, mode="w"):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, mode, newline="", **ENCODING) as file:
        file.write(text)


def joined(lines):
    return "".join(line + "\n" for line in lines)


def prepare_output(options, header, cells):
    """Return (text for stdout, (path, text, mode) for --out or None)."""
    key_count = len(options["--by"])
    kind = options.get("--format", "text")
    if kind == "text":
        lines = render_text(header, cells, key_count)
    elif kind == "csv":
        lines = [csv_line(header)] + [csv_line(line) for line in cells]
    else:
        lines = render_json(header, cells, key_count)

    path = options.get("--out")
    if path is None:
        return joined(lines), None
    check_writable(path)
    write = (path, joined(lines), "w")
    if "--append" in options and os.path.exists(path) and os.path.getsize(path):
        with open(path, newline="", **ENCODING) as file:
            old = file.read()
        if old.split("\n")[0] != lines[0]:
            raise CsvsumError(f"{path} has another first line")
        added = joined(lines[1:])
        if added and not old.endswith("\n"):
            added = "\n" + added
        write = (path, added, "a")
    return f"{len(cells)} rows to {path}\n", write


def run(argv):
    options, inputs = parse_command_line(argv)
    rows, rejects = read_rows(options, inputs)
    header = options["--by"] + [calc.label for calc in options["--calc"]]
    cells = format_cells(build_table(options, rows), options)

    # Everything is checked before the first file is written.
    message, write = prepare_output(options, header, cells)
    rejects_path = options.get("--rejects")
    if rejects_path is not None:
        check_writable(rejects_path)
        write_file(rejects_path, joined(rejects))
    if write:
        write_file(*write)
    sys.stdout.write(message)


def main(argv):
    sys.stdout.reconfigure(newline="\n", **ENCODING)
    try:
        run(argv)
    except UsageError as error:
        print(f"csvsum: {error}", file=sys.stderr)
        return 2
    except (CsvsumError, OSError) as error:
        print(f"csvsum: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
