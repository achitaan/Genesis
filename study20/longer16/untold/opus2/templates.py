"""Keep data and text templates, and fill the templates with the data.

Commands are read from standard input, results and error messages are printed
to standard output.

The program has these parts, from the bottom up:
  values       the kinds of values, their conversion and their printed form
  filters      the functions behind "EXPR | FILTER ARG ..."
  expressions  tokens, syntax tree (which calculates and prints itself), parser
  templates    template lines, their parser, and the renderer
  commands     the data store and the command interpreter
"""

import re
import sys
import threading
from dataclasses import dataclass, field

MAX_NUMBER = 999999999999
MAX_TEXT = 10000
MAX_STEPS = 100000
MAX_ACTIVE_TEMPLATES = 40
MAX_POSITION = 9999

RESERVED_WORDS = {"and", "or", "not", "in"}


class CommandError(Exception):
    """An error message for the user; `line` is None for the command's line."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.message = message
        self.line = line


class CalculationError(CommandError):
    """An error while calculating a value."""


def is_name(word):
    return (re.fullmatch(r"[a-z][a-z0-9_]*", word) is not None
            and word not in RESERVED_WORDS)


# ---------------------------------------------------------------- values
#
# nothing is None, a number is an int, a text a str, a list a list and a
# record a dict. Values are never changed while an expression is calculated.
# Python's own truth and equality are the ones that the language needs, as
# long as 1 and 0 are used in place of True and False.

KIND_NAMES = {type(None): "nothing", int: "number", str: "text",
              list: "list", dict: "record"}


def kind_error(operator, value):
    kind = KIND_NAMES[type(value)]
    return CalculationError(f"{operator} cannot take {kind}")


def need(operator, value, *types):
    """Check that the value has one of the types, and return it."""
    if type(value) not in types:
        raise kind_error(operator, value)
    return value


def need_text(operator, value):
    """Return the value as a text; a number counts as its printed form."""
    return str(need(operator, value, str, int))


def checked_number(number):
    if abs(number) > MAX_NUMBER:
        raise CalculationError("number too large")
    return number


def checked_text(text):
    if len(text) > MAX_TEXT:
        raise CalculationError("text too long")
    return text


def value_from_text(text):
    """Make a number of a text that is written just like one."""
    if re.fullmatch(r"0|-?[1-9][0-9]{0,11}", text):
        return int(text)
    return text


def show_value(value):
    if value is None:
        return "nothing"
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, list):
        return "[" + ", ".join([show_value(item) for item in value]) + "]"
    if isinstance(value, dict):
        parts = [f"{key}: {show_value(item)}" for key, item in value.items()]
        return "{" + ", ".join(parts) + "}"
    return str(value)


def sort_key(value):
    """Numbers come before texts."""
    return (isinstance(value, str), value)


# --------------------------------------------------------------- filters
#
# Every filter function gets its own name, for messages, the value on its
# left and its arguments.

def filter_size(name, value):
    if isinstance(value, (list, dict)):
        return len(value)
    return len(need_text(name, value))


def filter_money(name, value):
    need(name, value, int)
    sign = "-" if value < 0 else ""
    return f"{sign}{abs(value) // 100}.{abs(value) % 100:02d}"


def filter_first(name, value):
    need(name, value, list)
    return value[0] if value else None


def filter_last(name, value):
    need(name, value, list)
    return value[-1] if value else None


def filter_sort(name, value):
    for item in need(name, value, list):
        need(name, item, int, str)
    return sorted(value, key=sort_key)


def filter_min(name, value):
    return filter_first(name, filter_sort(name, value))


def filter_max(name, value):
    return filter_last(name, filter_sort(name, value))


def filter_sum(name, value):
    for item in need(name, value, list):
        need(name, item, int)
    return checked_number(sum(value))


def filter_keys(name, value):
    return list(need(name, value, dict))


def text_and_width(name, value, width):
    text = need_text(name, value)
    need(name, width, int)
    if width > MAX_TEXT:
        raise CalculationError("text too long")
    return text, max(width, 0)


def filter_pad(name, value, width):
    text, width = text_and_width(name, value, width)
    return text.ljust(width)


def filter_right(name, value, width):
    text, width = text_and_width(name, value, width)
    return text.rjust(width)


def filter_cut(name, value, length):
    text = need_text(name, value)
    return text[:max(need(name, length, int), 0)]


def filter_join(name, value, separator):
    need(name, value, list)
    separator = need_text(name, separator)
    return checked_text(separator.join([need_text(name, v) for v in value]))


def filter_split(name, value, separator):
    text = need_text(name, value)
    separator = need_text(name, separator)
    pieces = text.split(separator) if separator else list(text)
    return [value_from_text(piece) for piece in pieces]


def records_and_key(name, value, key):
    need(name, value, list)
    key = need_text(name, key)
    for record in value:
        need(name, record, dict)
    return value, key


def sortable_records_and_key(name, value, key):
    records, key = records_and_key(name, value, key)
    for record in records:
        need(name, record.get(key), int, str)
    return records, key


def filter_by(name, value, key):
    records, key = sortable_records_and_key(name, value, key)
    return sorted(records, key=lambda record: sort_key(record[key]))


def filter_pick(name, value, key):
    records, key = records_and_key(name, value, key)
    return [record[key] for record in records if key in record]


def filter_where(name, value, key, wanted):
    records, key = records_and_key(name, value, key)
    return [record for record in records if record.get(key) == wanted]


def filter_group(name, value, key):
    records, key = sortable_records_and_key(name, value, key)
    groups = {}
    for record in records:
        groups.setdefault(record[key], []).append(record)
    return [{"key": key_value, "items": items}
            for key_value, items in groups.items()]


# name: (number of arguments, function)
FILTERS = {
    "upper": (0, lambda name, value: need_text(name, value).upper()),
    "lower": (0, lambda name, value: need_text(name, value).lower()),
    "size": (0, filter_size),
    "money": (0, filter_money),
    "first": (0, filter_first),
    "last": (0, filter_last),
    "sort": (0, filter_sort),
    "min": (0, filter_min),
    "max": (0, filter_max),
    "sum": (0, filter_sum),
    "keys": (0, filter_keys),
    "pad": (1, filter_pad),
    "right": (1, filter_right),
    "cut": (1, filter_cut),
    "join": (1, filter_join),
    "split": (1, filter_split),
    "by": (1, filter_by),
    "pick": (1, filter_pick),
    "where": (2, filter_where),
    "group": (1, filter_group),
    "default": (1, lambda name, value, other:
                other if value is None else value),
}


# ----------------------------------------------- expressions: operators

def compare(operator, left, right):
    need(operator, left, int, str)
    need(operator, right, type(left))
    return int({"<": left < right, "<=": left <= right,
                ">": left > right, ">=": left >= right}[operator])


def contains(operator, item, container):
    if isinstance(container, list):
        return int(item in container)
    if not isinstance(container, dict):
        container = need_text(operator, container)
    return int(need_text(operator, item) in container)


def concatenate(operator, left, right):
    return checked_text(need_text(operator, left)
                        + need_text(operator, right))


def arithmetic(operator, left, right):
    need(operator, left, int)
    need(operator, right, int)
    if operator in "/%" and right == 0:
        raise CalculationError("division by zero")
    if operator == "+":
        result = left + right
    elif operator == "-":
        result = left - right
    elif operator == "*":
        result = left * right
    elif operator == "/":
        result = left // right
    else:
        result = left % right
    return checked_number(result)


# How strongly the parts of an expression hold together.
(LEVEL_FILTER, LEVEL_OR, LEVEL_AND, LEVEL_NOT, LEVEL_COMPARE, LEVEL_JOIN,
 LEVEL_ADD, LEVEL_MULTIPLY, LEVEL_NEGATE, LEVEL_PRIMARY) = range(10)

# The operators that calculate both operands first: (level, function)
BINARY_OPERATORS = {
    "=": (LEVEL_COMPARE, lambda operator, a, b: int(a == b)),
    "!=": (LEVEL_COMPARE, lambda operator, a, b: int(a != b)),
    "<": (LEVEL_COMPARE, compare),
    "<=": (LEVEL_COMPARE, compare),
    ">": (LEVEL_COMPARE, compare),
    ">=": (LEVEL_COMPARE, compare),
    "in": (LEVEL_COMPARE, contains),
    "&": (LEVEL_JOIN, concatenate),
    "+": (LEVEL_ADD, arithmetic),
    "-": (LEVEL_ADD, arithmetic),
    "*": (LEVEL_MULTIPLY, arithmetic),
    "/": (LEVEL_MULTIPLY, arithmetic),
    "%": (LEVEL_MULTIPLY, arithmetic),
}


# --------------------------------------------- expressions: syntax tree

class Scope:
    """The variables that an expression can see."""

    def __init__(self, global_values, variables=None):
        self.global_values = global_values
        self.variables = {} if variables is None else variables

    def lookup(self, name):
        if name in self.variables:
            return self.variables[name]
        return self.global_values.get(name)


class Expression:
    """A node of the syntax tree.

    value(scope) calculates it, source() gives its text in the standard form.
    """

    level = LEVEL_PRIMARY

    def value(self, scope):
        raise NotImplementedError

    def source(self):
        raise NotImplementedError

    def source_at(self, level):
        """The source for a place that needs at least this level."""
        if self.level < level:
            return f"({self.source()})"
        return self.source()


@dataclass
class Literal(Expression):
    content: object

    def value(self, scope):
        return self.content

    def source(self):
        return show_value(self.content)


@dataclass
class Variable(Expression):
    name: str

    def value(self, scope):
        return scope.lookup(self.name)

    def source(self):
        return self.name


@dataclass
class Member(Expression):
    """base.NAME"""
    base: Expression
    name: str

    def value(self, scope):
        base = self.base.value(scope)
        if base is None:
            return None
        return need(".", base, dict).get(self.name)

    def source(self):
        return f"{self.base.source_at(LEVEL_PRIMARY)}.{self.name}"


@dataclass
class Index(Expression):
    """base[index]"""
    base: Expression
    index: Expression

    def value(self, scope):
        base = self.base.value(scope)
        index = self.index.value(scope)
        if base is None:
            return None
        if isinstance(need("[]", base, list, dict), dict):
            return base.get(need_text("[]", index))
        need("[]", index, int)
        return base[index - 1] if 1 <= index <= len(base) else None

    def source(self):
        return f"{self.base.source_at(LEVEL_PRIMARY)}[{self.index.source()}]"


@dataclass
class Negate(Expression):
    operand: Expression
    level = LEVEL_NEGATE

    def value(self, scope):
        return -need("-", self.operand.value(scope), int)

    def source(self):
        return "-" + self.operand.source_at(LEVEL_NEGATE)


@dataclass
class Not(Expression):
    operand: Expression
    level = LEVEL_NOT

    def value(self, scope):
        return 0 if self.operand.value(scope) else 1

    def source(self):
        return "not " + self.operand.source_at(LEVEL_NOT)


@dataclass
class Logic(Expression):
    """left and right, left or right"""
    operator: str
    left: Expression
    right: Expression

    @property
    def level(self):
        return LEVEL_AND if self.operator == "and" else LEVEL_OR

    def value(self, scope):
        left = self.left.value(scope)
        if bool(left) == (self.operator == "or"):
            return left
        return self.right.value(scope)

    def source(self):
        return (f"{self.left.source_at(self.level)} {self.operator} "
                f"{self.right.source_at(self.level + 1)}")


@dataclass
class Binary(Expression):
    operator: str
    left: Expression
    right: Expression

    @property
    def level(self):
        return BINARY_OPERATORS[self.operator][0]

    def value(self, scope):
        left = self.left.value(scope)
        right = self.right.value(scope)
        return BINARY_OPERATORS[self.operator][1](self.operator, left, right)

    def source(self):
        # Comparisons cannot be chained, all others go from left to right.
        chained = self.level != LEVEL_COMPARE
        left = self.left.source_at(self.level if chained else self.level + 1)
        return f"{left} {self.operator} {self.right.source_at(self.level + 1)}"


@dataclass
class Filtered(Expression):
    """operand | FILTER ARG ..."""
    operand: Expression
    name: str
    arguments: list
    level = LEVEL_FILTER

    def value(self, scope):
        operand = self.operand.value(scope)
        arguments = [argument.value(scope) for argument in self.arguments]
        return FILTERS[self.name][1](self.name, operand, *arguments)

    def source(self):
        words = [self.operand.source(), "|", self.name]
        words += [arg.source_at(LEVEL_PRIMARY) for arg in self.arguments]
        return " ".join(words)


def source_of_list(expressions):
    return ", ".join(expression.source() for expression in expressions)


# -------------------------------------------------- expressions: parser

TOKEN_PATTERN = re.compile(r"""
    (?P<space>\ +)
  | (?P<word>[a-z][a-z0-9_]*)
  | (?P<number>[0-9]+)
  | (?P<text>"[^"]*")
  | (?P<symbol>!=|<=|>=|[|=<>&+\-*/%()\[\],.])
""", re.VERBOSE)


def column_error(column, message):
    return CommandError(f"column {column}: {message}")


@dataclass
class Token:
    type: str       # "word", "number", "text", "symbol" or "end"
    typed: str
    column: int


def tokenize(text, column):
    """Cut the text, which begins at this column, into tokens."""
    tokens = []
    position = 0
    while position < len(text):
        match = TOKEN_PATTERN.match(text, position)
        here = column + position
        if match is None:
            if text[position] == '"':
                raise column_error(here, "text without end")
            raise column_error(here, f"unexpected character {text[position]}")
        if match.lastgroup == "number" and int(match.group()) > MAX_NUMBER:
            raise column_error(here, "number too large")
        if match.lastgroup != "space":
            tokens.append(Token(match.lastgroup, match.group(), here))
        position = match.end()
    tokens.append(Token("end", "end", column + len(text.rstrip(" "))))
    return tokens


class Parser:
    """A recursive descent parser for one text.

    It never looks further than the current token, so the token at which it
    stops is always the first one that cannot continue a valid text.
    """

    def __init__(self, text, column):
        self.tokens = tokenize(text, column)
        self.position = 0

    @property
    def current(self):
        return self.tokens[self.position]

    def advance(self):
        token = self.current
        self.position += 1
        return token

    def unexpected(self):
        return column_error(self.current.column,
                            f"unexpected {self.current.typed}")

    def at(self, *operators):
        """Is the current token one of these symbols or words?"""
        return (self.current.type in ("symbol", "word")
                and self.current.typed in operators)

    def accept(self, operator):
        if self.at(operator):
            self.advance()
            return True
        return False

    def expect(self, operator):
        if not self.accept(operator):
            raise self.unexpected()

    def expect_name(self):
        if self.current.type != "word" or not is_name(self.current.typed):
            raise self.unexpected()
        return self.advance().typed

    def expect_end(self):
        if self.current.type != "end":
            raise self.unexpected()

    def expression_list(self):
        expressions = [self.expression()]
        while self.accept(","):
            expressions.append(self.expression())
        return expressions

    def expression(self):
        result = self.disjunction()
        while self.accept("|"):
            token = self.current
            name = self.expect_name()
            if name not in FILTERS:
                raise column_error(token.column, f"unknown filter {name}")
            count = FILTERS[name][0]
            result = Filtered(result, name,
                              [self.primary() for _ in range(count)])
        return result

    def disjunction(self):
        result = self.conjunction()
        while self.accept("or"):
            result = Logic("or", result, self.conjunction())
        return result

    def conjunction(self):
        result = self.negation()
        while self.accept("and"):
            result = Logic("and", result, self.negation())
        return result

    def negation(self):
        if self.accept("not"):
            return Not(self.negation())
        return self.comparison()

    def comparison(self):
        left = self.operation(LEVEL_JOIN)
        if self.at("=", "!=", "<", "<=", ">", ">=", "in"):
            operator = self.advance().typed
            return Binary(operator, left, self.operation(LEVEL_JOIN))
        return left

    def operation(self, level):
        """Operators of the levels from & to *, done from left to right."""
        if level == LEVEL_NEGATE:
            return self.signed()
        operators = [operator for operator, (its_level, _)
                     in BINARY_OPERATORS.items() if its_level == level]
        result = self.operation(level + 1)
        while self.at(*operators):
            operator = self.advance().typed
            result = Binary(operator, result, self.operation(level + 1))
        return result

    def signed(self):
        if self.accept("-"):
            return Negate(self.signed())
        return self.primary()

    def primary(self):
        token = self.current
        if token.type == "number":
            self.advance()
            result = Literal(int(token.typed))
        elif token.type == "text":
            self.advance()
            result = Literal(token.typed[1:-1])
        elif self.accept("("):
            result = self.expression()
            self.expect(")")
        else:
            result = Variable(self.expect_name())
        while True:
            if self.accept("."):
                result = Member(result, self.expect_name())
            elif self.accept("["):
                result = Index(result, self.expression())
                self.expect("]")
            else:
                return result


def parse_expression(text, column):
    parser = Parser(text, column)
    result = parser.expression()
    parser.expect_end()
    return result


def parse_expression_list(text, column):
    parser = Parser(text, column)
    result = parser.expression_list()
    parser.expect_end()
    return result


# ------------------------------------------------------- template lines

class TemplateLine:
    """A text line or a statement of a template.

    parse(line, parser) makes a statement of what follows its word,
    run(renderer, scope, output) does it, adding the lines that it gives to
    the output, and head() is its text for show. Every one keeps the number of
    its input line as "line".
    """

    def run(self, renderer, scope, output):
        raise NotImplementedError

    def head(self):
        raise NotImplementedError

    def show(self, indent):
        return [indent + self.head()]


@dataclass
class TextLine(TemplateLine):
    """Its parts are (raw text, literal text) or (None, expression)."""
    line: int
    parts: list

    def run(self, renderer, scope, output):
        pieces = []
        for raw, content in self.parts:
            if raw is None:
                content = need_text("insertion", content.value(scope))
            pieces.append(content)
        output.append(checked_text("".join(pieces)))

    def head(self):
        return "".join("{" + content.source() + "}" if raw is None else raw
                       for raw, content in self.parts)


@dataclass
class Let(TemplateLine):
    line: int
    name: str
    expression: Expression

    @classmethod
    def parse(cls, line, parser):
        name = parser.expect_name()
        parser.expect("=")
        return cls(line, name, parser.expression())

    def run(self, renderer, scope, output):
        scope.variables[self.name] = self.expression.value(scope)

    def head(self):
        return f"% let {self.name} = {self.expression.source()}"


@dataclass
class Call(TemplateLine):
    line: int
    name: str
    arguments: list

    @classmethod
    def parse(cls, line, parser):
        name = parser.expect_name()
        arguments = []
        if parser.accept("with"):
            arguments = parser.expression_list()
        return cls(line, name, arguments)

    def run(self, renderer, scope, output):
        values = [argument.value(scope) for argument in self.arguments]
        renderer.call(self.name, values, output)

    def head(self):
        if not self.arguments:
            return f"% call {self.name}"
        return f"% call {self.name} with {source_of_list(self.arguments)}"


@dataclass
class Block(TemplateLine):
    """A statement with other lines inside, up to its end."""
    line: int
    body: list = field(default_factory=list, init=False)
    else_body: list = field(default=None, init=False)    # None: no else

    can_have_else = False

    def show(self, indent):
        result = [indent + self.head()]
        for item in self.body:
            result += item.show(indent + "  ")
        if self.else_body is not None:
            result.append(indent + "% else")
            for item in self.else_body:
                result += item.show(indent + "  ")
        result.append(indent + "% end")
        return result


@dataclass
class For(Block):
    value_name: str
    key_name: str       # or None
    source: Expression

    can_have_else = True

    @classmethod
    def parse(cls, line, parser):
        value_name = parser.expect_name()
        key_name = parser.expect_name() if parser.accept(",") else None
        parser.expect("in")
        return cls(line, value_name, key_name, parser.expression())

    def run(self, renderer, scope, output):
        source = need("for", self.source.value(scope), list, dict)
        if not source:
            renderer.run_lines(self.else_body or [], scope, output)
            return
        if isinstance(source, dict):
            pairs = source.items()
        else:
            pairs = enumerate(source, 1)
        for key, value in pairs:
            scope.variables[self.value_name] = value
            if self.key_name is not None:
                scope.variables[self.key_name] = key
            renderer.run_lines(self.body, scope, output)

    def head(self):
        names = self.value_name
        if self.key_name is not None:
            names += f", {self.key_name}"
        return f"% for {names} in {self.source.source()}"


@dataclass
class If(Block):
    condition: Expression

    can_have_else = True

    @classmethod
    def parse(cls, line, parser):
        return cls(line, parser.expression())

    def run(self, renderer, scope, output):
        chosen = self.body if self.condition.value(scope) else self.else_body
        renderer.run_lines(chosen or [], scope, output)

    def head(self):
        return f"% if {self.condition.source()}"


@dataclass
class Prefix(Block):
    text: Expression

    @classmethod
    def parse(cls, line, parser):
        return cls(line, parser.expression())

    def run(self, renderer, scope, output):
        text = need_text("prefix", self.text.value(scope))
        inner = []
        renderer.run_lines(self.body, scope, inner)
        output += [checked_text(text + line) for line in inner]

    def head(self):
        return f"% prefix {self.text.source()}"


@dataclass
class Join(Block):
    separator: Expression

    @classmethod
    def parse(cls, line, parser):
        return cls(line, parser.expression())

    def run(self, renderer, scope, output):
        separator = need_text("join", self.separator.value(scope))
        inner = []
        renderer.run_lines(self.body, scope, inner)
        if inner:
            output.append(checked_text(separator.join(inner)))

    def head(self):
        return f"% join {self.separator.source()}"


STATEMENTS = {"let": Let, "call": Call, "for": For, "if": If,
              "prefix": Prefix, "join": Join}


@dataclass
class Template:
    name: str
    parameters: list
    lines: list

    def show(self):
        result = [" ".join(["template", self.name] + self.parameters)]
        for line in self.lines:
            result += line.show("  ")
        result.append("end")
        return result


# ------------------------------------------------------ template parser

def parse_text_line(line):
    text = line.text
    parts = []
    position = 0
    while position < len(text):
        column = line.column + position
        pair = text[position:position + 2]
        if pair in ("{{", "}}"):
            parts.append((pair, pair[0]))
            position += 2
        elif text[position] == "}":
            raise column_error(column, "} without {")
        elif text[position] == "{":
            end = text.find("}", position)
            if end < 0:
                raise column_error(column, "{ without }")
            inside = text[position + 1:end]
            parts.append((None, parse_expression(inside, column + 1)))
            position = end + 1
        else:
            literal = re.compile(r"[^{}]+").match(text, position).group()
            parts.append((literal, literal))
            position += len(literal)
    return TextLine(line.number, parts)


class TemplateParser:
    """Reads the lines of a template and collects the errors in them."""

    def __init__(self):
        self.lines = []
        self.open_blocks = []       # pairs (word, Block)
        self.errors = []

    def parse(self, block):
        """Return the template lines, or None if there are errors."""
        for line in block:
            try:
                if line.text.startswith("%"):
                    self.read_statement(line)
                else:
                    self.add(parse_text_line(line))
            except CommandError as error:
                self.errors.append((line.number, error.message))
        for word, statement in self.open_blocks:
            self.errors.append((statement.line, f"{word} is not ended"))
        return None if self.errors else self.lines

    def add(self, item):
        if not self.open_blocks:
            self.lines.append(item)
            return
        block = self.open_blocks[-1][1]
        if block.else_body is None:
            block.body.append(item)
        else:
            block.else_body.append(item)

    def read_statement(self, line):
        match = re.fullmatch(r"(% *)([^ ]*)(.*)", line.text)
        word = match.group(2)
        rest = match.group(3)
        column = line.column + match.start(3)
        if not word:
            raise CommandError("empty statement")
        if word in ("else", "end"):
            self.read_else_or_end(word)
            Parser(rest, column).expect_end()
        elif word in STATEMENTS:
            self.read_beginning(line, word, rest, column)
        else:
            raise CommandError(f"unknown statement {word}")

    def read_else_or_end(self, word):
        block = self.open_blocks[-1][1] if self.open_blocks else None
        if word == "end" and block is not None:
            self.open_blocks.pop()
        elif (word == "else" and block is not None and block.can_have_else
              and block.else_body is None):
            block.else_body = []
        else:
            raise CommandError(f"{word} does not fit here")

    def read_beginning(self, line, word, rest, column):
        """Read any statement but else and end."""
        statement_class = STATEMENTS[word]
        try:
            parser = Parser(rest, column)
            statement = statement_class.parse(line.number, parser)
            parser.expect_end()
        except CommandError:
            if issubclass(statement_class, Block):
                # It still begins here, so that its else and end fit.
                stand_in = Block(line.number)
                stand_in.can_have_else = statement_class.can_have_else
                self.open_blocks.append((word, stand_in))
            raise
        self.add(statement)
        if isinstance(statement, Block):
            self.open_blocks.append((word, statement))


# ------------------------------------------------------------- renderer

class RenderStopped(Exception):
    """An error at a line of a template."""

    def __init__(self, line, message):
        super().__init__(message)
        self.line = line
        self.message = message


def find_template(templates, name, value_count):
    """Get a template that is to be filled with so many values."""
    if name not in templates:
        raise CalculationError(f"no template {name}")
    template = templates[name]
    if len(template.parameters) != value_count:
        raise CalculationError(
            f"{name} takes {len(template.parameters)} values")
    return template


class Renderer:
    """Does one render command."""

    def __init__(self, templates, global_values):
        self.templates = templates
        self.global_values = global_values
        self.steps = 0
        self.active = 0

    def call(self, name, values, output):
        template = find_template(self.templates, name, len(values))
        if self.active >= MAX_ACTIVE_TEMPLATES:
            raise CalculationError("calls nested too deep")
        self.active += 1
        variables = dict(zip(template.parameters, values))
        scope = Scope(self.global_values, variables)
        self.run_lines(template.lines, scope, output)
        self.active -= 1

    def run_lines(self, lines, scope, output):
        for item in lines:
            try:
                self.steps += 1
                if self.steps > MAX_STEPS:
                    raise CalculationError("too many steps")
                item.run(self, scope, output)
            except CalculationError as error:
                raise RenderStopped(item.line, error.message) from None


# ----------------------------------------------------------------- data

def parse_data(block):
    """Read the lines of a data block; return the record and its size."""
    root = {}
    open_parts = [root]
    count = 0
    for line in block:
        container = open_parts[-1]
        text = line.text
        if len(open_parts) > 1 and text == (
                "]" if isinstance(container, list) else "}"):
            open_parts.pop()
            continue
        if isinstance(container, list):
            if not text.startswith("-"):
                raise CommandError("bad line", line.number)
            key, content = None, text[1:].strip(" ")
        else:
            key, colon, content = text.partition(":")
            if not colon or not is_name(key):
                raise CommandError("bad line", line.number)
            if key in container:
                raise CommandError(f"{key} is there twice", line.number)
            content = content.strip(" ")
        if content in ("[", "{"):
            value = [] if content == "[" else {}
            open_parts.append(value)
        else:
            value = value_from_text(content)
            count += 1
        if key is None:
            container.append(value)
        else:
            container[key] = value
    if len(open_parts) > 1:
        raise CommandError(f"{len(open_parts) - 1} parts are open")
    return root, count


def parse_path(word):
    """Cut a PATH into names and positions; return None if it is wrong."""
    first, *others = word.split(".")
    if not is_name(first):
        return None
    parts = [first]
    for part in others:
        if is_name(part):
            parts.append(part)
        elif (re.fullmatch("[0-9]+", part)
              and 1 <= int(part) <= MAX_POSITION):
            parts.append(int(part))
        else:
            return None
    return parts


def has_part(container, part):
    if isinstance(container, list):
        return isinstance(part, int) and part <= len(container)
    return part in container


def get_part(container, part):
    return container[part - 1 if isinstance(container, list) else part]


class DataStore:
    """The global values, which can be reached by paths."""

    def __init__(self):
        self.values = {}

    def find(self, path, may_add):
        """Return the container of the last part of the path.

        With may_add the last part can also be one that could be added.
        """
        container = self.values
        for index, part in enumerate(path):
            before = ".".join(str(p) for p in path[:index])
            if not isinstance(container, (list, dict)):
                raise CommandError(f"{before} has no parts")
            is_last = index == len(path) - 1
            if not has_part(container, part) and not (
                    may_add and is_last and self.can_add(container, part)):
                if index == 0:
                    raise CommandError(f"no value {part}")
                raise CommandError(f"{before} has no part {part}")
            if is_last:
                return container
            container = get_part(container, part)
        raise ValueError("empty path")

    @staticmethod
    def can_add(container, part):
        if isinstance(container, list):
            return part == len(container) + 1
        return isinstance(part, str)

    def set(self, path, value):
        container = self.find(path, may_add=True)
        part = path[-1]
        if isinstance(container, dict):
            container[part] = value
        else:
            container[part - 1:part] = [value]

    def drop(self, path):
        container = self.find(path, may_add=False)
        part = path[-1]
        del container[part - 1 if isinstance(container, list) else part]


# ------------------------------------------------------------- commands

@dataclass
class Line:
    """An input line without the spaces around it."""
    number: int
    column: int         # of the first character of the text
    text: str


def read_lines(source):
    """Return all lines that are not to be ignored."""
    lines = []
    for number, raw in enumerate(source.split("\n"), 1):
        text = raw.strip(" ")
        if text and not text.startswith("#"):
            lines.append(Line(number, raw.index(text) + 1, text))
    return lines


def wrong_number_of_fields():
    return CommandError("wrong number of fields")


def check_name(word):
    if not is_name(word):
        raise CommandError(f"bad field {word}")
    return word


def check_path(word):
    path = parse_path(word)
    if path is None:
        raise CommandError(f"bad field {word}")
    return path


class Interpreter:
    BLOCK_COMMANDS = {"data", "template"}

    def __init__(self, lines):
        self.lines = lines
        self.position = 0
        self.output = []
        self.data = DataStore()
        self.templates = {}
        self.commands = {
            "data": self.do_data,
            "set": self.do_set,
            "drop": self.do_drop,
            "print": self.do_print,
            "template": self.do_template,
            "render": self.do_render,
            "show": self.do_show,
        }

    def run(self):
        while self.position < len(self.lines):
            line = self.lines[self.position]
            self.position += 1
            try:
                self.execute(line)
            except CommandError as error:
                self.report(error.line or line.number, error.message)
        return self.output

    def report(self, line_number, message):
        self.output.append(f"line {line_number}: {message}")

    def execute(self, line):
        word, *fields = line.text.split()
        if word not in self.commands:
            raise CommandError(f"unknown command {word}")
        if word in self.BLOCK_COMMANDS:
            # The block is taken first: it is skipped if the fields are wrong.
            self.commands[word](fields, self.take_block())
        else:
            self.commands[word](line, fields)

    def take_block(self):
        """Take the lines up to the next end; return None without an end."""
        start = self.position
        while self.position < len(self.lines):
            self.position += 1
            if self.lines[self.position - 1].text == "end":
                return self.lines[start:self.position - 1]
        return None

    @staticmethod
    def text_after(line, word_count):
        """Return what follows so many words of the line, and its column."""
        match = re.match(rf"(?:[^ ]+ *){{{word_count}}}", line.text)
        return line.text[match.end():], line.column + match.end()

    def do_data(self, fields, block):
        if len(fields) != 1:
            raise wrong_number_of_fields()
        name = check_name(fields[0])
        if block is None:
            raise CommandError("data without end")
        record, count = parse_data(block)
        self.data.values[name] = record
        self.output.append(f"data {name}: {count} values")

    def do_set(self, line, fields):
        if len(fields) < 2:
            raise wrong_number_of_fields()
        path = check_path(fields[0])
        text, _ = self.text_after(line, 2)
        self.data.set(path, value_from_text(text))

    def do_drop(self, line, fields):
        if len(fields) != 1:
            raise wrong_number_of_fields()
        self.data.drop(check_path(fields[0]))

    def do_print(self, line, fields):
        if not fields:
            raise wrong_number_of_fields()
        expression = parse_expression(*self.text_after(line, 1))
        value = expression.value(Scope(self.data.values))
        self.output.append(show_value(value))

    def do_template(self, fields, block):
        if not fields:
            raise wrong_number_of_fields()
        name, *parameters = [check_name(word) for word in fields]
        if block is None:
            raise CommandError("template without end")
        for index, parameter in enumerate(parameters):
            if parameter in parameters[:index]:
                raise CommandError(f"{parameter} is there twice")
        parser = TemplateParser()
        lines = parser.parse(block)
        if lines is None:
            for line_number, message in parser.errors:
                self.report(line_number, message)
            return
        self.templates[name] = Template(name, parameters, lines)
        self.output.append(f"template {name}: {len(block)} lines")

    def do_render(self, line, fields):
        if len(fields) in (0, 2):
            raise wrong_number_of_fields()
        name = check_name(fields[0])
        arguments = []
        if len(fields) > 1:
            if fields[1] != "with":
                raise CommandError(f"bad field {fields[1]}")
            arguments = parse_expression_list(*self.text_after(line, 3))
        find_template(self.templates, name, len(arguments))
        scope = Scope(self.data.values)
        values = [argument.value(scope) for argument in arguments]
        rendered = []
        try:
            renderer = Renderer(self.templates, self.data.values)
            renderer.call(name, values, rendered)
        except RenderStopped as stop:
            raise CommandError(
                f"stopped at line {stop.line}: {stop.message}") from None
        stripped = [text.rstrip(" ") for text in rendered]
        printed = [text for text in stripped if text]
        self.output += printed or ["nothing to print"]

    def do_show(self, line, fields):
        if len(fields) != 1:
            raise wrong_number_of_fields()
        name = check_name(fields[0])
        if name not in self.templates:
            raise CommandError(f"no template {name}")
        self.output += self.templates[name].show()


def main():
    for text in Interpreter(read_lines(sys.stdin.read())).run():
        print(text)


if __name__ == "__main__":
    # Data can be nested deeply, and nested values are handled recursively.
    sys.setrecursionlimit(1000000)
    threading.stack_size(512 * 1024 * 1024)
    thread = threading.Thread(target=main)
    thread.start()
    thread.join()
