"""Keep data and templates of texts, and fill the templates with the data.

Commands are read from standard input, one per line; the answers are printed.

The parts of the program, from the bottom up: values, filters, expressions
(tokens, nodes, parser), templates (nodes, parser, rendering), stored data
(blocks and paths) and the commands.

The KINDs of values are kept as None, int, str, list and dict.
"""

import re
import sys
from dataclasses import dataclass, field

LARGEST_NUMBER = 999999999999
LONGEST_TEXT = 10000
MOST_STEPS = 100000
MOST_TEMPLATES_AT_WORK = 40
LARGEST_POSITION = 9999

RESERVED = ("and", "or", "not", "in")
NAME_PATTERN = r"[a-z][a-z0-9_]*"


class CommandError(Exception):
    """A command, or a line of a block, failed; the text is the message."""


class CalculationError(CommandError):
    """A value cannot be calculated."""


class StoppedError(CommandError):
    """A template could not be filled."""


def is_name(text):
    return bool(re.fullmatch(NAME_PATTERN, text)) and text not in RESERVED


# ---------------------------------------------------------------- values

KIND_NAMES = {type(None): "nothing", int: "number", str: "text",
              list: "list", dict: "record"}


def require(operator, value, *kinds):
    """Check that the value is of one of the kinds and return it."""
    if type(value) not in kinds:
        raise CalculationError(
            f"{operator} cannot take {KIND_NAMES[type(value)]}")
    return value


def require_text(operator, value):
    """Check that the value can be a text and return this text."""
    return str(require(operator, value, str, int))


def checked_number(value):
    if abs(value) > LARGEST_NUMBER:
        raise CalculationError("number too large")
    return value


def checked_text(value):
    if len(value) > LONGEST_TEXT:
        raise CalculationError("text too long")
    return value


def text_to_value(text):
    """Make a number of a text that is written exactly like one."""
    if re.fullmatch(r"0|-?[1-9][0-9]{0,11}", text):
        return int(text)
    return text


def value_text(value):
    """Write a value as print does."""
    if value is None:
        return "nothing"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, list):
        return "[" + ", ".join(map(value_text, value)) + "]"
    parts = [f"{key}: {value_text(part)}" for key, part in value.items()]
    return "{" + ", ".join(parts) + "}"


# ---------------------------------------------------------------- filters

def sort_key(value):
    """Order numbers by size, then texts in ASCII order."""
    if isinstance(value, int):
        return (0, value, "")
    return (1, 0, value)


def sorted_list(word, values):
    require(word, values, list)
    for value in values:
        require(word, value, int, str)
    return sorted(values, key=sort_key)


def records_and_key(word, values, key):
    """Check the operands of the filters that look at keys of records."""
    require(word, values, list)
    key = require_text(word, key)
    for value in values:
        require(word, value, dict)
    return values, key


def filter_upper(word, value):
    return require_text(word, value).upper()


def filter_lower(word, value):
    return require_text(word, value).lower()


def filter_size(word, value):
    if isinstance(value, (list, dict)):
        return len(value)
    return len(require_text(word, value))


def filter_money(word, value):
    require(word, value, int)
    sign = "-" if value < 0 else ""
    return f"{sign}{abs(value) // 100}.{abs(value) % 100:02}"


def filter_first(word, value):
    require(word, value, list)
    return value[0] if value else None


def filter_last(word, value):
    require(word, value, list)
    return value[-1] if value else None


def filter_min(word, value):
    return filter_first(word, sorted_list(word, value))


def filter_max(word, value):
    return filter_last(word, sorted_list(word, value))


def filter_sum(word, value):
    require(word, value, list)
    return checked_number(sum(require(word, part, int) for part in value))


def filter_keys(word, value):
    return list(require(word, value, dict))


def checked_width(word, value, width):
    text = require_text(word, value)
    require(word, width, int)
    if width > LONGEST_TEXT:
        raise CalculationError("text too long")
    return text, max(width, 0)


def filter_pad(word, value, width):
    text, width = checked_width(word, value, width)
    return text.ljust(width)


def filter_right(word, value, width):
    text, width = checked_width(word, value, width)
    return text.rjust(width)


def filter_cut(word, value, length):
    text = require_text(word, value)
    return text[:max(require(word, length, int), 0)]


def filter_join(word, value, separator):
    require(word, value, list)
    separator = require_text(word, separator)
    return checked_text(
        separator.join([require_text(word, part) for part in value]))


def filter_split(word, value, separator):
    text = require_text(word, value)
    separator = require_text(word, separator)
    pieces = text.split(separator) if separator else text
    return [text_to_value(piece) for piece in pieces]


def filter_by(word, value, key):
    records, key = records_and_key(word, value, key)
    for record in records:
        require(word, record.get(key), int, str)
    return sorted(records, key=lambda record: sort_key(record[key]))


def filter_pick(word, value, key):
    records, key = records_and_key(word, value, key)
    return [record[key] for record in records if key in record]


def filter_where(word, value, key, wanted):
    records, key = records_and_key(word, value, key)
    return [record for record in records if record.get(key) == wanted]


def filter_group(word, value, key):
    records, key = records_and_key(word, value, key)
    groups = {}
    for record in records:
        group_value = require(word, record.get(key), int, str)
        groups.setdefault(group_value, []).append(record)
    return [{"key": group_value, "items": items}
            for group_value, items in groups.items()]


def filter_default(_word, value, other):
    return other if value is None else value


# How many ARGs each filter needs, and the function that gets the name of the
# filter (for its messages), the value and the ARGs.
FILTERS = {
    "upper": (0, filter_upper),
    "lower": (0, filter_lower),
    "size": (0, filter_size),
    "money": (0, filter_money),
    "first": (0, filter_first),
    "last": (0, filter_last),
    "sort": (0, sorted_list),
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
    "default": (1, filter_default),
}


# ---------------------------------------------------------------- operators

def compare(operator, left, right):
    require(operator, left, int, str)
    require(operator, right, type(left))
    return int({"<": left < right, "<=": left <= right,
                ">": left > right, ">=": left >= right}[operator])


def is_in(operator, left, right):
    require(operator, right, list, dict, str, int)
    if isinstance(right, list):
        return int(left in right)
    left = require_text(operator, left)
    return int(left in (right if isinstance(right, dict) else str(right)))


def concatenate(operator, left, right):
    left = require_text(operator, left)
    return checked_text(left + require_text(operator, right))


def calculate(operator, left, right):
    require(operator, left, int)
    require(operator, right, int)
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


# How strongly operators bind, from the weakest to the strongest.
PIPE, OR, AND, NOT, COMPARISON, JOINING, SUM, PRODUCT, MINUS, PRIMARY = (
    range(10))

BINARY_LEVELS = {
    "or": OR, "and": AND,
    "=": COMPARISON, "!=": COMPARISON, "<": COMPARISON, "<=": COMPARISON,
    ">": COMPARISON, ">=": COMPARISON, "in": COMPARISON,
    "&": JOINING, "+": SUM, "-": SUM,
    "*": PRODUCT, "/": PRODUCT, "%": PRODUCT,
}

# "or" and "and" are missing: they do not always need their right operand.
BINARY_FUNCTIONS = {
    "=": lambda operator, left, right: int(left == right),
    "!=": lambda operator, left, right: int(left != right),
    "<": compare, "<=": compare, ">": compare, ">=": compare,
    "in": is_in, "&": concatenate,
    "+": calculate, "-": calculate, "*": calculate, "/": calculate,
    "%": calculate,
}


# ---------------------------------------------------------------- expressions

class Node:
    """A part of an expression.

    `level` says how strongly its operator binds. evaluate gets a function
    that looks up a NAME.
    """
    level = PRIMARY

    def evaluate(self, look_up):
        raise NotImplementedError

    def __str__(self):
        raise NotImplementedError

    def text_at(self, level):
        """The text for a place where at least this level is needed."""
        return str(self) if self.level >= level else f"({self})"


@dataclass
class Constant(Node):
    value: object

    def evaluate(self, look_up):
        return self.value

    def __str__(self):
        return value_text(self.value)


@dataclass
class Name(Node):
    name: str

    def evaluate(self, look_up):
        return look_up(self.name)

    def __str__(self):
        return self.name


@dataclass
class KeyPart(Node):
    """RECORD.NAME"""
    base: Node
    key: str

    def evaluate(self, look_up):
        base = require(".", self.base.evaluate(look_up), dict, type(None))
        return None if base is None else base.get(self.key)

    def __str__(self):
        return f"{self.base.text_at(PRIMARY)}.{self.key}"


@dataclass
class IndexPart(Node):
    """RECORD[EXPR] or LIST[EXPR]"""
    base: Node
    index: Node

    def evaluate(self, look_up):
        base = self.base.evaluate(look_up)
        index = self.index.evaluate(look_up)
        require("[]", base, list, dict, type(None))
        if base is None:
            return None
        if isinstance(base, dict):
            return base.get(require_text("[]", index))
        require("[]", index, int)
        return base[index - 1] if 1 <= index <= len(base) else None

    def __str__(self):
        return f"{self.base.text_at(PRIMARY)}[{self.index}]"


@dataclass
class Not(Node):
    operand: Node
    level = NOT

    def evaluate(self, look_up):
        return int(not self.operand.evaluate(look_up))

    def __str__(self):
        return f"not {self.operand.text_at(NOT)}"


@dataclass
class Minus(Node):
    operand: Node
    level = MINUS

    def evaluate(self, look_up):
        return -require("-", self.operand.evaluate(look_up), int)

    def __str__(self):
        return f"-{self.operand.text_at(MINUS)}"


@dataclass
class Binary(Node):
    operator: str
    left: Node
    right: Node

    @property
    def level(self):
        return BINARY_LEVELS[self.operator]

    def evaluate(self, look_up):
        left = self.left.evaluate(look_up)
        if self.operator == "or":
            return left or self.right.evaluate(look_up)
        if self.operator == "and":
            return left and self.right.evaluate(look_up)
        right = self.right.evaluate(look_up)
        return BINARY_FUNCTIONS[self.operator](self.operator, left, right)

    def __str__(self):
        # Comparisons cannot follow one another, all others go left to right.
        left_level = self.level + (self.level == COMPARISON)
        return (f"{self.left.text_at(left_level)} {self.operator} "
                f"{self.right.text_at(self.level + 1)}")


@dataclass
class Filtered(Node):
    value: Node
    filter: str
    args: list
    level = PIPE

    def evaluate(self, look_up):
        value = self.value.evaluate(look_up)
        args = [arg.evaluate(look_up) for arg in self.args]
        _, function = FILTERS[self.filter]
        return function(self.filter, value, *args)

    def __str__(self):
        args = [arg.text_at(PRIMARY) for arg in self.args]
        return " ".join([f"{self.value} | {self.filter}", *args])


# ---------------------------------------------------------------- reading them

@dataclass
class Token:
    sort: str       # word, number, text, symbol or end
    text: str       # as typed
    column: int


TOKEN_PATTERN = re.compile(
    rf"""(?P<word>{NAME_PATTERN})
       | (?P<number>[0-9]+)
       | (?P<text>"[^"]*")
       | (?P<symbol>!=|<=|>=|[=<>&+\-*/%|()\[\],.])""", re.VERBOSE)


def tokenize(text, column):
    """Cut a text, which begins at this column of its line, into tokens."""
    tokens = []
    position = 0
    end = len(text.rstrip(" "))
    while position < end:
        if text[position] == " ":
            position += 1
            continue
        here = column + position
        match = TOKEN_PATTERN.match(text, position)
        if not match:
            if text[position] == '"':
                raise CommandError(f"column {here}: text without end")
            raise CommandError(
                f"column {here}: unexpected character {text[position]}")
        if match.lastgroup == "number" and int(match[0]) > LARGEST_NUMBER:
            raise CommandError(f"column {here}: number too large")
        tokens.append(Token(match.lastgroup, match[0], here))
        position = match.end()
    tokens.append(Token("end", "", column + end))
    return tokens


class Parser:
    """Reads one text by recursive descent.

    Every method takes tokens as long as they can continue a valid text, so
    the first one that cannot is always the one in the message.
    """

    def __init__(self, text, column):
        self.tokens = tokenize(text, column)
        self.position = 0

    # ---- tokens

    @property
    def token(self):
        return self.tokens[self.position]

    def unexpected(self):
        token = self.token
        what = "end" if token.sort == "end" else token.text
        return CommandError(f"column {token.column}: unexpected {what}")

    def at(self, *texts):
        """Is the present token one of these words or symbols?"""
        return self.token.sort in ("word", "symbol") and (
            self.token.text in texts)

    def take(self):
        token = self.token
        self.position += 1
        return token

    def accept(self, text):
        if self.at(text):
            self.take()
            return True
        return False

    def expect(self, text):
        if not self.accept(text):
            raise self.unexpected()

    def expect_name(self):
        if self.token.sort != "word" or self.token.text in RESERVED:
            raise self.unexpected()
        return self.take().text

    def expect_end(self):
        if self.token.sort != "end":
            raise self.unexpected()

    # ---- expressions

    def expression(self):
        node = self._binary(OR)
        while self.accept("|"):
            node = self._filter(node)
        return node

    def expressions(self):
        """One or more expressions with commas between them."""
        nodes = [self.expression()]
        while self.accept(","):
            nodes.append(self.expression())
        return nodes

    def _filter(self, value):
        token = self.token
        word = self.expect_name()
        if word not in FILTERS:
            raise CommandError(f"column {token.column}: unknown filter {word}")
        arg_count, _ = FILTERS[word]
        return Filtered(value, word,
                        [self._primary() for _ in range(arg_count)])

    def _binary(self, level):
        """An expression whose operators have at least this level."""
        if level == NOT:
            return self._not()
        if level == MINUS:
            return self._minus()
        node = self._binary(level + 1)
        while self._at_operator(level):
            operator = self.take().text
            node = Binary(operator, node, self._binary(level + 1))
            if level == COMPARISON:
                break
        return node

    def _at_operator(self, level):
        return (self.token.sort in ("word", "symbol")
                and BINARY_LEVELS.get(self.token.text) == level)

    def _not(self):
        if self.accept("not"):
            return Not(self._not())
        return self._binary(COMPARISON)

    def _minus(self):
        if self.accept("-"):
            return Minus(self._minus())
        return self._primary()

    def _primary(self):
        token = self.token
        if token.sort == "number":
            node = Constant(int(self.take().text))
        elif token.sort == "text":
            node = Constant(self.take().text[1:-1])
        elif self.accept("("):
            node = self.expression()
            self.expect(")")
        else:
            node = Name(self.expect_name())
        while True:
            if self.accept("."):
                node = KeyPart(node, self.expect_name())
            elif self.accept("["):
                node = IndexPart(node, self.expression())
                self.expect("]")
            else:
                return node


def parse_expression(text, column):
    parser = Parser(text, column)
    node = parser.expression()
    parser.expect_end()
    return node


def parse_expressions(text, column):
    parser = Parser(text, column)
    nodes = parser.expressions()
    parser.expect_end()
    return nodes


def expressions_text(nodes):
    return ", ".join(map(str, nodes))


# ---------------------------------------------------------------- templates

@dataclass(eq=False)
class Template:
    name: str
    params: list
    body: list = field(default_factory=list)

    def show(self):
        lines = [" ".join(["template", self.name, *self.params])]
        for statement in self.body:
            lines += statement.show("  ")
        return lines + ["end"]


class Rendering:
    """One render command at work: the templates and what is counted."""

    def __init__(self, templates, global_values):
        self.templates = templates
        self.global_values = global_values
        self.steps = 0
        self.at_work = 0

    def find(self, name, value_count):
        if name not in self.templates:
            raise CalculationError(f"no template {name}")
        template = self.templates[name]
        if len(template.params) != value_count:
            raise CalculationError(
                f"{name} takes {len(template.params)} values")
        return template

    def fill(self, template, values):
        """The lines that a template gives with these values."""
        self.at_work += 1
        frame = Frame(self, dict(zip(template.params, values)))
        lines = frame.run(template.body)
        self.at_work -= 1
        return lines


class Frame:
    """A template at work, with its variables."""

    def __init__(self, rendering, variables):
        self.rendering = rendering
        self.variables = variables

    def look_up(self, name):
        if name in self.variables:
            return self.variables[name]
        return self.rendering.global_values.get(name)

    def run(self, statements):
        lines = []
        for statement in statements:
            try:
                self.rendering.steps += 1
                if self.rendering.steps > MOST_STEPS:
                    raise CalculationError("too many steps")
                lines += statement.run(self)
            except CalculationError as error:
                raise StoppedError(f"stopped at line {statement.line_number}: "
                                   f"{error}") from None
        return lines


@dataclass(eq=False)
class Statement:
    """A line of a template, with the lines inside if there are any."""
    line_number: int

    def run(self, frame):
        """Do the line and return the lines that this gives."""
        raise NotImplementedError

    def head(self):
        """The line as show prints it."""
        raise NotImplementedError

    def show(self, indent):
        return [indent + self.head()]


@dataclass(eq=False)
class TextLine(Statement):
    parts: list     # texts as typed (with doubled braces) and nodes
    # the same with single braces, as it is needed for running
    ready_parts: list = field(init=False)

    def __post_init__(self):
        self.ready_parts = [
            part.replace("{{", "{").replace("}}", "}")
            if isinstance(part, str) else part for part in self.parts]

    def run(self, frame):
        texts = [
            part if isinstance(part, str)
            else require_text("insertion", part.evaluate(frame.look_up))
            for part in self.ready_parts]
        return [checked_text("".join(texts))]

    def head(self):
        return "".join(part if isinstance(part, str) else f"{{{part}}}"
                       for part in self.parts)


@dataclass(eq=False)
class Let(Statement):
    name: str
    value: Node

    def run(self, frame):
        frame.variables[self.name] = self.value.evaluate(frame.look_up)
        return []

    def head(self):
        return f"% let {self.name} = {self.value}"


@dataclass(eq=False)
class Call(Statement):
    template: str
    args: list

    def run(self, frame):
        rendering = frame.rendering
        values = [arg.evaluate(frame.look_up) for arg in self.args]
        template = rendering.find(self.template, len(values))
        if rendering.at_work >= MOST_TEMPLATES_AT_WORK:
            raise CalculationError("calls nested too deep")
        return rendering.fill(template, values)

    def head(self):
        with_args = f" with {expressions_text(self.args)}" if self.args else ""
        return f"% call {self.template}{with_args}"


@dataclass(eq=False)
class Block(Statement):
    """A statement that goes on to its end."""
    word = ""
    can_have_else = False
    body: list = field(default_factory=list, init=False)
    other: list = field(default=None, init=False)   # the lines after else

    def add(self, statement):
        (self.body if self.other is None else self.other).append(statement)

    def show(self, indent):
        lines = [indent + self.head()]
        for statement in self.body:
            lines += statement.show(indent + "  ")
        if self.other is not None:
            lines.append(f"{indent}% else")
            for statement in self.other:
                lines += statement.show(indent + "  ")
        return lines + [f"{indent}% end"]


@dataclass(eq=False)
class For(Block):
    names: list
    values: Node
    word = "for"
    can_have_else = True

    def run(self, frame):
        values = require("for", self.values.evaluate(frame.look_up),
                         list, dict)
        if not values:
            return frame.run(self.other or [])
        if isinstance(values, dict):
            pairs = [(value, key) for key, value in values.items()]
        else:
            pairs = [(value, i) for i, value in enumerate(values, 1)]
        lines = []
        for pair in pairs:
            frame.variables.update(zip(self.names, pair))
            lines += frame.run(self.body)
        return lines

    def head(self):
        return f"% for {', '.join(self.names)} in {self.values}"


@dataclass(eq=False)
class If(Block):
    condition: Node
    word = "if"
    can_have_else = True

    def run(self, frame):
        if self.condition.evaluate(frame.look_up):
            return frame.run(self.body)
        return frame.run(self.other or [])

    def head(self):
        return f"% if {self.condition}"


@dataclass(eq=False)
class Prefix(Block):
    text: Node
    word = "prefix"

    def run(self, frame):
        prefix = require_text("prefix", self.text.evaluate(frame.look_up))
        return [checked_text(prefix + line) for line in frame.run(self.body)]

    def head(self):
        return f"% prefix {self.text}"


@dataclass(eq=False)
class Join(Block):
    text: Node
    word = "join"

    def run(self, frame):
        separator = require_text("join", self.text.evaluate(frame.look_up))
        lines = frame.run(self.body)
        return [checked_text(separator.join(lines))] if lines else []

    def head(self):
        return f"% join {self.text}"


BLOCKS = {block.word: block for block in (For, If, Prefix, Join)}
STATEMENT_WORDS = (*BLOCKS, "else", "end", "let", "call")


@dataclass
class SourceLine:
    number: int
    raw: str

    @property
    def text(self):
        return self.raw.strip()

    @property
    def column(self):
        """The column of the first character of the text."""
        return len(self.raw) - len(self.raw.lstrip()) + 1

    def after_words(self, count):
        """What follows the first words, and the column where this begins."""
        match = re.match(r"\s*\S+(?:\s+\S+){%d}" % (count - 1), self.raw)
        return self.raw[match.end():], match.end() + 1


def parse_text_line(line):
    text = line.text
    parts = []
    position = plain_start = 0
    while position < len(text):
        column = line.column + position
        if text[position] not in "{}":
            position += 1
        elif text[position:position + 2] in ("{{", "}}"):
            position += 2
        elif text[position] == "}":
            raise CommandError(f"column {column}: }} without {{")
        else:
            end = text.find("}", position)
            if end < 0:
                raise CommandError(f"column {column}: {{ without }}")
            parts.append(text[plain_start:position])
            parts.append(parse_expression(text[position + 1:end], column + 1))
            position = plain_start = end + 1
    parts.append(text[plain_start:])
    return TextLine(line.number, parts)


class TemplateReader:
    """Reads the lines of a template block and collects their errors."""

    def __init__(self, template):
        self.template = template
        self.open_blocks = []
        self.errors = []        # (line number, message)

    def read(self, lines):
        for line in lines:
            try:
                if line.text.startswith("%"):
                    self._read_statement(line)
                else:
                    self._add(parse_text_line(line))
            except CommandError as error:
                self.errors.append((line.number, str(error)))
        for block in self.open_blocks:
            self.errors.append((block.line_number,
                                f"{block.word} is not ended"))

    def _add(self, statement):
        if self.open_blocks:
            self.open_blocks[-1].add(statement)
        else:
            self.template.body.append(statement)

    def _read_statement(self, line):
        match = re.match(r"% *([^ ]*)", line.text)
        word = match[1]
        if not word:
            raise CommandError("empty statement")
        if word not in STATEMENT_WORDS:
            raise CommandError(f"unknown statement {word}")
        rest = line.text[match.end():]
        column = line.column + match.end()
        if word in BLOCKS:
            self._begin_block(line.number, word, rest, column)
        elif word == "else":
            self._begin_other_part()
            Parser(rest, column).expect_end()
        elif word == "end":
            if not self.open_blocks:
                raise CommandError("end does not fit here")
            self.open_blocks.pop()
            Parser(rest, column).expect_end()
        elif word == "let":
            self._add(self._read_let(line.number, Parser(rest, column)))
        else:
            self._add(self._read_call(line.number, Parser(rest, column)))

    def _begin_block(self, line_number, word, rest, column):
        try:
            if word == "for":
                fields = self._read_for(Parser(rest, column))
            else:
                fields = [parse_expression(rest, column)]
        except CommandError:
            # The block begins nevertheless, so that its end is not wrong.
            self.open_blocks.append(
                BLOCKS[word](line_number, *[None] * (1 + (word == "for"))))
            raise
        block = BLOCKS[word](line_number, *fields)
        self._add(block)
        self.open_blocks.append(block)

    def _begin_other_part(self):
        block = self.open_blocks[-1] if self.open_blocks else None
        if not block or not block.can_have_else or block.other is not None:
            raise CommandError("else does not fit here")
        block.other = []

    @staticmethod
    def _read_for(parser):
        names = [parser.expect_name()]
        if parser.accept(","):
            names.append(parser.expect_name())
        parser.expect("in")
        values = parser.expression()
        parser.expect_end()
        return names, values

    @staticmethod
    def _read_let(line_number, parser):
        name = parser.expect_name()
        parser.expect("=")
        value = parser.expression()
        parser.expect_end()
        return Let(line_number, name, value)

    @staticmethod
    def _read_call(line_number, parser):
        name = parser.expect_name()
        args = parser.expressions() if parser.accept("with") else []
        parser.expect_end()
        return Call(line_number, name, args)


# ---------------------------------------------------------------- stored data

class DataError(CommandError):
    """An error on a certain line of a data block."""

    def __init__(self, line_number, message):
        super().__init__(message)
        self.line_number = line_number


def read_data(lines):
    """Read a data block: the record, and how many texts and numbers it has."""
    root = {}
    stack = [root]      # the lists and records that are not finished
    count = 0
    for line in lines:
        text = line.text
        inside = stack[-1]
        is_list = isinstance(inside, list)
        if len(stack) > 1 and text == ("]" if is_list else "}"):
            stack.pop()
            continue
        if is_list:
            match = re.fullmatch(r"-()(.*)", text)
        else:
            match = re.fullmatch(rf"({NAME_PATTERN}):(.*)", text)
        if not match or match[1] in RESERVED:
            raise DataError(line.number, "bad line")
        key, content = match[1], match[2].strip()
        if not is_list and key in inside:
            raise DataError(line.number, f"{key} is there twice")

        if content == "[":
            value = []
        elif content == "{":
            value = {}
        else:
            value = text_to_value(content)
            count += 1
        if is_list:
            inside.append(value)
        else:
            inside[key] = value
        if isinstance(value, (list, dict)):
            stack.append(value)
    if len(stack) > 1:
        raise CommandError(f"{len(stack) - 1} parts are open")
    return root, count


def parse_path(text):
    """The parts of a PATH: texts for keys, numbers for positions."""
    first, *others = text.split(".")
    parts = [first]
    valid = is_name(first)
    for part in others:
        if re.fullmatch(r"[0-9]+", part):
            parts.append(int(part))
            valid = valid and 1 <= parts[-1] <= LARGEST_POSITION
        else:
            parts.append(part)
            valid = valid and is_name(part)
    if not valid:
        raise CommandError(f"bad field {text}")
    return parts


def has_part(value, part):
    if isinstance(value, dict):
        return part in value    # a position is never a key
    return isinstance(part, int) and part <= len(value)


def can_add_part(value, part):
    if isinstance(value, dict):
        return isinstance(part, str)
    return isinstance(part, int) and part == len(value) + 1


def follow_path(global_values, path, may_add):
    """Go along the path up to its last part.

    Returns the list or record to which the last part belongs. This part must
    be there, or, with may_add, it must be possible to add it.
    """
    value = global_values
    for i, part in enumerate(path):
        before = ".".join(map(str, path[:i]))
        if not isinstance(value, (list, dict)):
            raise CommandError(f"{before} has no parts")
        is_last = i == len(path) - 1
        if not has_part(value, part) and not (
                may_add and is_last and can_add_part(value, part)):
            if i == 0:
                raise CommandError(f"no value {part}")
            raise CommandError(f"{before} has no part {part}")
        if is_last:
            return value
        value = value[part - 1 if isinstance(value, list) else part]
    raise ValueError("empty path")


# ---------------------------------------------------------------- commands

class Console:
    """The commands. Each one gets its line; the ones with a block get a list
    of the lines in it too, or None if the block has no end.
    """

    def __init__(self):
        self.output = []
        self.global_values = {}
        self.templates = {}
        self.commands = {
            "set": self.set,
            "drop": self.drop,
            "print": self.print_value,
            "render": self.render,
            "show": self.show,
        }
        self.block_commands = {
            "data": self.data,
            "template": self.template,
        }

    def _print(self, text):
        self.output.append(text)

    def _print_error(self, line_number, message):
        self._print(f"line {line_number}: {message}")

    # ---- reading the input

    def execute(self, text):
        """Do all commands of the text."""
        lines = [SourceLine(number, raw)
                 for number, raw in enumerate(text.split("\n"), 1)]
        lines = [line for line in lines
                 if line.text and not line.text.startswith("#")]
        position = 0
        while position < len(lines):
            line = lines[position]
            position += 1
            word = line.text.split()[0]
            args = [line]
            if word in self.block_commands:
                start = position
                while position < len(lines) and lines[position].text != "end":
                    position += 1
                has_end = position < len(lines)
                args.append(lines[start:position] if has_end else None)
                position += 1
            try:
                self._do_command(word, args)
            except DataError as error:
                self._print_error(error.line_number, error)
            except CommandError as error:
                self._print_error(line.number, error)

    def _do_command(self, word, args):
        handler = self.commands.get(word) or self.block_commands.get(word)
        if not handler:
            raise CommandError(f"unknown command {word}")
        handler(*args)

    @staticmethod
    def _fields(line, least, most=None):
        fields = line.text.split()[1:]
        if len(fields) < least or (most is not None and len(fields) > most):
            raise CommandError("wrong number of fields")
        return fields

    @staticmethod
    def _check_names(fields):
        for text in fields:
            if not is_name(text):
                raise CommandError(f"bad field {text}")

    # ---- data

    def data(self, line, block):
        fields = self._fields(line, 1, 1)
        self._check_names(fields)
        if block is None:
            raise CommandError("data without end")
        value, count = read_data(block)
        self.global_values[fields[0]] = value
        self._print(f"data {fields[0]}: {count} values")

    def set(self, line):
        path = parse_path(self._fields(line, 2)[0])
        text, _ = line.after_words(2)
        value = text_to_value(text.strip())
        target = follow_path(self.global_values, path, may_add=True)
        last = path[-1]
        if isinstance(target, list):
            target[last - 1:last] = [value]
        else:
            target[last] = value

    def drop(self, line):
        path = parse_path(self._fields(line, 1, 1)[0])
        target = follow_path(self.global_values, path, may_add=False)
        last = path[-1]
        del target[last - 1 if isinstance(target, list) else last]

    def print_value(self, line):
        self._fields(line, 1)
        node = parse_expression(*line.after_words(1))
        self._print(value_text(node.evaluate(self.global_values.get)))

    # ---- templates

    def template(self, line, block):
        fields = self._fields(line, 1)
        self._check_names(fields)
        if block is None:
            raise CommandError("template without end")
        name, *params = fields
        for i, param in enumerate(params):
            if param in params[:i]:
                raise CommandError(f"{param} is there twice")
        template = Template(name, params)
        reader = TemplateReader(template)
        reader.read(block)
        for line_number, message in reader.errors:
            self._print_error(line_number, message)
        if not reader.errors:
            self.templates[name] = template
            self._print(f"template {name}: {len(block)} lines")

    def render(self, line):
        fields = self._fields(line, 1)
        if len(fields) == 2:
            raise CommandError("wrong number of fields")
        name = fields[0]
        self._check_names([name])
        nodes = []
        if len(fields) > 1:
            if fields[1] != "with":
                raise CommandError(f"bad field {fields[1]}")
            nodes = parse_expressions(*line.after_words(3))
        rendering = Rendering(self.templates, self.global_values)
        template = rendering.find(name, len(nodes))
        values = [node.evaluate(self.global_values.get) for node in nodes]
        lines = [text.rstrip(" ") for text in rendering.fill(template, values)]
        lines = [text for text in lines if text]
        for text in lines or ["nothing to print"]:
            self._print(text)

    def show(self, line):
        name = self._fields(line, 1, 1)[0]
        self._check_names([name])
        if name not in self.templates:
            raise CommandError(f"no template {name}")
        for text in self.templates[name].show():
            self._print(text)


def main():
    # Long chains of operators and deep data need more than the usual limit.
    sys.setrecursionlimit(20000)
    console = Console()
    console.execute(sys.stdin.read())
    for line in console.output:
        print(line)


if __name__ == "__main__":
    main()
