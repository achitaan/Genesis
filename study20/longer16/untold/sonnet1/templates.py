#!/usr/bin/env python3
"""Keep data and text templates, and fill the templates with the data.

Commands are read from stdin, results and errors are written to stdout.

Layout of this file:
    values      kinds, conversion and printing of values
    tokenizer   cutting expressions into tokens
    parser      tokens to expression trees, and printing expressions back
    evaluation  operators and filters
    templates   reading template blocks and rendering them
    commands    data, set, drop, print, template, render, show
"""
import re
import sys
from collections import namedtuple

NUMBER_LIMIT = 999999999999
TEXT_LIMIT = 10000
STEP_LIMIT = 100000
CALL_LIMIT = 40
RESERVED = {"and", "or", "not", "in"}

NAME_RE = re.compile(r"[a-z][a-z0-9_]*")
CANONICAL_NUMBER_RE = re.compile(r"0|-?[1-9][0-9]*")


class CalcError(Exception):
    """An error while calculating a value."""


class SyntaxProblem(Exception):
    """An error while reading an expression or a statement."""


class CommandError(Exception):
    """An error of a whole command."""


def is_name(word):
    return NAME_RE.fullmatch(word) is not None and word not in RESERVED


# ---------------------------------------------------------------- values

def kind_of(value):
    if value is None:
        return "nothing"
    if isinstance(value, int):
        return "number"
    if isinstance(value, str):
        return "text"
    if isinstance(value, list):
        return "list"
    return "record"


def from_text(text):
    """A written text becomes a number if it is exactly a printed number."""
    if len(text) <= 13 and CANONICAL_NUMBER_RE.fullmatch(text):
        number = int(text)
        if -NUMBER_LIMIT <= number <= NUMBER_LIMIT:
            return number
    return text


def printed(value):
    if value is None:
        return "nothing"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return '"%s"' % value
    if isinstance(value, list):
        return "[%s]" % ", ".join(printed(v) for v in value)
    return "{%s}" % ", ".join("%s: %s" % (k, printed(v)) for k, v in value.items())


def truthy(value):
    return not (value is None or value == 0 or value == "" or value == [] or value == {})


def wrong_kind(operator, value):
    return CalcError("%s cannot take %s" % (operator, kind_of(value)))


def need_text(operator, value):
    if isinstance(value, str):
        return value
    if isinstance(value, int):
        return str(value)
    raise wrong_kind(operator, value)


def need_number(operator, value):
    if isinstance(value, int):
        return value
    raise wrong_kind(operator, value)


def need_list(operator, value):
    if isinstance(value, list):
        return value
    raise wrong_kind(operator, value)


def checked_number(number):
    if not -NUMBER_LIMIT <= number <= NUMBER_LIMIT:
        raise CalcError("number too large")
    return number


def checked_text(text):
    if len(text) > TEXT_LIMIT:
        raise CalcError("text too long")
    return text


# ---------------------------------------------------------------- tokenizer

Token = namedtuple("Token", "type text column")

TOKEN_RE = re.compile(
    r'(?P<space> +)|(?P<word>[a-z][a-z0-9_]*)|(?P<number>[0-9]+)|(?P<string>"[^"]*")'
    r"|(?P<op>!=|<=|>=|[=<>&+\-*/%|()\[\],.])")


def tokenize(line, start, stop):
    """Cut line[start:stop] into tokens; the last one marks the end."""
    tokens = []
    position = start
    end_column = start + 1
    while position < stop:
        match = TOKEN_RE.match(line, position, stop)
        column = position + 1
        if match is None:
            if line[position] == '"':
                raise SyntaxProblem("column %d: text without end" % column)
            raise SyntaxProblem("column %d: unexpected character %s" % (column, line[position]))
        position = match.end()
        kind = match.lastgroup
        if kind == "space":
            continue
        text = match.group()
        if kind == "number":
            digits = text.lstrip("0")
            if len(digits) > 12:
                raise SyntaxProblem("column %d: number too large" % column)
        tokens.append(Token(kind, text, column))
        end_column = position + 1
    tokens.append(Token("end", "", end_column))
    return tokens


# ---------------------------------------------------------------- parser

# Expression trees are tuples whose first element says what they are.
PRECEDENCE = {"pipe": 1, "or": 2, "and": 3, "not": 4,
              "=": 5, "!=": 5, "<": 5, "<=": 5, ">": 5, ">=": 5, "in": 5,
              "&": 6, "+": 7, "-": 7, "*": 8, "/": 8, "%": 8, "neg": 9}
PRIMARY_LEVEL = 10
COMPARISONS = ("=", "!=", "<", "<=", ">", ">=", "in")
BINARY_LEVELS = (("&",), ("+", "-"), ("*", "/", "%"))
FILTER_ARGS = {
    "upper": 0, "lower": 0, "size": 0, "money": 0, "first": 0, "last": 0,
    "sort": 0, "min": 0, "max": 0, "sum": 0, "keys": 0, "pad": 1, "right": 1,
    "cut": 1, "join": 1, "split": 1, "by": 1, "pick": 1, "where": 2,
    "group": 1, "default": 1,
}


class Parser:
    def __init__(self, line, start, stop):
        self.tokens = tokenize(line, start, stop)
        self.index = 0

    @property
    def token(self):
        return self.tokens[self.index]

    def advance(self):
        token = self.token
        self.index += 1
        return token

    def fail(self):
        token = self.token
        what = token.text if token.type != "end" else "end"
        raise SyntaxProblem("column %d: unexpected %s" % (token.column, what))

    def at(self, *texts):
        return self.token.type in ("op", "word") and self.token.text in texts

    def accept(self, text):
        if self.at(text):
            self.index += 1
            return True
        return False

    def expect(self, text):
        if not self.accept(text):
            self.fail()

    def name(self):
        if self.token.type != "word" or self.token.text in RESERVED:
            self.fail()
        return self.advance().text

    def finish(self):
        if self.token.type != "end":
            self.fail()

    def expression_list(self):
        items = [self.expression()]
        while self.accept(","):
            items.append(self.expression())
        return items

    def expression(self):
        node = self.or_expression()
        while self.accept("|"):
            if self.token.type != "word" or self.token.text in RESERVED:
                self.fail()
            if self.token.text not in FILTER_ARGS:
                raise SyntaxProblem("column %d: unknown filter %s"
                                    % (self.token.column, self.token.text))
            name = self.advance().text
            args = [self.primary() for _ in range(FILTER_ARGS[name])]
            node = ("pipe", node, name, args)
        return node

    def or_expression(self):
        node = self.and_expression()
        while self.accept("or"):
            node = ("bin", "or", node, self.and_expression())
        return node

    def and_expression(self):
        node = self.not_expression()
        while self.accept("and"):
            node = ("bin", "and", node, self.not_expression())
        return node

    def not_expression(self):
        if self.accept("not"):
            return ("not", self.not_expression())
        node = self.binary(0)
        if self.at(*COMPARISONS):
            operator = self.advance().text
            node = ("bin", operator, node, self.binary(0))
        return node

    def binary(self, level):
        if level == len(BINARY_LEVELS):
            return self.unary()
        node = self.binary(level + 1)
        while self.at(*BINARY_LEVELS[level]):
            operator = self.advance().text
            node = ("bin", operator, node, self.binary(level + 1))
        return node

    def unary(self):
        if self.accept("-"):
            return ("neg", self.unary())
        return self.primary()

    def primary(self):
        token = self.token
        if token.type == "number":
            self.index += 1
            node = ("number", int(token.text))
        elif token.type == "string":
            self.index += 1
            node = ("string", token.text[1:-1])
        elif token.type == "word" and token.text not in RESERVED:
            self.index += 1
            node = ("name", token.text)
        elif self.accept("("):
            node = self.expression()
            self.expect(")")
        else:
            self.fail()
        while True:
            if self.accept("."):
                node = ("field", node, self.name())
            elif self.accept("["):
                key = self.expression()
                self.expect("]")
                node = ("item", node, key)
            else:
                return node


def level_of(node):
    if node[0] == "bin":
        return PRECEDENCE[node[1]]
    return PRECEDENCE.get(node[0], PRIMARY_LEVEL)


def unparse(node, minimum=1):
    """Print an expression; add parentheses if it binds weaker than minimum."""
    kind = node[0]
    if kind == "number":
        text = str(node[1])
    elif kind == "string":
        text = '"%s"' % node[1]
    elif kind == "name":
        text = node[1]
    elif kind == "field":
        text = "%s.%s" % (unparse(node[1], PRIMARY_LEVEL), node[2])
    elif kind == "item":
        text = "%s[%s]" % (unparse(node[1], PRIMARY_LEVEL), unparse(node[2]))
    elif kind == "neg":
        text = "-" + unparse(node[1], PRECEDENCE["neg"])
    elif kind == "not":
        text = "not " + unparse(node[1], PRECEDENCE["not"])
    elif kind == "bin":
        level = PRECEDENCE[node[1]]
        left_minimum = level + 1 if node[1] in COMPARISONS else level
        text = "%s %s %s" % (unparse(node[2], left_minimum), node[1],
                             unparse(node[3], level + 1))
    else:  # pipe
        parts = [unparse(node[1]), "|", node[2]]
        parts += [unparse(arg, PRIMARY_LEVEL) for arg in node[3]]
        text = " ".join(parts)
    if level_of(node) < minimum:
        return "(%s)" % text
    return text


# ---------------------------------------------------------------- evaluation

def evaluate(node, lookup):
    kind = node[0]
    if kind in ("number", "string"):
        return node[1]
    if kind == "name":
        return lookup(node[1])
    if kind == "field":
        base = evaluate(node[1], lookup)
        if base is None:
            return None
        if isinstance(base, dict):
            return base.get(node[2])
        raise wrong_kind(".", base)
    if kind == "item":
        return item(evaluate(node[1], lookup), evaluate(node[2], lookup))
    if kind == "neg":
        return -need_number("-", evaluate(node[1], lookup))
    if kind == "not":
        return 0 if truthy(evaluate(node[1], lookup)) else 1
    if kind == "pipe":
        value = evaluate(node[1], lookup)
        args = [evaluate(arg, lookup) for arg in node[3]]
        return apply_filter(node[2], value, args)
    operator = node[1]
    left = evaluate(node[2], lookup)
    if operator == "or":
        return left if truthy(left) else evaluate(node[3], lookup)
    if operator == "and":
        return evaluate(node[3], lookup) if truthy(left) else left
    return binary_operation(operator, left, evaluate(node[3], lookup))


def item(base, key):
    if base is None:
        return None
    if isinstance(base, dict):
        return base.get(need_text("[]", key))
    if isinstance(base, list):
        position = need_number("[]", key)
        return base[position - 1] if 1 <= position <= len(base) else None
    raise wrong_kind("[]", base)


def binary_operation(operator, left, right):
    if operator == "=":
        return 1 if left == right else 0
    if operator == "!=":
        return 0 if left == right else 1
    if operator in ("<", "<=", ">", ">="):
        if not isinstance(left, (int, str)):
            raise wrong_kind(operator, left)
        if kind_of(right) != kind_of(left):
            raise wrong_kind(operator, right)
        result = {"<": left < right, "<=": left <= right,
                  ">": left > right, ">=": left >= right}[operator]
        return int(result)
    if operator == "in":
        if isinstance(right, list):
            return int(left in right)
        if isinstance(right, dict):
            return int(need_text("in", left) in right)
        container = need_text("in", right)
        return int(need_text("in", left) in container)
    if operator == "&":
        first = need_text("&", left)
        return checked_text(first + need_text("&", right))
    a = need_number(operator, left)
    b = need_number(operator, right)
    if operator == "+":
        return checked_number(a + b)
    if operator == "-":
        return checked_number(a - b)
    if operator == "*":
        return checked_number(a * b)
    if b == 0:
        raise CalcError("division by zero")
    return checked_number(a // b if operator == "/" else a % b)


def sort_key(value):
    """Numbers by size come before texts in ASCII order."""
    return (0, value, "") if isinstance(value, int) else (1, 0, value)


def sortable(name, values):
    for value in values:
        if not isinstance(value, (int, str)):
            raise wrong_kind(name, value)
    return values


def records(name, values):
    for value in values:
        if not isinstance(value, dict):
            raise wrong_kind(name, value)
    return values


def money(number):
    sign = "-" if number < 0 else ""
    whole, cents = divmod(abs(number), 100)
    return "%s%d.%02d" % (sign, whole, cents)


def apply_filter(name, value, args):
    if name == "default":
        return args[0] if value is None else value
    if name in ("upper", "lower"):
        text = need_text(name, value)
        return text.upper() if name == "upper" else text.lower()
    if name == "size":
        if isinstance(value, (list, dict)):
            return len(value)
        return len(need_text(name, value))
    if name == "money":
        return money(need_number(name, value))
    if name in ("first", "last"):
        values = need_list(name, value)
        if not values:
            return None
        return values[0] if name == "first" else values[-1]
    if name in ("sort", "min", "max"):
        values = sorted(sortable(name, need_list(name, value)), key=sort_key)
        if name == "sort":
            return values
        if not values:
            return None
        return values[0] if name == "min" else values[-1]
    if name == "sum":
        values = need_list(name, value)
        return checked_number(sum(need_number(name, v) for v in values))
    if name == "keys":
        if not isinstance(value, dict):
            raise wrong_kind(name, value)
        return list(value)
    if name in ("pad", "right", "cut"):
        text = need_text(name, value)
        width = need_number(name, args[0])
        if name == "cut":
            return text[:max(width, 0)]
        if width > TEXT_LIMIT:
            raise CalcError("text too long")
        padded = text.ljust(width) if name == "pad" else text.rjust(width)
        return checked_text(padded)
    if name == "join":
        values = need_list(name, value)
        separator = need_text(name, args[0])
        texts = [need_text(name, v) for v in values]
        total = sum(map(len, texts)) + len(separator) * max(len(texts) - 1, 0)
        if total > TEXT_LIMIT:
            raise CalcError("text too long")
        return separator.join(texts)
    if name == "split":
        text = need_text(name, value)
        separator = need_text(name, args[0])
        pieces = text.split(separator) if separator else list(text)
        return [from_text(piece) for piece in pieces]
    return record_filter(name, value, args)


def record_filter(name, value, args):
    """The filters by, pick, where and group, which work on lists of records."""
    values = need_list(name, value)
    key = need_text(name, args[0])
    records(name, values)
    if name == "pick":
        return [r[key] for r in values if key in r]
    if name == "where":
        return [r for r in values if r.get(key) == args[1]]
    sortable(name, [r.get(key) for r in values])
    if name == "by":
        return sorted(values, key=lambda r: sort_key(r[key]))
    groups = {}
    for record in values:
        groups.setdefault(record[key], []).append(record)
    return [{"key": k, "items": items} for k, items in groups.items()]


# ---------------------------------------------------------------- templates

class Node:
    """A text line or a statement of a template."""

    def __init__(self, kind, line, **details):
        self.kind = kind
        self.line = line
        self.body = []
        self.other = None  # the lines after else
        self.__dict__.update(details)


Template = namedtuple("Template", "params body")
BLOCK_STATEMENTS = ("for", "if", "prefix", "join")
STATEMENTS = BLOCK_STATEMENTS + ("else", "end", "let", "call")


def parse_text_line(line, start, stop):
    """Return the parts of a text line: literal strings and expression trees.

    Literal parts keep {{ and }} as typed, so that show can print them."""
    parts = []
    literal = []
    position = start
    while position < stop:
        char = line[position]
        if char in "{}" and position + 1 < stop and line[position + 1] == char:
            literal.append(char * 2)
            position += 2
        elif char == "{":
            close = line.find("}", position + 1, stop)
            if close < 0:
                raise SyntaxProblem("column %d: { without }" % (position + 1))
            parser = Parser(line, position + 1, close)
            expression = parser.expression()
            parser.finish()
            parts.append(("literal", "".join(literal)))
            parts.append(("insert", expression))
            literal = []
            position = close + 1
        elif char == "}":
            raise SyntaxProblem("column %d: } without {" % (position + 1))
        else:
            literal.append(char)
            position += 1
    parts.append(("literal", "".join(literal)))
    return parts


def read_statement_rest(word, node, line, start, stop):
    """Fill the node with what follows the word of a statement."""
    parser = Parser(line, start, stop)
    if word == "for":
        node.names = [parser.name()]
        if parser.accept(","):
            node.names.append(parser.name())
        parser.expect("in")
        node.expr = parser.expression()
    elif word in ("if", "prefix", "join"):
        node.expr = parser.expression()
    elif word == "let":
        node.name = parser.name()
        parser.expect("=")
        node.expr = parser.expression()
    elif word == "call":
        node.name = parser.name()
        node.args = parser.expression_list() if parser.accept("with") else []
    parser.finish()


class TemplateReader:
    """Builds the tree of a template from the lines of its block."""

    def __init__(self):
        self.body = []
        self.open = []  # the statements that are not ended, outermost first
        self.errors = []

    def add(self, node):
        if not self.open:
            self.body.append(node)
            return
        parent = self.open[-1]
        (parent.body if parent.other is None else parent.other).append(node)

    def read(self, number, line):
        start = len(line) - len(line.lstrip(" "))
        stop = len(line.rstrip(" "))
        try:
            if line[start] == "%":
                self.read_statement(number, line, start + 1, stop)
            else:
                parts = parse_text_line(line, start, stop)
                self.add(Node("text", number, parts=parts))
        except SyntaxProblem as problem:
            self.errors.append((number, str(problem)))

    def read_statement(self, number, line, position, stop):
        while position < stop and line[position] == " ":
            position += 1
        if position >= stop:
            raise SyntaxProblem("empty statement")
        end_of_word = line.find(" ", position, stop)
        if end_of_word < 0:
            end_of_word = stop
        word = line[position:end_of_word]
        if word not in STATEMENTS:
            raise SyntaxProblem("unknown statement " + word)
        node = Node(word, number)
        if word == "else":
            parent = self.open[-1] if self.open else None
            if parent is None or parent.kind not in ("for", "if") or parent.other is not None:
                raise SyntaxProblem("else does not fit here")
            parent.other = []
        elif word == "end":
            if not self.open:
                raise SyntaxProblem("end does not fit here")
            self.open.pop()
        else:
            # A statement is placed before its rest is read: it begins anyway.
            self.add(node)
            if word in BLOCK_STATEMENTS:
                self.open.append(node)
        read_statement_rest(word, node, line, end_of_word, stop)

    def finish(self):
        for node in self.open:
            self.errors.append((node.line, "%s is not ended" % node.kind))


def show_lines(body, depth):
    indent = "  " * depth
    for node in body:
        if node.kind == "text":
            yield indent + "".join(
                value if kind == "literal" else "{%s}" % unparse(value)
                for kind, value in node.parts)
            continue
        if node.kind == "for":
            head = "for %s in %s" % (", ".join(node.names), unparse(node.expr))
        elif node.kind in ("if", "prefix", "join"):
            head = "%s %s" % (node.kind, unparse(node.expr))
        elif node.kind == "let":
            head = "let %s = %s" % (node.name, unparse(node.expr))
        else:
            head = "call " + node.name
            if node.args:
                head += " with " + ", ".join(unparse(a) for a in node.args)
        yield "%s%% %s" % (indent, head)
        if node.kind in BLOCK_STATEMENTS:
            yield from show_lines(node.body, depth + 1)
            if node.other is not None:
                yield indent + "% else"
                yield from show_lines(node.other, depth + 1)
            yield indent + "% end"


class Stopped(Exception):
    def __init__(self, line, message):
        super().__init__("stopped at line %d: %s" % (line, message))


class Renderer:
    def __init__(self, templates, global_values):
        self.templates = templates
        self.globals = global_values
        self.steps = 0
        self.depth = 0

    def run_template(self, template, values, output):
        variables = dict(zip(template.params, values))

        def lookup(name):
            return variables[name] if name in variables else self.globals.get(name)

        self.depth += 1
        self.run_body(template.body, variables, lookup, output)
        self.depth -= 1

    def run_body(self, body, variables, lookup, output):
        for node in body:
            self.steps += 1
            if self.steps > STEP_LIMIT:
                raise Stopped(node.line, "too many steps")
            try:
                self.run_node(node, variables, lookup, output)
            except CalcError as error:
                raise Stopped(node.line, str(error))

    def run_node(self, node, variables, lookup, output):
        kind = node.kind
        if kind == "text":
            output.append(self.fill_line(node.parts, lookup))
        elif kind == "let":
            variables[node.name] = evaluate(node.expr, lookup)
        elif kind == "if":
            if truthy(evaluate(node.expr, lookup)):
                self.run_body(node.body, variables, lookup, output)
            elif node.other is not None:
                self.run_body(node.other, variables, lookup, output)
        elif kind == "for":
            self.run_for(node, variables, lookup, output)
        elif kind == "call":
            self.run_call(node, lookup, output)
        else:
            self.run_prefix_or_join(node, variables, lookup, output)

    def fill_line(self, parts, lookup):
        pieces = []
        length = 0
        for kind, value in parts:
            if kind == "literal":
                piece = value.replace("{{", "{").replace("}}", "}")
            else:
                piece = need_text("insertion", evaluate(value, lookup))
            length += len(piece)
            if length > TEXT_LIMIT:
                raise CalcError("text too long")
            pieces.append(piece)
        return "".join(pieces)

    def run_for(self, node, variables, lookup, output):
        value = evaluate(node.expr, lookup)
        if isinstance(value, list):
            pairs = list(zip(value, range(1, len(value) + 1)))
        elif isinstance(value, dict):
            pairs = [(v, k) for k, v in value.items()]
        else:
            raise wrong_kind("for", value)
        if not pairs:
            if node.other is not None:
                self.run_body(node.other, variables, lookup, output)
            return
        if not node.body:
            pairs = pairs[-1:]  # only the variables of the last round remain
        for pair in pairs:
            for name, part in zip(node.names, pair):
                variables[name] = part
            self.run_body(node.body, variables, lookup, output)

    def run_call(self, node, lookup, output):
        values = [evaluate(arg, lookup) for arg in node.args]
        template = self.templates.get(node.name)
        if template is None:
            raise CalcError("no template " + node.name)
        if len(values) != len(template.params):
            raise CalcError("%s takes %d values" % (node.name, len(template.params)))
        if self.depth >= CALL_LIMIT:
            raise CalcError("calls nested too deep")
        self.run_template(template, values, output)

    def run_prefix_or_join(self, node, variables, lookup, output):
        text = need_text(node.kind, evaluate(node.expr, lookup))
        inner = []
        self.run_body(node.body, variables, lookup, inner)
        if node.kind == "prefix":
            output.extend(checked_text(text + line) for line in inner)
        elif inner:
            total = sum(map(len, inner)) + len(text) * (len(inner) - 1)
            if total > TEXT_LIMIT:
                raise CalcError("text too long")
            output.append(text.join(inner))


# ---------------------------------------------------------------- commands

PATH_PART_RE = re.compile(r"[0-9]+")


def parse_path(field):
    """Return [name, part, ...] with positions as ints, or None."""
    name, *rest = field.split(".")
    if not is_name(name):
        return None
    parts = [name]
    for part in rest:
        if PATH_PART_RE.fullmatch(part):
            digits = part.lstrip("0")
            if not digits or len(digits) > 4:
                return None
            parts.append(int(digits))
        elif is_name(part):
            parts.append(part)
        else:
            return None
    return parts


class DataReader:
    """Reads the lines of a data block into a record."""

    LINE_IN_RECORD = re.compile(r"([a-z][a-z0-9_]*): *(.*)")

    def __init__(self):
        self.root = {}
        self.stack = [self.root]
        self.count = 0

    def read(self, text):
        top = self.stack[-1]
        if isinstance(top, dict):
            if text == "}" and len(self.stack) > 1:
                self.stack.pop()
                return
            match = self.LINE_IN_RECORD.fullmatch(text)
            if not match or match.group(1) in RESERVED:
                raise CommandError("bad line")
            key, value = match.groups()
            if key in top:
                raise CommandError("%s is there twice" % key)
            top[key] = self.value(value)
        else:
            if text == "]":
                self.stack.pop()
                return
            if not text.startswith("-"):
                raise CommandError("bad line")
            top.append(self.value(text[1:].lstrip(" ")))

    def value(self, text):
        if text in ("[", "{"):
            container = [] if text == "[" else {}
            self.stack.append(container)
            return container
        self.count += 1
        return from_text(text)


Line = namedtuple("Line", "number text")


class Interpreter:
    BLOCK_COMMANDS = ("data", "template")

    def __init__(self, source):
        self.lines = [Line(i, t) for i, t in enumerate(source.split("\n"), 1)
                      if t.strip(" ") and not t.lstrip(" ").startswith("#")]
        self.position = 0
        self.values = {}
        self.templates = {}

    def error(self, number, message):
        print("line %d: %s" % (number, message))

    def run(self):
        while self.position < len(self.lines):
            line = self.lines[self.position]
            self.position += 1
            words = line.text.split()
            command = words[0]
            handler = getattr(self, "command_" + command, None)
            if handler is None:
                self.error(line.number, "unknown command " + command)
                continue
            block, ended = None, True
            if command in self.BLOCK_COMMANDS:
                block, ended = self.take_block()
            try:
                if block is None:
                    handler(line, words[1:])
                else:
                    handler(line, words[1:], block, ended)
            except (CommandError, SyntaxProblem, CalcError) as error:
                self.error(line.number, str(error))

    def take_block(self):
        block = []
        while self.position < len(self.lines):
            line = self.lines[self.position]
            self.position += 1
            if line.text.strip(" ") == "end":
                return block, True
            block.append(line)
        return block, False

    @staticmethod
    def check_fields(fields, minimum, maximum, check):
        if len(fields) < minimum or (maximum is not None and len(fields) > maximum):
            raise CommandError("wrong number of fields")
        for field in fields:
            if not check(field):
                raise CommandError("bad field " + field)

    @staticmethod
    def rest_of(line, count):
        """The index in the line just after its first count words."""
        return re.match(r" *(?:[^ ]+ *){%d}[^ ]+" % (count - 1), line.text).end()

    def find_parent(self, path):
        """Walk to the container of the last part; the path has 2 parts or more."""
        if path[0] not in self.values:
            raise CommandError("no value " + path[0])
        value = self.values[path[0]]
        for i in range(1, len(path) - 1):
            value = self.step(value, path, i)
        if not isinstance(value, (list, dict)):
            raise self.no_parts(path, len(path) - 1)
        return value

    @staticmethod
    def no_parts(path, index):
        return CommandError("%s has no parts" % ".".join(map(str, path[:index])))

    @staticmethod
    def no_part(path, index):
        return CommandError("%s has no part %s"
                            % (".".join(map(str, path[:index])), path[index]))

    @staticmethod
    def has_part(container, part):
        if isinstance(container, dict):
            return isinstance(part, str) and part in container
        return isinstance(part, int) and part <= len(container)

    def step(self, value, path, index):
        if not isinstance(value, (list, dict)):
            raise self.no_parts(path, index)
        part = path[index]
        if not self.has_part(value, part):
            raise self.no_part(path, index)
        return value[part] if isinstance(value, dict) else value[part - 1]

    def command_data(self, line, fields, block, ended):
        self.check_fields(fields, 1, 1, is_name)
        if not ended:
            raise CommandError("data without end")
        reader = DataReader()
        for inner in block:
            try:
                reader.read(inner.text.strip(" "))
            except CommandError as error:
                self.error(inner.number, str(error))
                return
        if len(reader.stack) > 1:
            raise CommandError("%d parts are open" % (len(reader.stack) - 1))
        self.values[fields[0]] = reader.root
        print("data %s: %d values" % (fields[0], reader.count))

    def command_set(self, line, fields):
        if len(fields) < 2:
            raise CommandError("wrong number of fields")
        path = parse_path(fields[0])
        if path is None:
            raise CommandError("bad field " + fields[0])
        value = from_text(line.text[self.rest_of(line, 2):].strip(" "))
        if len(path) == 1:
            self.values[path[0]] = value
            return
        parent = self.find_parent(path)
        last = path[-1]
        if isinstance(parent, dict) and isinstance(last, str):
            parent[last] = value
        elif isinstance(parent, list) and isinstance(last, int) and last <= len(parent) + 1:
            parent[last - 1:last] = [value]
        else:
            raise self.no_part(path, len(path) - 1)

    def command_drop(self, line, fields):
        self.check_fields(fields, 1, 1, lambda f: parse_path(f) is not None)
        path = parse_path(fields[0])
        if len(path) == 1:
            if path[0] not in self.values:
                raise CommandError("no value " + path[0])
            del self.values[path[0]]
            return
        parent = self.find_parent(path)
        last = path[-1]
        if not self.has_part(parent, last):
            raise self.no_part(path, len(path) - 1)
        del parent[last if isinstance(parent, dict) else last - 1]

    def command_print(self, line, fields):
        if not fields:
            raise CommandError("wrong number of fields")
        parser = Parser(line.text, self.rest_of(line, 1), len(line.text))
        expression = parser.expression()
        parser.finish()
        print(printed(evaluate(expression, self.values.get)))

    def command_template(self, line, fields, block, ended):
        self.check_fields(fields, 1, None, is_name)
        if not ended:
            raise CommandError("template without end")
        name, params = fields[0], fields[1:]
        for i, param in enumerate(params):
            if param in params[:i]:
                raise CommandError("%s is there twice" % param)
        reader = TemplateReader()
        for inner in block:
            reader.read(inner.number, inner.text)
        reader.finish()
        if reader.errors:
            for number, message in reader.errors:
                self.error(number, message)
            return
        self.templates[name] = Template(params, reader.body)
        print("template %s: %d lines" % (name, len(block)))

    def command_render(self, line, fields):
        if len(fields) in (0, 2):
            raise CommandError("wrong number of fields")
        name = fields[0]
        if not is_name(name):
            raise CommandError("bad field " + name)
        expressions = []
        if len(fields) > 1:
            if fields[1] != "with":
                raise CommandError("bad field " + fields[1])
            parser = Parser(line.text, self.rest_of(line, 3), len(line.text))
            expressions = parser.expression_list()
            parser.finish()
        template = self.templates.get(name)
        if template is None:
            raise CommandError("no template " + name)
        if len(expressions) != len(template.params):
            raise CommandError("%s takes %d values" % (name, len(template.params)))
        values = [evaluate(e, self.values.get) for e in expressions]
        output = []
        try:
            Renderer(self.templates, self.values).run_template(template, values, output)
        except Stopped as stopped:
            raise CommandError(str(stopped))
        lines = [text.rstrip(" ") for text in output]
        lines = [text for text in lines if text]
        print("\n".join(lines) if lines else "nothing to print")

    def command_show(self, line, fields):
        self.check_fields(fields, 1, 1, is_name)
        template = self.templates.get(fields[0])
        if template is None:
            raise CommandError("no template " + fields[0])
        print(" ".join(["template", fields[0]] + template.params))
        for text in show_lines(template.body, 1):
            print(text)
        print("end")


def main():
    # Printing and comparing data recurse once or more per level of nesting.
    sys.setrecursionlimit(100000)
    Interpreter(sys.stdin.read()).run()


if __name__ == "__main__":
    main()
