"""Keep data and templates of texts, and fill the templates with the data."""

import sys

LARGEST_NUMBER = 999999999999
LONGEST_TEXT = 10000
MOST_STEPS = 100000
MOST_CALLS = 40
LARGEST_POSITION = 9999

COMMANDS = ["data", "set", "drop", "print", "template", "render", "show", "calls"]
BLOCK_COMMANDS = ["data", "template"]
RESERVED_WORDS = ["and", "or", "not", "in"]

# The kinds of values.
NOTHING = "nothing"
NUMBER = "number"
TEXT = "text"
LIST = "list"
RECORD = "record"

# How many ARGs every filter needs.
FILTERS = {
    "upper": 0, "lower": 0, "size": 0, "money": 0, "first": 0, "last": 0,
    "sort": 0, "min": 0, "max": 0, "sum": 0, "keys": 0,
    "pad": 1, "right": 1, "cut": 1, "join": 1, "split": 1,
    "by": 1, "pick": 1, "where": 2, "group": 1, "default": 1, "replace": 2,
}

# How strongly the operators hold their operands; a filter is the weakest.
FILTER_LEVEL = 0
OR_LEVEL = 1
NOT_LEVEL = 3
COMPARE_LEVEL = 4
MINUS_LEVEL = 8
PRIMARY_LEVEL = 9
LEVELS = {
    "or": OR_LEVEL, "and": 2,
    "=": COMPARE_LEVEL, "!=": COMPARE_LEVEL, "<": COMPARE_LEVEL, "<=": COMPARE_LEVEL,
    ">": COMPARE_LEVEL, ">=": COMPARE_LEVEL, "in": COMPARE_LEVEL,
    "&": 5, "+": 6, "-": 6, "*": 7, "/": 7, "%": 7,
}

LONG_SIGNS = ["!=", "<=", ">="]
SHORT_SIGNS = "|=<>&+-*/%()[],."


class CommandError(Exception):
    """A command cannot be done; the message says why."""


# ---------------------------------------------------------------- characters


def is_digit(c: str) -> bool:
    return "0" <= c <= "9"


def is_name_part(c: str) -> bool:
    return "a" <= c <= "z" or is_digit(c) or c == "_"


def is_name(word: str) -> bool:
    if word == "" or not "a" <= word[0] <= "z" or word in RESERVED_WORDS:
        return False
    return all(is_name_part(c) for c in word)


# ---------------------------------------------------------------- values


class Value:
    """A value of any kind; only the attribute for its kind is used."""

    def __init__(self, kind: str) -> None:
        self.kind = kind
        self.number = 0
        self.text = ""
        self.items: list[Value] = []
        self.parts: dict[str, Value] = {}

    def is_true(self) -> bool:
        if self.kind == NUMBER:
            return self.number != 0
        if self.kind == TEXT:
            return self.text != ""
        if self.kind == LIST:
            return len(self.items) > 0
        if self.kind == RECORD:
            return len(self.parts) > 0
        return False

    def is_plain(self) -> bool:
        """Tell if it is a number or a text."""
        return self.kind == NUMBER or self.kind == TEXT

    def as_text(self) -> str:
        """Return a number or a text as a text."""
        return str(self.number) if self.kind == NUMBER else self.text

    def written(self) -> str:
        """Return the form in which print writes the value."""
        if self.kind == NUMBER:
            return str(self.number)
        if self.kind == TEXT:
            return f'"{self.text}"'
        if self.kind == LIST:
            return "[" + ", ".join([item.written() for item in self.items]) + "]"
        if self.kind == RECORD:
            parts = [f"{key}: {part.written()}" for key, part in self.parts.items()]
            return "{" + ", ".join(parts) + "}"
        return NOTHING


def number_value(number: int) -> Value:
    if abs(number) > LARGEST_NUMBER:
        raise CommandError("number too large")
    value = Value(NUMBER)
    value.number = number
    return value


def text_value(text: str) -> Value:
    if len(text) > LONGEST_TEXT:
        raise CommandError("text too long")
    value = Value(TEXT)
    value.text = text
    return value


def list_value(items: list[Value]) -> Value:
    value = Value(LIST)
    value.items = items
    return value


def truth_value(truth: bool) -> Value:
    return number_value(1 if truth else 0)


def read_value(text: str) -> Value:
    """Return a number if the text is written like one, else the text."""
    digits = text[1:] if text.startswith("-") else text
    if digits.isdigit() and len(digits) <= len(str(LARGEST_NUMBER)):
        if digits[0] != "0" or text == "0":
            return number_value(int(text))
    return text_value(text)


def are_equal(a: Value, b: Value) -> bool:
    if a.kind != b.kind:
        return False
    if a.kind == NUMBER:
        return a.number == b.number
    if a.kind == TEXT:
        return a.text == b.text
    if a.kind == LIST:
        if len(a.items) != len(b.items):
            return False
        return all(are_equal(x, y) for x, y in zip(a.items, b.items))
    if a.kind == RECORD:
        if len(a.parts) != len(b.parts):
            return False
        return all(key in b.parts and are_equal(a.parts[key], b.parts[key]) for key in a.parts)
    return True


def part_of(record: Value, key: str) -> Value:
    """Return the value under the key, or nothing."""
    return record.parts[key] if key in record.parts else Value(NOTHING)


# ---------------------------------------------------------------- tokens


class Token:
    """A token as typed, with its column; the kind end has no text."""

    def __init__(self, kind: str, text: str, column: int) -> None:
        self.kind = kind
        self.text = text
        self.column = column


def column_error(column: int, message: str) -> CommandError:
    return CommandError(f"column {column}: {message}")


def cut_into_tokens(line: str, start: int, stop: int) -> list[Token]:
    """Cut the part of the line from start up to stop into tokens."""
    tokens: list[Token] = []
    end_column = start + 1
    position = start
    while position < stop:
        c = line[position]
        begin = position
        position += 1
        if c == " ":
            continue
        kind = "sign"
        if "a" <= c <= "z":
            kind = "word"
            while position < stop and is_name_part(line[position]):
                position += 1
        elif is_digit(c):
            kind = NUMBER
            while position < stop and is_digit(line[position]):
                position += 1
            if len(line[begin:position].lstrip("0")) > len(str(LARGEST_NUMBER)):
                raise column_error(begin + 1, "number too large")
        elif c == '"':
            kind = TEXT
            closing = line.find('"', position, stop)
            if closing < 0:
                raise column_error(begin + 1, "text without end")
            position = closing + 1
        elif line[begin:min(begin + 2, stop)] in LONG_SIGNS:
            position += 1
        elif c not in SHORT_SIGNS:
            raise column_error(begin + 1, f"unexpected character {c}")
        tokens.append(Token(kind, line[begin:position], begin + 1))
        end_column = position + 1
    tokens.append(Token("end", "", end_column))
    return tokens


# ---------------------------------------------------------------- expressions


class Expr:
    """An expression with its operands.

    The kinds are: number, text and name; "." with the key as its text; "[]";
    minus; not; binary with the operator as its text; filter with its name.
    """

    def __init__(self, kind: str, text: str, operands: list["Expr"]) -> None:
        self.kind = kind
        self.text = text
        self.number = 0
        self.operands = operands

    def level(self) -> int:
        if self.kind == "filter":
            return FILTER_LEVEL
        if self.kind == "binary":
            return LEVELS[self.text]
        if self.kind == "not":
            return NOT_LEVEL
        if self.kind == "minus":
            return MINUS_LEVEL
        return PRIMARY_LEVEL

    def written(self, lowest: int) -> str:
        """Return the one form, in parentheses if its level is below the lowest."""
        level = self.level()
        if level < lowest:
            return "(" + self.written(FILTER_LEVEL) + ")"
        if self.kind == NUMBER:
            return str(self.number)
        if self.kind == TEXT:
            return f'"{self.text}"'
        if self.kind == "name":
            return self.text
        first = self.operands[0]
        if self.kind == ".":
            return f"{first.written(PRIMARY_LEVEL)}.{self.text}"
        if self.kind == "[]":
            return f"{first.written(PRIMARY_LEVEL)}[{self.operands[1].written(FILTER_LEVEL)}]"
        if self.kind == "minus":
            return "-" + first.written(MINUS_LEVEL)
        if self.kind == "not":
            return "not " + first.written(NOT_LEVEL)
        if self.kind == "filter":
            args = [" " + arg.written(PRIMARY_LEVEL) for arg in self.operands[1:]]
            return f"{first.written(FILTER_LEVEL)} | {self.text}" + "".join(args)
        left_level = level + 1 if level == COMPARE_LEVEL else level
        return f"{first.written(left_level)} {self.text} {self.operands[1].written(level + 1)}"


def written_list(exprs: list[Expr]) -> str:
    return ", ".join([expr.written(FILTER_LEVEL) for expr in exprs])


class Parser:
    """Reads a part of a line, from start up to stop."""

    def __init__(self, line: str, start: int, stop: int) -> None:
        self.tokens = cut_into_tokens(line, start, stop)
        self.position = 0

    def token(self) -> Token:
        return self.tokens[self.position]

    def is_at(self, text: str) -> bool:
        return self.token().text == text

    def unexpected(self) -> CommandError:
        token = self.token()
        return column_error(token.column, "unexpected " + (token.text or "end"))

    def advance(self) -> Token:
        token = self.token()
        self.position += 1
        return token

    def expect(self, text: str) -> None:
        if not self.is_at(text):
            raise self.unexpected()
        self.advance()

    def expect_end(self) -> None:
        if self.token().kind != "end":
            raise self.unexpected()

    def name(self) -> str:
        if not is_name(self.token().text):
            raise self.unexpected()
        return self.advance().text

    def expressions(self) -> list[Expr]:
        """Read one or more expressions with commas up to the end."""
        exprs = [self.expression()]
        while self.is_at(","):
            self.advance()
            exprs.append(self.expression())
        self.expect_end()
        return exprs

    def expression(self) -> Expr:
        expr = self.operation(OR_LEVEL)
        while self.is_at("|"):
            self.advance()
            column = self.token().column
            name = self.name()
            if name not in FILTERS:
                raise column_error(column, f"unknown filter {name}")
            operands = [expr]
            for _ in range(FILTERS[name]):
                operands.append(self.primary())
            expr = Expr("filter", name, operands)
        return expr

    def operation(self, level: int) -> Expr:
        """Read an expression with operators of this level or stronger ones."""
        if level == PRIMARY_LEVEL:
            return self.primary()
        if level == NOT_LEVEL and self.is_at("not"):
            self.advance()
            return Expr("not", "", [self.operation(level)])
        if level == MINUS_LEVEL and self.is_at("-"):
            self.advance()
            return Expr("minus", "", [self.operation(level)])
        left = self.operation(level + 1)
        while LEVELS.get(self.token().text, -1) == level:
            operator = self.advance().text
            left = Expr("binary", operator, [left, self.operation(level + 1)])
            if level == COMPARE_LEVEL:
                break
        return left

    def primary(self) -> Expr:
        token = self.token()
        if self.is_at("("):
            self.advance()
            expr = self.expression()
            self.expect(")")
        elif token.kind == NUMBER:
            expr = Expr(NUMBER, "", [])
            expr.number = int(self.advance().text)
        elif token.kind == TEXT:
            expr = Expr(TEXT, self.advance().text[1:-1], [])
        else:
            expr = Expr("name", self.name(), [])
        while True:
            if self.is_at("."):
                self.advance()
                expr = Expr(".", self.name(), [expr])
            elif self.is_at("["):
                self.advance()
                expr = Expr("[]", "", [expr, self.expression()])
                self.expect("]")
            else:
                return expr


# ---------------------------------------------------------------- calculating


def wrong_kind(operator: str, value: Value) -> CommandError:
    return CommandError(f"{operator} cannot take {value.kind}")


def need(operator: str, value: Value, kind: str) -> None:
    """Check the kind of a value; a number can be used as a text."""
    if value.kind != kind and not (kind == TEXT and value.kind == NUMBER):
        raise wrong_kind(operator, value)


class Scope:
    """The variables and the global values that an expression can see."""

    def __init__(self, global_values: dict[str, Value]) -> None:
        self.global_values = global_values
        self.variables: dict[str, Value] = {}

    def find(self, name: str) -> Value:
        if name in self.variables:
            return self.variables[name]
        if name in self.global_values:
            return self.global_values[name]
        return Value(NOTHING)


def calculate(expr: Expr, scope: Scope) -> Value:
    if expr.kind == NUMBER:
        return number_value(expr.number)
    if expr.kind == TEXT:
        return text_value(expr.text)
    if expr.kind == "name":
        return scope.find(expr.text)
    first = calculate(expr.operands[0], scope)
    if expr.kind == "not":
        return truth_value(not first.is_true())
    if expr.kind == "minus":
        need("-", first, NUMBER)
        return number_value(-first.number)
    if expr.kind == ".":
        if first.kind == NOTHING:
            return first
        need(".", first, RECORD)
        return part_of(first, expr.text)
    if expr.kind == "binary" and expr.text == "or" and first.is_true():
        return first
    if expr.kind == "binary" and expr.text == "and" and not first.is_true():
        return first
    others = [calculate(operand, scope) for operand in expr.operands[1:]]
    if expr.kind == "[]":
        return get_part(first, others[0])
    if expr.kind == "filter":
        return use_filter(expr.text, first, others)
    return operate(expr.text, first, others[0])


def get_part(value: Value, part: Value) -> Value:
    """Return value[part]."""
    if value.kind == NOTHING:
        return value
    if value.kind == LIST:
        need("[]", part, NUMBER)
        if 1 <= part.number <= len(value.items):
            return value.items[part.number - 1]
        return Value(NOTHING)
    need("[]", value, RECORD)
    need("[]", part, TEXT)
    return part_of(value, part.as_text())


def operate(operator: str, a: Value, b: Value) -> Value:
    if operator == "or" or operator == "and":
        return b
    if operator == "=":
        return truth_value(are_equal(a, b))
    if operator == "!=":
        return truth_value(not are_equal(a, b))
    if operator == "in":
        return truth_value(is_in(a, b))
    if LEVELS[operator] == COMPARE_LEVEL:
        return truth_value(is_ordered(operator, a, b))
    if operator == "&":
        need(operator, a, TEXT)
        need(operator, b, TEXT)
        return text_value(a.as_text() + b.as_text())
    need(operator, a, NUMBER)
    need(operator, b, NUMBER)
    if operator == "+":
        return number_value(a.number + b.number)
    if operator == "-":
        return number_value(a.number - b.number)
    if operator == "*":
        return number_value(a.number * b.number)
    if b.number == 0:
        raise CommandError("division by zero")
    if operator == "/":
        return number_value(a.number // b.number)
    return number_value(a.number % b.number)


def is_in(a: Value, b: Value) -> bool:
    if b.kind == LIST:
        return any(are_equal(a, item) for item in b.items)
    if b.kind == RECORD:
        need("in", a, TEXT)
        return a.as_text() in b.parts
    need("in", b, TEXT)
    need("in", a, TEXT)
    return a.as_text() in b.as_text()


def is_ordered(operator: str, a: Value, b: Value) -> bool:
    """Do one of the operators < <= > >=."""
    if not a.is_plain():
        raise wrong_kind(operator, a)
    if b.kind != a.kind:
        raise wrong_kind(operator, b)
    if a.kind == NUMBER:
        order = (a.number > b.number) - (a.number < b.number)
    else:
        order = (a.text > b.text) - (a.text < b.text)
    if operator == "<":
        return order < 0
    if operator == "<=":
        return order <= 0
    if operator == ">":
        return order > 0
    return order >= 0


# ---------------------------------------------------------------- filters


def use_filter(name: str, value: Value, args: list[Value]) -> Value:
    if name == "default":
        return args[0] if value.kind == NOTHING else value
    if name == "upper":
        need(name, value, TEXT)
        return text_value(value.as_text().upper())
    if name == "lower":
        need(name, value, TEXT)
        return text_value(value.as_text().lower())
    if name == "size":
        return number_value(size_of(value))
    if name == "money":
        need(name, value, NUMBER)
        sign = "-" if value.number < 0 else ""
        cents = abs(value.number)
        return text_value(f"{sign}{cents // 100:,}.{cents % 100:02d}")
    if name == "replace":
        for operand in (value, args[0], args[1]):
            need(name, operand, TEXT)
        return text_value(replace_text(value.as_text(), args[0].as_text(), args[1].as_text()))
    if name == "keys":
        need(name, value, RECORD)
        return list_value([text_value(key) for key in value.parts])
    if name in ("pad", "right", "cut"):
        need(name, value, TEXT)
        need(name, args[0], NUMBER)
        return text_value(fit_width(name, value.as_text(), args[0].number))
    if name == "split":
        need(name, value, TEXT)
        need(name, args[0], TEXT)
        return list_value(split_text(value.as_text(), args[0].as_text()))
    need(name, value, LIST)
    if name in ("by", "pick", "where", "group"):
        need(name, args[0], TEXT)
        for item in value.items:
            need(name, item, RECORD)
        return use_record_filter(name, value.items, args[0].as_text(), args)
    return use_list_filter(name, value.items, args)


def size_of(value: Value) -> int:
    if value.kind == LIST:
        return len(value.items)
    if value.kind == RECORD:
        return len(value.parts)
    need("size", value, TEXT)
    return len(value.as_text())


def fit_width(name: str, text: str, width: int) -> str:
    """Do one of the filters pad, right and cut."""
    if name == "cut":
        return text[:max(0, width)]
    if width > LONGEST_TEXT:
        raise CommandError("text too long")
    return text.ljust(width) if name == "pad" else text.rjust(width)


def replace_text(text: str, old: str, new: str) -> str:
    """Replace from left to right; an empty old text changes nothing."""
    return text.replace(old, new) if old else text


def split_text(text: str, separator: str) -> list[Value]:
    pieces = list(text) if separator == "" else text.split(separator)
    return [read_value(piece) for piece in pieces]


def sort_key(value: Value) -> tuple[bool, int, str]:
    """Numbers come before texts."""
    return (value.kind == TEXT, value.number, value.text)


def use_list_filter(name: str, items: list[Value], args: list[Value]) -> Value:
    """Do a filter for a list of any values."""
    if name == "first":
        return items[0] if items else Value(NOTHING)
    if name == "last":
        return items[-1] if items else Value(NOTHING)
    if name == "join":
        need(name, args[0], TEXT)
        for item in items:
            need(name, item, TEXT)
        return text_value(args[0].as_text().join([item.as_text() for item in items]))
    if name == "sum":
        for item in items:
            need(name, item, NUMBER)
        return number_value(sum([item.number for item in items]))
    for item in items:
        need(name, item, TEXT)
    in_order = sorted(items, key=sort_key)
    if name == "sort":
        return list_value(in_order)
    if not in_order:
        return Value(NOTHING)
    return in_order[0] if name == "min" else in_order[-1]


def use_record_filter(name: str, records: list[Value], key: str, args: list[Value]) -> Value:
    """Do a filter for a list of records."""
    if name == "pick":
        return list_value([record.parts[key] for record in records if key in record.parts])
    if name == "where":
        return list_value([r for r in records if are_equal(part_of(r, key), args[1])])
    for record in records:
        need(name, part_of(record, key), TEXT)
    if name == "by":
        return list_value(sorted(records, key=lambda record: sort_key(record.parts[key])))
    groups: dict[tuple[bool, int, str], Value] = {}
    for record in records:
        value = record.parts[key]
        place = sort_key(value)
        if place not in groups:
            group = Value(RECORD)
            group.parts["key"] = value
            group.parts["items"] = list_value([])
            groups[place] = group
        groups[place].parts["items"].items.append(record)
    return list_value(list(groups.values()))


# ---------------------------------------------------------------- templates


class Segment:
    """A piece of a text line: characters, or an insertion if there is an expr."""

    def __init__(self, text: str, expr: Expr | None) -> None:
        self.text = text
        self.expr = expr


class Line:
    """A line of a template: a text line, or a statement with its lines.

    The word is empty for a text line. The names are those that for and let
    set, or the template for call.
    """

    def __init__(self, number: int, word: str) -> None:
        self.number = number
        self.word = word
        self.segments: list[Segment] = []
        self.names: list[str] = []
        self.exprs: list[Expr] = []
        self.inner: list[Line] = []
        self.has_else = False
        self.other: list[Line] = []

    def add_inner(self, line: "Line") -> None:
        if self.has_else:
            self.other.append(line)
        else:
            self.inner.append(line)

    def written(self) -> str:
        """Return the line in the form in which show prints it."""
        if self.word == "":
            return "".join([write_segment(segment) for segment in self.segments])
        parts = ["%", self.word]
        if self.names:
            parts.append(", ".join(self.names))
        if self.word == "for":
            parts.append("in")
        elif self.word == "let":
            parts.append("=")
        elif self.word == "call" and self.exprs:
            parts.append("with")
        if self.exprs:
            parts.append(written_list(self.exprs))
        return " ".join(parts)


class Param:
    """A PARAM of a template; the default is None if it has none."""

    def __init__(self, field: str, name: str, default: Value | None) -> None:
        self.field = field
        self.name = name
        self.default = default


class Template:
    def __init__(self, name: str, params: list[Param], lines: list[Line]) -> None:
        self.name = name
        self.params = params
        self.lines = lines

    def check_count(self, count: int) -> None:
        """Check that the template takes so many values."""
        most = len(self.params)
        fewest = sum(1 for param in self.params if param.default is None)
        if not fewest <= count <= most:
            takes = str(most) if fewest == most else f"{fewest} to {most}"
            raise CommandError(f"{self.name} takes {takes} values")

    def called_names(self) -> set[str]:
        """Return the names in all call statements."""
        names: set[str] = set()
        lines = list(self.lines)
        while lines:
            line = lines.pop()
            if line.word == "call":
                names.add(line.names[0])
            lines.extend(line.inner)
            lines.extend(line.other)
        return names


def write_segment(segment: Segment) -> str:
    if segment.expr is not None:
        return "{" + segment.expr.written(FILTER_LEVEL) + "}"
    return segment.text.replace("{", "{{").replace("}", "}}")


def read_segments(line: str) -> list[Segment]:
    """Read a text line with its insertions."""
    segments: list[Segment] = []
    stop = len(line.rstrip())
    position = stop - len(line.strip())
    plain = ""
    while position < stop:
        c = line[position]
        if c != "{" and c != "}":
            plain += c
            position += 1
        elif line[position:position + 2] == c + c:
            plain += c
            position += 2
        elif c == "}":
            raise column_error(position + 1, "} without {")
        else:
            closing = line.find("}", position)
            if closing < 0:
                raise column_error(position + 1, "{ without }")
            parser = Parser(line, position + 1, closing)
            expr = parser.expression()
            parser.expect_end()
            segments.append(Segment(plain, None))
            segments.append(Segment("", expr))
            plain = ""
            position = closing + 1
    segments.append(Segment(plain, None))
    return segments


STATEMENTS = ["for", "if", "else", "end", "let", "call", "prefix", "join", "skip", "leave"]
LOOP_STATEMENTS = ["skip", "leave"]
LONG_STATEMENTS = ["for", "if", "prefix", "join"]


class TemplateReader:
    """Reads the lines of a template and collects the messages for errors."""

    def __init__(self) -> None:
        self.lines: list[Line] = []
        # The statements that are not ended yet, the innermost at the end.
        self.open: list[Line] = []
        self.errors: list[str] = []

    def read(self, block: list[tuple[int, str]]) -> None:
        for number, line in block:
            try:
                if line.strip().startswith("%"):
                    self.read_statement(number, line)
                else:
                    text_line = Line(number, "")
                    text_line.segments = read_segments(line)
                    self.add(text_line)
            except CommandError as error:
                self.errors.append(f"line {number}: {error}")
        for statement in self.open:
            self.errors.append(f"line {statement.number}: {statement.word} is not ended")

    def add(self, line: Line) -> None:
        if self.open:
            self.open[-1].add_inner(line)
        else:
            self.lines.append(line)

    def read_statement(self, number: int, line: str) -> None:
        start = line.index("%") + 1
        words = line[start:].split()
        if not words:
            raise CommandError("empty statement")
        word = words[0]
        if word not in STATEMENTS:
            raise CommandError(f"unknown statement {word}")
        start = line.index(word, start) + len(word)
        if word == "else":
            if not self.open or self.open[-1].word not in ("for", "if") or self.open[-1].has_else:
                raise CommandError("else does not fit here")
            self.open[-1].has_else = True
            Parser(line, start, len(line)).expect_end()
        elif word == "end":
            if not self.open:
                raise CommandError("end does not fit here")
            self.open.pop()
            Parser(line, start, len(line)).expect_end()
        elif word in LOOP_STATEMENTS:
            # The lines in the else part of a for are not in its turns.
            if not any(s.word == "for" and not s.has_else for s in self.open):
                raise CommandError(f"{word} does not fit here")
            self.add(Line(number, word))
            Parser(line, start, len(line)).expect_end()
        else:
            statement = Line(number, word)
            self.add(statement)
            if word in LONG_STATEMENTS:
                self.open.append(statement)
            self.read_rest(statement, Parser(line, start, len(line)))

    def read_rest(self, statement: Line, parser: Parser) -> None:
        """Read what follows the word of any statement but else and end."""
        if statement.word == "for":
            statement.names.append(parser.name())
            if parser.is_at(","):
                parser.advance()
                statement.names.append(parser.name())
            parser.expect("in")
        elif statement.word == "let":
            statement.names.append(parser.name())
            parser.expect("=")
        elif statement.word == "call":
            statement.names.append(parser.name())
            if parser.is_at("with"):
                parser.advance()
                statement.exprs = parser.expressions()
            parser.expect_end()
            return
        statement.exprs.append(parser.expression())
        parser.expect_end()


# ---------------------------------------------------------------- rendering


class StoppedError(Exception):
    """Filling a template has stopped at a line."""


class TurnEnd(Exception):
    """A skip or leave ends the present turn of a for."""

    def __init__(self, word: str) -> None:
        super().__init__(word)
        self.word = word


class Renderer:
    def __init__(self, templates: dict[str, Template], global_values: dict[str, Value]) -> None:
        self.templates = templates
        self.global_values = global_values
        self.steps = 0
        self.calls = 0

    def find(self, name: str, count: int) -> Template:
        """Return the template if it is there and takes so many values."""
        if name not in self.templates:
            raise CommandError(f"no template {name}")
        template = self.templates[name]
        template.check_count(count)
        return template

    def fill(self, template: Template, values: list[Value]) -> list[str]:
        """Return the lines that the template gives with these values."""
        if self.calls == MOST_CALLS:
            raise CommandError("calls nested too deep")
        self.calls += 1
        scope = Scope(self.global_values)
        for i, param in enumerate(template.params):
            value = values[i] if i < len(values) else param.default
            assert value is not None  # find has checked the number of values
            scope.variables[param.name] = value
        result: list[str] = []
        self.do_lines(template.lines, scope, result)
        self.calls -= 1
        return result

    def do_lines(self, lines: list[Line], scope: Scope, result: list[str]) -> None:
        """Do the lines and add what they give to the result."""
        for line in lines:
            try:
                self.steps += 1
                if self.steps > MOST_STEPS:
                    raise CommandError("too many steps")
                self.do_line(line, scope, result)
            except CommandError as error:
                raise StoppedError(f"stopped at line {line.number}: {error}")

    def do_line(self, line: Line, scope: Scope, result: list[str]) -> None:
        if line.word == "":
            result.append(self.fill_text(line, scope))
            return
        if line.word in LOOP_STATEMENTS:
            raise TurnEnd(line.word)
        values = [calculate(expr, scope) for expr in line.exprs]
        if line.word == "let":
            scope.variables[line.names[0]] = values[0]
        elif line.word == "if":
            self.do_lines(line.inner if values[0].is_true() else line.other, scope, result)
        elif line.word == "for":
            self.do_for(line, values[0], scope, result)
        elif line.word == "call":
            result.extend(self.fill(self.find(line.names[0], len(values)), values))
        else:
            need(line.word, values[0], TEXT)
            text = values[0].as_text()
            inner: list[str] = []
            try:
                self.do_lines(line.inner, scope, inner)
            except TurnEnd:
                # What was given up to here is still worked on.
                self.add_collected(line.word, text, inner, result)
                raise
            self.add_collected(line.word, text, inner, result)

    def add_collected(self, word: str, text: str, inner: list[str], result: list[str]) -> None:
        """Do the work of prefix or join with the lines given inside of it."""
        if word == "prefix":
            result.extend([text_value(text + part).text for part in inner])
        elif inner:
            result.append(text_value(text.join(inner)).text)

    def do_for(self, line: Line, value: Value, scope: Scope, result: list[str]) -> None:
        places: list[Value] = []
        items: list[Value] = []
        if value.kind == RECORD:
            for key, part in value.parts.items():
                places.append(text_value(key))
                items.append(part)
        else:
            need(line.word, value, LIST)
            items = value.items
            places = [number_value(i + 1) for i in range(len(items))]
        for place, item in zip(places, items):
            scope.variables[line.names[0]] = item
            if len(line.names) > 1:
                scope.variables[line.names[1]] = place
            try:
                self.do_lines(line.inner, scope, result)
            except TurnEnd as end:
                if end.word == "leave":
                    break
        if not items:
            self.do_lines(line.other, scope, result)

    def fill_text(self, line: Line, scope: Scope) -> str:
        parts: list[str] = []
        for segment in line.segments:
            if segment.expr is None:
                parts.append(segment.text)
            else:
                value = calculate(segment.expr, scope)
                need("insertion", value, TEXT)
                parts.append(value.as_text())
        return text_value("".join(parts)).text


# ---------------------------------------------------------------- data


class DataReader:
    """Reads the lines of a data block."""

    def __init__(self) -> None:
        self.root = Value(RECORD)
        # The lists and records that are not finished, the innermost at the end.
        self.open = [self.root]
        self.count = 0

    def read_line(self, line: str) -> None:
        current = self.open[-1]
        text = line.strip()
        if len(self.open) > 1 and text == ("]" if current.kind == LIST else "}"):
            self.open.pop()
        elif current.kind == LIST:
            if not text.startswith("-"):
                raise CommandError("bad line")
            current.items.append(self.read_text(text[1:].strip()))
        else:
            colon = text.find(":")
            if colon < 0 or not is_name(text[:colon]):
                raise CommandError("bad line")
            key = text[:colon]
            if key in current.parts:
                raise CommandError(f"{key} is there twice")
            current.parts[key] = self.read_text(text[colon + 1:].strip())

    def read_text(self, text: str) -> Value:
        if text == "[" or text == "{":
            value = Value(LIST if text == "[" else RECORD)
            self.open.append(value)
            return value
        self.count += 1
        return read_value(text)


# ---------------------------------------------------------------- paths


def is_position(part: str) -> bool:
    if not part.isdigit():
        return False
    digits = part.lstrip("0")
    return len(digits) <= 4 and 1 <= int(part) <= LARGEST_POSITION


def read_path(field: str) -> list[str]:
    """Return the parts of a PATH, numbers without leading zeros."""
    parts = field.split(".")
    if not is_name(parts[0]):
        raise CommandError(f"bad field {field}")
    for i in range(1, len(parts)):
        if is_position(parts[i]):
            parts[i] = str(int(parts[i]))
        elif not is_name(parts[i]):
            raise CommandError(f"bad field {field}")
    return parts


def has_part(value: Value, part: str) -> bool:
    if value.kind == LIST:
        return is_position(part) and int(part) <= len(value.items)
    return part in value.parts


def path_error(path: list[str], place: int, value: Value) -> CommandError:
    """Return the error for the part of the path at this place."""
    before = ".".join(path[:place])
    if value.is_plain():
        return CommandError(f"{before} has no parts")
    return CommandError(f"{before} has no part {path[place]}")


# ---------------------------------------------------------------- commands


class Session:
    def __init__(self) -> None:
        self.global_values: dict[str, Value] = {}
        self.templates: dict[str, Template] = {}
        self.output: list[str] = []

    def say(self, text: str) -> None:
        self.output.append(text)

    def execute(self, line: str, block: list[tuple[int, str]], closed: bool) -> None:
        """Do a command; the block and closed are only for those with a block."""
        words = line.split()
        command = words[0]
        args = words[1:]
        if command not in COMMANDS:
            raise CommandError(f"unknown command {command}")
        if command == "data":
            self.check_names(args, 1, 1)
            self.check_closed(command, closed)
            self.add_data(args[0], block)
        elif command == "template":
            self.check_template_fields(args)
            self.check_closed(command, closed)
            self.add_template(args[0], args[1:], block)
        elif command == "set":
            if len(args) < 2:
                raise CommandError("wrong number of fields")
            text = line.strip()[len(command):].strip()[len(args[0]):].strip()
            self.set_value(read_path(args[0]), read_value(text))
        elif command == "drop":
            if len(args) != 1:
                raise CommandError("wrong number of fields")
            self.drop(read_path(args[0]))
        elif command == "print":
            if not args:
                raise CommandError("wrong number of fields")
            parser = Parser(line, line.index(command) + len(command), len(line))
            expr = parser.expression()
            parser.expect_end()
            self.say(calculate(expr, Scope(self.global_values)).written())
        elif command == "render":
            self.render(line, args)
        elif command == "show":
            self.check_names(args, 1, 1)
            self.show(args[0])
        elif command == "calls":
            self.check_names(args, 1, 1)
            self.show_calls(args[0])

    def check_names(self, args: list[str], fewest: int, most: int) -> None:
        if not fewest <= len(args) <= most:
            raise CommandError("wrong number of fields")
        for arg in args:
            if not is_name(arg):
                raise CommandError(f"bad field {arg}")

    def check_template_fields(self, args: list[str]) -> None:
        """Check TEMPLATE and the PARAMs, which can be PARAM=TEXT."""
        if not args:
            raise CommandError("wrong number of fields")
        for i, arg in enumerate(args):
            name = arg if i == 0 else arg.partition("=")[0]
            if not is_name(name):
                raise CommandError(f"bad field {arg}")

    def check_closed(self, command: str, closed: bool) -> None:
        if not closed:
            raise CommandError(f"{command} without end")

    # ------------------------------------------------------------ data

    def add_data(self, name: str, block: list[tuple[int, str]]) -> None:
        reader = DataReader()
        for number, line in block:
            try:
                reader.read_line(line)
            except CommandError as error:
                self.say(f"line {number}: {error}")
                return
        if len(reader.open) > 1:
            raise CommandError(f"{len(reader.open) - 1} parts are open")
        self.global_values[name] = reader.root
        self.say(f"data {name}: {reader.count} values")

    def find_holder(self, path: list[str]) -> Value:
        """Return the value that has or could have the last part of the path."""
        if path[0] not in self.global_values:
            raise CommandError(f"no value {path[0]}")
        value = self.global_values[path[0]]
        for i in range(1, len(path) - 1):
            if not has_part(value, path[i]):
                raise path_error(path, i, value)
            if value.kind == LIST:
                value = value.items[int(path[i]) - 1]
            else:
                value = value.parts[path[i]]
        return value

    def set_value(self, path: list[str], new: Value) -> None:
        if len(path) == 1:
            self.global_values[path[0]] = new
            return
        holder = self.find_holder(path)
        last = path[-1]
        if holder.kind == RECORD and is_name(last):
            holder.parts[last] = new
        elif holder.kind == LIST and has_part(holder, last):
            holder.items[int(last) - 1] = new
        elif holder.kind == LIST and last == str(len(holder.items) + 1):
            holder.items.append(new)
        else:
            raise path_error(path, len(path) - 1, holder)

    def drop(self, path: list[str]) -> None:
        holder = self.find_holder(path)
        last = path[-1]
        if len(path) == 1:
            del self.global_values[last]
        elif not has_part(holder, last):
            raise path_error(path, len(path) - 1, holder)
        elif holder.kind == LIST:
            holder.items.pop(int(last) - 1)
        else:
            del holder.parts[last]

    # ------------------------------------------------------------ templates

    def read_params(self, fields: list[str]) -> list[Param]:
        parts = [field.partition("=") for field in fields]
        names = [name for name, _, _ in parts]
        for i in range(len(names)):
            if names[i] in names[:i]:
                raise CommandError(f"{names[i]} is there twice")
        has_default = False
        for name, sign, _ in parts:
            if sign:
                has_default = True
            elif has_default:
                raise CommandError(f"{name} has no default")
        return [
            Param(field, name, read_value(text) if sign else None)
            for field, (name, sign, text) in zip(fields, parts)
        ]

    def add_template(self, name: str, fields: list[str], block: list[tuple[int, str]]) -> None:
        params = self.read_params(fields)
        reader = TemplateReader()
        reader.read(block)
        if reader.errors:
            self.output.extend(reader.errors)
            return
        self.templates[name] = Template(name, params, reader.lines)
        self.say(f"template {name}: {len(block)} lines")

    def render(self, line: str, args: list[str]) -> None:
        if len(args) == 0 or len(args) == 2:
            raise CommandError("wrong number of fields")
        name = args[0]
        if not is_name(name):
            raise CommandError(f"bad field {name}")
        exprs: list[Expr] = []
        if len(args) > 1:
            if args[1] != "with":
                raise CommandError(f"bad field {args[1]}")
            start = line.index("render") + len("render")
            start = line.index(name, start) + len(name)
            start = line.index("with", start) + len("with")
            exprs = Parser(line, start, len(line)).expressions()
        renderer = Renderer(self.templates, self.global_values)
        template = renderer.find(name, len(exprs))
        scope = Scope(self.global_values)
        values = [calculate(expr, scope) for expr in exprs]
        try:
            lines = renderer.fill(template, values)
        except StoppedError as error:
            raise CommandError(str(error))
        shown = [text.rstrip() for text in lines if text.strip() != ""]
        if not shown:
            shown = ["nothing to print"]
        self.output.extend(shown)

    def show(self, name: str) -> None:
        if name not in self.templates:
            raise CommandError(f"no template {name}")
        template = self.templates[name]
        self.say(" ".join(["template", name] + [p.field for p in template.params]))
        self.show_lines(template.lines, "  ")
        self.say("end")

    def show_calls(self, name: str) -> None:
        if name not in self.templates:
            raise CommandError(f"no template {name}")
        called = [
            other if other in self.templates else f"{other} (not there)"
            for other in sorted(self.templates[name].called_names())
        ]
        callers = sorted(
            other for other, template in self.templates.items() if name in template.called_names()
        )
        self.say(f"{name} calls {', '.join(called) or 'nothing'}")
        self.say(f"{name} is called by {', '.join(callers) or 'nothing'}")

    def show_lines(self, lines: list[Line], indent: str) -> None:
        for line in lines:
            self.say(indent + line.written())
            if line.word in LONG_STATEMENTS:
                self.show_lines(line.inner, indent + "  ")
                if line.has_else:
                    self.say(indent + "% else")
                    self.show_lines(line.other, indent + "  ")
                self.say(indent + "% end")


# ---------------------------------------------------------------- input


def is_ignored(line: str) -> bool:
    text = line.strip()
    return text == "" or text.startswith("#")


def main() -> None:
    # Templates can call each other 40 deep, with 10 statements in each.
    sys.setrecursionlimit(10000)
    session = Session()
    lines = sys.stdin.read().split("\n")
    position = 0
    while position < len(lines):
        command_line = lines[position]
        position += 1
        if is_ignored(command_line):
            continue
        number = position
        block: list[tuple[int, str]] = []
        closed = command_line.split()[0] not in BLOCK_COMMANDS
        while position < len(lines) and not closed:
            line = lines[position]
            position += 1
            if line.strip() == "end":
                closed = True
            elif not is_ignored(line):
                block.append((position, line))
        try:
            session.execute(command_line, block, closed)
        except CommandError as error:
            session.say(f"line {number}: {error}")
    for line in session.output:
        print(line)


main()
