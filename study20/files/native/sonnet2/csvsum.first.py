#!/usr/bin/env python3
"""csvsum: group and summarise the rows of CSV files."""
import os
import re
import sys

NUMBER_RE = re.compile(r"([+-]?)([0-9]+)(\.([0-9]+))?")
DIGITS_RE = re.compile(r"[0-9]+")

SCALE_DIGITS = 6
DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t", "pipe": "|"}
FORMATS = ["text", "csv", "json"]
NUMERIC_CONDITIONS = ["<", "<=", ">", ">="]
NUMERIC_CALCS = ["sum", "mean", "min", "max"]
COLUMN_CALCS = ["count", "sum", "mean", "min", "max", "distinct"]
VALUE_OPTIONS = ["--by", "--calc", "--where", "--sort", "--top", "--places",
                 "--delimiter", "--source", "--rejects", "--format", "--out"]


class UsageError(Exception):
    pass


class DataError(Exception):
    pass


# ---- numbers ----------------------------------------------------------------

class Number:
    """An exact decimal number: units divided by ten to the power of digits."""

    def __init__(self, units, digits):
        self.units = units
        self.digits = digits


def parse_number(text):
    """The Number written in text, with at least SCALE_DIGITS digits, or None."""
    match = NUMBER_RE.fullmatch(text)
    if match is None:
        return None
    fraction = match.group(4) or ""
    if len(fraction) < SCALE_DIGITS:
        fraction += "0" * (SCALE_DIGITS - len(fraction))
    units = int(match.group(2) + fraction)
    if match.group(1) == "-":
        units = -units
    return Number(units, len(fraction))


def scaled(text):
    """A number of a file as a whole number of millionths."""
    number = parse_number(text)
    return number.units // 10 ** (number.digits - SCALE_DIGITS)


def format_ratio(numerator, denominator, places):
    """numerator / denominator, rounded half away from zero; denominator > 0."""
    power = 10 ** places
    rounded = (2 * abs(numerator) * power + denominator) // (2 * denominator)
    text = str(rounded // power)
    if places > 0:
        text += "." + str(rounded % power).rjust(places, "0")
    if numerator < 0 and rounded != 0:
        text = "-" + text
    return text


# ---- command line -----------------------------------------------------------

class Condition:
    def __init__(self, column, operator, value):
        self.column = column
        self.operator = operator
        self.value = value

    def numeric(self):
        return self.operator in NUMERIC_CONDITIONS

    def holds(self, field):
        if self.operator == "=":
            return field == self.value
        if self.operator == "!=":
            return field != self.value
        if self.operator == "~":
            return self.value.lower() in field.lower()
        if field == "":
            return False
        left = parse_number(field)
        right = parse_number(self.value)
        digits = max(left.digits, right.digits)
        a = left.units * 10 ** (digits - left.digits)
        b = right.units * 10 ** (digits - right.digits)
        if self.operator == "<":
            return a < b
        if self.operator == "<=":
            return a <= b
        if self.operator == ">":
            return a > b
        return a >= b


class Calc:
    def __init__(self, label, kind, column):
        self.label = label
        self.kind = kind
        self.column = column


class SortKey:
    def __init__(self, name, descending):
        self.name = name
        self.descending = descending


class Options:
    def __init__(self):
        self.inputs = []
        self.by = []
        self.calcs = []
        self.conditions = []
        self.any = False
        self.sorts = []
        self.top = -1
        self.total = False
        self.places = 2
        self.delimiter = ","
        self.source = None
        self.skip_bad = False
        self.rejects = None
        self.format = "text"
        self.out = None
        self.append = False


def parse_condition(text):
    start = -1
    for index, char in enumerate(text):
        if char in "!<>=~":
            start = index
            break
    if start <= 0:
        raise UsageError("bad condition: " + text)
    operator = text[start:start + 2]
    if operator not in ("!=", "<=", ">="):
        operator = text[start]
        if operator == "!":
            raise UsageError("bad condition: " + text)
    condition = Condition(text[:start], operator, text[start + len(operator):])
    if condition.numeric() and parse_number(condition.value) is None:
        raise UsageError("not a number in condition: " + text)
    return condition


def parse_calc(text):
    label, equals, operation = text.partition("=")
    if not equals:
        operation = text
        label = text.replace(":", "_", 1)
    elif not label:
        raise UsageError("empty label: " + text)
    kind, colon, column = operation.partition(":")
    valid = (kind in COLUMN_CALCS and column != "") if colon else kind == "count"
    if not valid:
        raise UsageError("bad calculation: " + text)
    return Calc(label, kind, column)


def parse_sort(text):
    name, colon, direction = text.partition(":")
    if colon and direction not in ("asc", "desc"):
        raise UsageError("bad direction: " + text)
    return SortKey(name, direction == "desc")


def parse_count(text):
    if DIGITS_RE.fullmatch(text) is None:
        raise UsageError("not a whole number: " + text)
    return int(text)


def set_option(opts, name, value):
    if name == "--by":
        opts.by.append(value)
    elif name == "--calc":
        opts.calcs.append(parse_calc(value))
    elif name == "--where":
        opts.conditions.append(parse_condition(value))
    elif name == "--sort":
        opts.sorts.append(parse_sort(value))
    elif name == "--top":
        opts.top = parse_count(value)
    elif name == "--places":
        opts.places = parse_count(value)
        if opts.places > SCALE_DIGITS:
            raise UsageError("too many places")
    elif name == "--delimiter":
        if value not in DELIMITERS:
            raise UsageError("unknown delimiter: " + value)
        opts.delimiter = DELIMITERS[value]
    elif name == "--source":
        opts.source = value
    elif name == "--rejects":
        opts.rejects = value
    elif name == "--format":
        if value not in FORMATS:
            raise UsageError("unknown format: " + value)
        opts.format = value
    else:
        opts.out = value


def result_names(opts):
    return opts.by + [calc.label for calc in opts.calcs]


def parse_args(args):
    opts = Options()
    positions = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--any":
            opts.any = True
        elif arg == "--total":
            opts.total = True
        elif arg == "--skip-bad":
            opts.skip_bad = True
        elif arg == "--append":
            opts.append = True
        elif arg in VALUE_OPTIONS:
            i += 1
            if i >= len(args) or args[i].startswith("-"):
                raise UsageError("missing value for " + arg)
            set_option(opts, arg, args[i])
        elif arg.startswith("-"):
            raise UsageError("unknown option: " + arg)
        else:
            positions.append(i)
            opts.inputs.append(arg)
        i += 1
    if not opts.inputs:
        raise UsageError("no INPUT given")
    if positions[-1] - positions[0] != len(positions) - 1:
        raise UsageError("the INPUTs must stand together")
    check_options(opts)
    return opts


def check_options(opts):
    if not opts.calcs:
        opts.calcs.append(Calc("count", "count", ""))
    names = result_names(opts)
    if len(set(names)) != len(names):
        raise UsageError("two result columns have the same name")
    for sort in opts.sorts:
        if sort.name not in names:
            raise UsageError("not a result column: " + sort.name)
    if opts.total and not opts.by:
        raise UsageError("--total needs --by")
    if opts.rejects is not None and not opts.skip_bad:
        raise UsageError("--rejects needs --skip-bad")
    if opts.append and (opts.out is None or opts.format != "csv"):
        raise UsageError("--append needs --out and --format csv")


# ---- reading ----------------------------------------------------------------

def read_text(path):
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        raise DataError("cannot read " + path)
    return data.decode("utf-8", "surrogateescape")


def split_lines(text):
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def split_fields(line, delimiter):
    fields = []
    position = 0
    length = len(line)
    while True:
        if position < length and line[position] == '"':
            position += 1
            parts = []
            while position < length:
                if line[position] != '"':
                    parts.append(line[position])
                    position += 1
                elif position + 1 < length and line[position + 1] == '"':
                    parts.append('"')
                    position += 2
                else:
                    position += 1
                    break
            fields.append("".join(parts))
        else:
            end = line.find(delimiter, position)
            if end < 0:
                end = length
            fields.append(line[position:end])
            position = end
        if position >= length:
            return fields
        position += 1


def walk_folder(folder):
    """The paths below folder, relative to it, sorted; hidden names are left out."""
    found = []
    pending = [""]
    while pending:
        rel = pending.pop()
        here = os.path.join(folder, rel) if rel else folder
        for name in os.listdir(here):
            if name.startswith("."):
                continue
            child = rel + "/" + name if rel else name
            full = os.path.join(folder, child)
            if os.path.isdir(full):
                pending.append(child)
            elif os.path.isfile(full):
                found.append(child)
    found.sort()
    return found


def find_inputs(inputs):
    candidates = []
    for item in inputs:
        if os.path.isdir(item):
            for rel in walk_folder(item):
                if rel.endswith(".csv"):
                    candidates.append(os.path.join(item, rel))
        elif os.path.exists(item):
            candidates.append(item)
        else:
            raise DataError("no such input: " + item)
    paths = []
    seen = set()
    for path in candidates:
        key = os.path.realpath(path)
        if key not in seen:
            seen.add(key)
            paths.append(path)
    return paths


def bad_reason(row, opts):
    """Why a row with the right number of fields is bad, or an empty text."""
    columns = [c.column for c in opts.conditions if c.numeric()]
    columns += [c.column for c in opts.calcs if c.kind in NUMERIC_CALCS]
    for column in columns:
        text = row[column]
        if text != "" and NUMBER_RE.fullmatch(text) is None:
            return "number " + column
    return ""


def picked(row, opts):
    if not opts.conditions:
        return True
    results = [c.holds(row[c.column]) for c in opts.conditions]
    if opts.any:
        return any(results)
    return all(results)


def check_header(header, path, opts):
    if len(set(header)) != len(header):
        raise DataError(path + ": a column name appears twice")
    columns = set(header)
    if opts.source is not None:
        if opts.source in columns:
            raise DataError(path + ": already has the column " + opts.source)
        columns.add(opts.source)
    needed = opts.by + [c.column for c in opts.conditions]
    needed += [c.column for c in opts.calcs if c.column != ""]
    for column in needed:
        if column not in columns:
            raise DataError(path + ": no column " + column)


class Data:
    def __init__(self):
        self.rows = []
        self.rejects = []


def read_file(path, opts, data):
    lines = split_lines(read_text(path))
    if not lines or lines[0] == "":
        raise DataError(path + ": the file is empty")
    header = split_fields(lines[0], opts.delimiter)
    check_header(header, path, opts)
    for index in range(1, len(lines)):
        line = lines[index]
        if line == "":
            continue
        fields = split_fields(line, opts.delimiter)
        row = {}
        reason = "fields"
        if len(fields) == len(header):
            for name, field in zip(header, fields):
                row[name] = field
            if opts.source is not None:
                row[opts.source] = path
            reason = bad_reason(row, opts)
        if reason:
            where = "%s:%d: %s" % (path, index + 1, reason)
            if not opts.skip_bad:
                raise DataError("bad row: " + where)
            data.rejects.append(where + "\n")
        elif picked(row, opts):
            data.rows.append(row)


# ---- summarising ------------------------------------------------------------

class Result:
    """One calculated value: its printed text and what it is ordered by."""

    def __init__(self, present, major, minor, text):
        self.present = present
        self.major = major
        self.minor = minor
        self.text = text


def ratio_result(numerator, count, places):
    """numerator millionths divided by count."""
    major = numerator // count
    minor = (numerator - major * count) * 1000000000000 // count
    text = format_ratio(numerator, count * 10 ** SCALE_DIGITS, places)
    return Result(True, major, minor, text)


def calculate(calc, rows, places):
    if calc.kind == "count" or calc.kind == "distinct":
        if calc.column == "":
            number = len(rows)
        else:
            texts = [row[calc.column] for row in rows if row[calc.column] != ""]
            number = len(set(texts)) if calc.kind == "distinct" else len(texts)
        return Result(True, number, 0, str(number))
    values = [scaled(row[calc.column]) for row in rows if row[calc.column] != ""]
    if calc.kind == "sum":
        return ratio_result(sum(values), 1, places)
    if not values:
        return Result(False, 0, 0, "")
    if calc.kind == "mean":
        return ratio_result(sum(values), len(values), places)
    if calc.kind == "min":
        return ratio_result(min(values), 1, places)
    return ratio_result(max(values), 1, places)


class Line:
    """One row of the result."""

    def __init__(self, keys, results):
        self.keys = keys
        self.results = results


def summarise(rows, opts):
    groups = {}
    for row in rows:
        key = tuple([row[column] for column in opts.by])
        if key not in groups:
            groups[key] = []
        groups[key].append(row)
    if not opts.by:
        groups[tuple([])] = rows
    lines = []
    for key in sorted(groups):
        results = [calculate(calc, groups[key], opts.places) for calc in opts.calcs]
        lines.append(Line(list(key), results))
    return lines


def sort_lines(lines, opts):
    """Stable sorts from the least important key to the most important one."""
    for sort in reversed(opts.sorts):
        if sort.name in opts.by:
            column = opts.by.index(sort.name)
            lines.sort(key=lambda line: line.keys[column], reverse=sort.descending)
        else:
            column = [c.label for c in opts.calcs].index(sort.name)
            present = [line for line in lines if line.results[column].present]
            missing = [line for line in lines if not line.results[column].present]
            present.sort(key=lambda line: (line.results[column].major, line.results[column].minor),
                         reverse=sort.descending)
            lines = present + missing
    return lines


def total_line(rows, opts):
    keys = ["TOTAL"] + [""] * (len(opts.by) - 1)
    return Line(keys, [calculate(calc, rows, opts.places) for calc in opts.calcs])


# ---- output -----------------------------------------------------------------

def csv_line(fields):
    quoted = []
    for field in fields:
        if "," in field or '"' in field:
            field = '"' + field.replace('"', '""') + '"'
        quoted.append(field)
    return ",".join(quoted)


def json_string(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def render_csv(names, lines):
    out = [csv_line(names)]
    for line in lines:
        out.append(csv_line(line.keys + [r.text for r in line.results]))
    return out


def render_json(names, lines):
    if not lines:
        return ["[]"]
    objects = []
    for line in lines:
        values = [json_string(key) for key in line.keys]
        values += [r.text if r.present else "null" for r in line.results]
        members = [json_string(name) + ": " + value for name, value in zip(names, values)]
        objects.append("  {" + ", ".join(members) + "}")
    return ["["] + [text + "," for text in objects[:-1]] + [objects[-1], "]"]


def render_text(names, lines, key_count):
    table = [names]
    for line in lines:
        table.append(line.keys + [r.text if r.present else "-" for r in line.results])
    widths = [max([len(cells[i]) for cells in table]) for i in range(len(names))]
    table.insert(1, ["-" * width for width in widths])
    out = []
    for cells in table:
        padded = []
        for i, cell in enumerate(cells):
            if i < key_count:
                padded.append(cell.ljust(widths[i]))
            else:
                padded.append(cell.rjust(widths[i]))
        out.append("  ".join(padded).rstrip(" "))
    return out


def render(opts, lines):
    names = result_names(opts)
    if opts.format == "csv":
        return render_csv(names, lines)
    if opts.format == "json":
        return render_json(names, lines)
    return render_text(names, lines, len(opts.by))


def check_writable(path):
    """Fail early, before anything is changed, if path cannot be a file."""
    if path == "" or os.path.isdir(path):
        raise DataError("cannot write " + path)
    parent = os.path.dirname(path)
    while parent and not os.path.exists(parent):
        parent = os.path.dirname(parent)
    if parent and not os.path.isdir(parent):
        raise DataError("not a folder: " + parent)


def write_file(path, text, mode):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, mode) as f:
        f.write(text.encode("utf-8", "surrogateescape"))


def appended_text(opts, output):
    """The text to add to the existing file, or an empty text to write it anew."""
    if not opts.append or not os.path.isfile(opts.out):
        return ""
    old = read_text(opts.out)
    if old == "":
        return ""
    if old.split("\n")[0] != output[0]:
        raise DataError(opts.out + ": the first line does not fit")
    text = "".join([line + "\n" for line in output[1:]])
    if not old.endswith("\n"):
        text = "\n" + text
    return text


def emit(opts, output, row_count, rejects):
    if opts.rejects is not None:
        check_writable(opts.rejects)
    addition = ""
    if opts.out is not None:
        check_writable(opts.out)
        addition = appended_text(opts, output)
    if opts.rejects is not None:
        write_file(opts.rejects, "".join(rejects), "wb")
    text = "".join([line + "\n" for line in output])
    if opts.out is None:
        sys.stdout.buffer.write(text.encode("utf-8", "surrogateescape"))
        return
    if addition:
        with open(opts.out, "ab") as f:
            f.write(addition.encode("utf-8", "surrogateescape"))
    else:
        write_file(opts.out, text, "wb")
    print("%d rows to %s" % (row_count, opts.out))


def run(args):
    opts = parse_args(args)
    data = Data()
    for path in find_inputs(opts.inputs):
        read_file(path, opts, data)
    lines = sort_lines(summarise(data.rows, opts), opts)
    if opts.top >= 0:
        lines = lines[:opts.top]
    if opts.total:
        lines.append(total_line(data.rows, opts))
    emit(opts, render(opts, lines), len(lines), data.rejects)


def main():
    try:
        run(sys.argv[1:])
    except UsageError as error:
        print("csvsum: " + str(error), file=sys.stderr)
        return 2
    except (DataError, OSError) as error:
        print("csvsum: " + str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
