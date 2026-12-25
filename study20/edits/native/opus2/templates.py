"""Keep data and templates of texts, and fill the templates with the data."""
import sys

LIMIT_NUMBER = 999999999999
LIMIT_TEXT = 10000
LIMIT_STEPS = 100000
LIMIT_CALLS = 40
KEYWORDS = ["and", "or", "not", "in"]
SMALL = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
NAME_CHARS = SMALL + DIGITS + "_"
FILTERS = {
    "upper": 0, "lower": 0, "size": 0, "money": 0, "first": 0, "last": 0,
    "sort": 0, "min": 0, "max": 0, "sum": 0, "keys": 0, "pad": 1, "right": 1,
    "cut": 1, "join": 1, "split": 1, "by": 1, "pick": 1, "where": 2,
    "group": 1, "default": 1, "replace": 2,
}
BINARY_LEVELS = {
    "or": 1, "and": 2, "=": 4, "!=": 4, "<": 4, "<=": 4, ">": 4, ">=": 4,
    "in": 4, "&": 5, "+": 6, "-": 6, "*": 7, "/": 7, "%": 7,
}
BLOCK_STATEMENTS = ["for", "if", "prefix", "join"]
LOOP_EXITS = ["skip", "leave"]
STATEMENTS = BLOCK_STATEMENTS + LOOP_EXITS + ["else", "end", "let", "call"]
LEVEL_FILTER = 0
LEVEL_NOT = 3
LEVEL_COMPARE = 4
LEVEL_NEGATE = 8
LEVEL_PRIMARY = 9


class Failure(Exception):
    """An error message for the user."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class Stopped(Exception):
    """An error while a template is filled, with the line that caused it."""

    def __init__(self, line, message):
        super().__init__(message)
        self.line = line
        self.message = message


def is_name(word):
    if word == "" or word[0] not in SMALL or word in KEYWORDS:
        return False
    for ch in word:
        if ch not in NAME_CHARS:
            return False
    return True


def is_digits(word):
    if word == "":
        return False
    for ch in word:
        if ch not in DIGITS:
            return False
    return True


def convert_text(text):
    """A text that looks exactly like a printed number becomes this number."""
    body = text
    if body.startswith("-"):
        body = body[1:]
    if not is_digits(body) or len(body) > 12:
        return text
    number = int(text)
    if str(number) != text:
        return text
    return number


# ---------------------------------------------------------------- tokens

class Token:
    def __init__(self, kind, text, column):
        self.kind = kind
        self.text = text
        self.column = column


def tokenize(line, start, stop):
    """Cut line[start:stop] into tokens; the last one has the kind "end"."""
    tokens = []
    pos = start
    last = start
    while pos < stop:
        ch = line[pos]
        if ch == " ":
            pos += 1
            continue
        begin = pos
        if ch in SMALL:
            while pos < stop and line[pos] in NAME_CHARS:
                pos += 1
            kind = "word"
        elif ch in DIGITS:
            while pos < stop and line[pos] in DIGITS:
                pos += 1
            if int(line[begin:pos]) > LIMIT_NUMBER:
                raise Failure(f"column {begin + 1}: number too large")
            kind = "number"
        elif ch == '"':
            close = line.find('"', pos + 1, stop)
            if close < 0:
                raise Failure(f"column {begin + 1}: text without end")
            pos = close + 1
            kind = "text"
        elif line[pos:pos + 2] in ["!=", "<=", ">="] and pos + 2 <= stop:
            pos += 2
            kind = "symbol"
        elif ch in "|=<>&+-*/%()[],.":
            pos += 1
            kind = "symbol"
        else:
            raise Failure(f"column {begin + 1}: unexpected character {ch}")
        tokens.append(Token(kind, line[begin:pos], begin + 1))
        last = pos
    tokens.append(Token("end", "", last + 1))
    return tokens


# ---------------------------------------------------------------- expressions

class Expr:
    """kind is number, text, name, field, index, filter, not, neg or binary."""

    def __init__(self, kind, text, children):
        self.kind = kind
        self.text = text
        self.children = children

    def level(self):
        if self.kind == "binary":
            return BINARY_LEVELS[self.text]
        if self.kind == "not":
            return LEVEL_NOT
        if self.kind == "neg":
            return LEVEL_NEGATE
        if self.kind == "filter":
            return LEVEL_FILTER
        return LEVEL_PRIMARY

    def wrapped(self, needed):
        text = self.show()
        if self.level() < needed:
            return "(" + text + ")"
        return text

    def show(self):
        if self.kind == "number" or self.kind == "name" or self.kind == "text":
            return self.text
        if self.kind == "field":
            return self.children[0].wrapped(LEVEL_PRIMARY) + "." + self.text
        if self.kind == "index":
            base = self.children[0].wrapped(LEVEL_PRIMARY)
            return base + "[" + self.children[1].show() + "]"
        if self.kind == "filter":
            result = self.children[0].show() + " | " + self.text
            for arg in self.children[1:]:
                result += " " + arg.wrapped(LEVEL_PRIMARY)
            return result
        if self.kind == "not":
            return "not " + self.children[0].wrapped(LEVEL_NOT)
        if self.kind == "neg":
            return "-" + self.children[0].wrapped(LEVEL_NEGATE)
        level = self.level()
        left_needed = level
        if level == LEVEL_COMPARE:
            left_needed = level + 1
        left = self.children[0].wrapped(left_needed)
        right = self.children[1].wrapped(level + 1)
        return left + " " + self.text + " " + right


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos]

    def take(self):
        token = self.tokens[self.pos]
        self.pos += 1
        return token

    def fail(self):
        token = self.peek()
        if token.kind == "end":
            raise Failure(f"column {token.column}: unexpected end")
        raise Failure(f"column {token.column}: unexpected {token.text}")

    def accept(self, text):
        token = self.peek()
        if token.text == text and token.kind != "text":
            self.pos += 1
            return True
        return False

    def expect(self, text):
        if not self.accept(text):
            self.fail()

    def finish(self):
        if self.peek().kind != "end":
            self.fail()

    def name(self):
        token = self.peek()
        if token.kind != "word" or token.text in KEYWORDS:
            self.fail()
        return self.take().text

    def expression(self):
        result = self.binary(1)
        while self.accept("|"):
            token = self.peek()
            if token.kind != "word":
                self.fail()
            if token.text not in FILTERS:
                raise Failure(f"column {token.column}: unknown filter {token.text}")
            self.take()
            children = [result]
            for _ in range(FILTERS[token.text]):
                children.append(self.primary())
            result = Expr("filter", token.text, children)
        return result

    def expression_list(self):
        result = [self.expression()]
        while self.accept(","):
            result.append(self.expression())
        return result

    def binary(self, level):
        if level == LEVEL_NOT:
            if self.accept("not"):
                return Expr("not", "not", [self.binary(level)])
            return self.binary(level + 1)
        if level == LEVEL_NEGATE:
            if self.accept("-"):
                return Expr("neg", "-", [self.binary(level)])
            return self.primary()
        result = self.binary(level + 1)
        while True:
            token = self.peek()
            if token.kind == "text" or BINARY_LEVELS.get(token.text, 0) != level:
                return result
            self.take()
            right = self.binary(level + 1)
            result = Expr("binary", token.text, [result, right])
            if level == LEVEL_COMPARE:
                return result

    def atom(self):
        token = self.peek()
        if token.kind == "number":
            self.take()
            return Expr("number", str(int(token.text)), [])
        if token.kind == "text":
            self.take()
            return Expr("text", token.text, [])
        if token.kind == "word" and token.text not in KEYWORDS:
            self.take()
            return Expr("name", token.text, [])
        if self.accept("("):
            inner = self.expression()
            self.expect(")")
            return inner
        self.fail()

    def primary(self):
        result = self.atom()
        while True:
            if self.accept("."):
                token = self.peek()
                if token.kind != "word" or token.text in KEYWORDS:
                    self.fail()
                self.take()
                result = Expr("field", token.text, [result])
            elif self.accept("["):
                inner = self.expression()
                self.expect("]")
                result = Expr("index", "", [result, inner])
            else:
                return result


def parse_expression(line, start, stop):
    parser = Parser(tokenize(line, start, stop))
    result = parser.expression()
    parser.finish()
    return result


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


def wrong_kind(operator, value):
    return Failure(f"{operator} cannot take {kind_of(value)}")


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


def check_range(number):
    if number < -LIMIT_NUMBER or number > LIMIT_NUMBER:
        raise Failure("number too large")
    return number


def check_length(text):
    if len(text) > LIMIT_TEXT:
        raise Failure("text too long")
    return text


def sort_key(value):
    if isinstance(value, int):
        return (0, value, "")
    return (1, 0, value)


def sorted_values(operator, value):
    items = need_list(operator, value)
    for item in items:
        if not isinstance(item, int) and not isinstance(item, str):
            raise wrong_kind(operator, item)
    return sorted(items, key=sort_key)


def money(number):
    sign = ""
    if number < 0:
        sign = "-"
        number = -number
    return f"{sign}{number // 100:,}.{number % 100:02d}"


def format_value(value):
    if value is None:
        return "nothing"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return '"' + value + '"'
    parts = []
    if isinstance(value, list):
        for item in value:
            parts.append(format_value(item))
        return "[" + ", ".join(parts) + "]"
    for key in value:
        parts.append(key + ": " + format_value(value[key]))
    return "{" + ", ".join(parts) + "}"


def replace_all(text, old, new):
    if old == "":
        return text
    if len(text) + text.count(old) * (len(new) - len(old)) > LIMIT_TEXT:
        raise Failure("text too long")
    return text.replace(old, new)


def filter_records(name, value, args):
    """The filters by, pick, where and group."""
    items = need_list(name, value)
    key = need_text(name, args[0])
    for item in items:
        if not isinstance(item, dict):
            raise wrong_kind(name, item)
        if name == "by" or name == "group":
            under = item.get(key)
            if not isinstance(under, int) and not isinstance(under, str):
                raise wrong_kind(name, under)
    if name == "by":
        return sorted(items, key=lambda record: sort_key(record[key]))
    if name == "pick":
        return [record[key] for record in items if key in record]
    if name == "where":
        return [record for record in items if record.get(key) == args[1]]
    groups = {}
    for record in items:
        under = record[key]
        if under not in groups:
            groups[under] = []
        groups[under].append(record)
    return [{"key": under, "items": groups[under]} for under in groups]


def apply_filter(name, value, args):
    if name == "upper":
        return need_text(name, value).upper()
    if name == "lower":
        return need_text(name, value).lower()
    if name == "size":
        if isinstance(value, list) or isinstance(value, dict):
            return len(value)
        return len(need_text(name, value))
    if name == "money":
        return money(need_number(name, value))
    if name == "first" or name == "last":
        items = need_list(name, value)
        if len(items) == 0:
            return None
        if name == "first":
            return items[0]
        return items[-1]
    if name == "sort":
        return sorted_values(name, value)
    if name == "min" or name == "max":
        ordered = sorted_values(name, value)
        if len(ordered) == 0:
            return None
        if name == "min":
            return ordered[0]
        return ordered[-1]
    if name == "sum":
        total = 0
        for item in need_list(name, value):
            total += need_number(name, item)
        return check_range(total)
    if name == "keys":
        if not isinstance(value, dict):
            raise wrong_kind(name, value)
        return list(value.keys())
    if name == "pad" or name == "right" or name == "cut":
        text = need_text(name, value)
        width = need_number(name, args[0])
        if name == "cut":
            return text[:max(width, 0)]
        if width > LIMIT_TEXT:
            raise Failure("text too long")
        spaces = " " * max(width - len(text), 0)
        if name == "pad":
            return check_length(text + spaces)
        return check_length(spaces + text)
    if name == "join":
        items = need_list(name, value)
        between = need_text(name, args[0])
        pieces = []
        total = 0
        for item in items:
            piece = need_text(name, item)
            pieces.append(piece)
            total += len(piece)
        if total + len(between) * max(len(pieces) - 1, 0) > LIMIT_TEXT:
            raise Failure("text too long")
        return between.join(pieces)
    if name == "split":
        text = need_text(name, value)
        between = need_text(name, args[0])
        if between == "":
            return [convert_text(ch) for ch in text]
        return [convert_text(piece) for piece in text.split(between)]
    if name == "replace":
        text = need_text(name, value)
        old = need_text(name, args[0])
        new = need_text(name, args[1])
        return replace_all(text, old, new)
    if name == "default":
        if value is None:
            return args[0]
        return value
    return filter_records(name, value, args)


class Scope:
    """The variables of a template and the global values."""

    def __init__(self, variables, values):
        self.variables = variables
        self.values = values

    def lookup(self, name):
        if name in self.variables:
            return self.variables[name]
        return self.values.get(name)


def evaluate(expr, scope):
    kind = expr.kind
    if kind == "number":
        return int(expr.text)
    if kind == "text":
        return expr.text[1:-1]
    if kind == "name":
        return scope.lookup(expr.text)
    if kind == "field":
        base = evaluate(expr.children[0], scope)
        if base is None:
            return None
        if isinstance(base, dict):
            return base.get(expr.text)
        raise wrong_kind(".", base)
    if kind == "index":
        base = evaluate(expr.children[0], scope)
        index = evaluate(expr.children[1], scope)
        if base is None:
            return None
        if isinstance(base, dict):
            return base.get(need_text("[]", index))
        if isinstance(base, list):
            position = need_number("[]", index)
            if position < 1 or position > len(base):
                return None
            return base[position - 1]
        raise wrong_kind("[]", base)
    if kind == "filter":
        value = evaluate(expr.children[0], scope)
        args = []
        for child in expr.children[1:]:
            args.append(evaluate(child, scope))
        return apply_filter(expr.text, value, args)
    if kind == "not":
        if evaluate(expr.children[0], scope):
            return 0
        return 1
    if kind == "neg":
        return -need_number("-", evaluate(expr.children[0], scope))
    return evaluate_binary(expr, scope)


def evaluate_binary(expr, scope):
    op = expr.text
    left = evaluate(expr.children[0], scope)
    if op == "or":
        if left:
            return left
        return evaluate(expr.children[1], scope)
    if op == "and":
        if not left:
            return left
        return evaluate(expr.children[1], scope)
    right = evaluate(expr.children[1], scope)
    if op == "=":
        return int(left == right)
    if op == "!=":
        return int(left != right)
    if op == "in":
        if isinstance(right, list):
            return int(left in right)
        if isinstance(right, dict) or isinstance(right, str):
            return int(need_text(op, left) in right)
        raise wrong_kind(op, right)
    if op == "&":
        first = need_text(op, left)
        second = need_text(op, right)
        return check_length(first + second)
    if op in ["<", "<=", ">", ">="]:
        if isinstance(left, int):
            other = need_number(op, right)
            return compare(op, left - other)
        if isinstance(left, str):
            if not isinstance(right, str):
                raise wrong_kind(op, right)
            if left < right:
                return compare(op, -1)
            return compare(op, int(left > right))
        raise wrong_kind(op, left)
    a = need_number(op, left)
    b = need_number(op, right)
    if op == "+":
        return check_range(a + b)
    if op == "-":
        return check_range(a - b)
    if op == "*":
        return check_range(a * b)
    if b == 0:
        raise Failure("division by zero")
    if op == "/":
        return check_range(a // b)
    return a % b


def compare(op, difference):
    if op == "<":
        return int(difference < 0)
    if op == "<=":
        return int(difference <= 0)
    if op == ">":
        return int(difference > 0)
    return int(difference >= 0)


# ---------------------------------------------------------------- templates

class Node:
    """A line of a template, with the lines inside for a statement."""

    def __init__(self, kind, line):
        self.kind = kind
        self.line = line
        self.texts = []
        self.exprs = []
        self.names = []
        self.body = []
        self.other = []
        self.has_else = False


class Param:
    """A PARAM as it was typed: NAME or NAME=TEXT."""

    def __init__(self, field):
        self.field = field
        self.name = field
        self.default = None
        equals = field.find("=")
        self.has_default = equals >= 0
        if self.has_default:
            self.name = field[:equals]
            self.default = convert_text(field[equals + 1:])


def check_params(params):
    names = []
    for param in params:
        if param.name in names:
            raise Failure(f"{param.name} is there twice")
        names.append(param.name)
    defaults = False
    for param in params:
        if param.has_default:
            defaults = True
        elif defaults:
            raise Failure(f"{param.name} has no default")


class Template:
    def __init__(self, name, params, nodes):
        self.name = name
        self.params = params
        self.nodes = nodes

    def check_count(self, count):
        """Can the template be filled with so many values?"""
        most = len(self.params)
        least = 0
        for param in self.params:
            if not param.has_default:
                least += 1
        if least <= count <= most:
            return
        if least < most:
            raise Failure(f"{self.name} takes {least} to {most} values")
        raise Failure(f"{self.name} takes {most} values")

    def called_names(self):
        """All different names in the call statements, by name."""
        found = set()
        collect_calls(self.nodes, found)
        return sorted(found)


def collect_calls(nodes, found):
    for node in nodes:
        if node.kind == "call":
            found.add(node.names[0])
        collect_calls(node.body, found)
        collect_calls(node.other, found)


def parse_text_line(line, node):
    """Fill node.texts and node.exprs: texts[0] exprs[0] texts[1] ..."""
    stop = len(line.rstrip(" "))
    pos = len(line) - len(line.lstrip(" "))
    literal = ""
    while pos < stop:
        ch = line[pos]
        if ch == "{" and line[pos:pos + 2] == "{{":
            literal += "{{"
            pos += 2
        elif ch == "{":
            close = line.find("}", pos + 1)
            if close < 0:
                raise Failure(f"column {pos + 1}: {{ without }}")
            node.texts.append(literal)
            literal = ""
            node.exprs.append(parse_expression(line, pos + 1, close))
            pos = close + 1
        elif ch == "}" and line[pos:pos + 2] == "}}":
            literal += "}}"
            pos += 2
        elif ch == "}":
            raise Failure(f"column {pos + 1}: }} without {{")
        else:
            literal += ch
            pos += 1
    node.texts.append(literal)


class TemplateReader:
    """Reads the lines of a template block and collects the errors."""

    def __init__(self):
        self.nodes = []
        self.open = []
        self.errors = []
        self.count = 0

    def current(self):
        if len(self.open) == 0:
            return self.nodes
        node = self.open[-1]
        if node.has_else:
            return node.other
        return node.body

    def inside_loop(self):
        """Is there a for around this place that skip and leave can end?"""
        for node in self.open:
            if node.kind == "for" and not node.has_else:
                return True
        return False

    def read(self, number, line):
        self.count += 1
        try:
            if line.lstrip(" ").startswith("%"):
                self.statement(number, line)
            else:
                node = Node("line", number)
                self.current().append(node)
                parse_text_line(line, node)
        except Failure as failure:
            self.errors.append(f"line {number}: {failure.message}")

    def statement(self, number, line):
        stop = len(line.rstrip(" "))
        pos = line.index("%") + 1
        while pos < stop and line[pos] == " ":
            pos += 1
        end = pos
        while end < stop and line[end] != " ":
            end += 1
        word = line[pos:end]
        if word == "":
            raise Failure("empty statement")
        if word not in STATEMENTS:
            raise Failure(f"unknown statement {word}")
        if word == "end":
            if len(self.open) == 0:
                raise Failure("end does not fit here")
            self.open.pop()
            Parser(tokenize(line, end, stop)).finish()
            return
        if word == "else":
            if len(self.open) == 0:
                raise Failure("else does not fit here")
            top = self.open[-1]
            if top.has_else or (top.kind != "for" and top.kind != "if"):
                raise Failure("else does not fit here")
            top.has_else = True
            Parser(tokenize(line, end, stop)).finish()
            return
        if word in LOOP_EXITS and not self.inside_loop():
            raise Failure(f"{word} does not fit here")
        node = Node(word, number)
        self.current().append(node)
        if word in BLOCK_STATEMENTS:
            self.open.append(node)
        parser = Parser(tokenize(line, end, stop))
        if word == "for":
            node.names.append(parser.name())
            if parser.accept(","):
                node.names.append(parser.name())
            parser.expect("in")
            node.exprs.append(parser.expression())
        elif word == "let":
            node.names.append(parser.name())
            parser.expect("=")
            node.exprs.append(parser.expression())
        elif word == "call":
            node.names.append(parser.name())
            if parser.accept("with"):
                node.exprs = parser.expression_list()
        elif word not in LOOP_EXITS:
            node.exprs.append(parser.expression())
        parser.finish()

    def finish(self):
        for node in self.open:
            self.errors.append(f"line {node.line}: {node.kind} is not ended")


def show_nodes(nodes, depth, out):
    indent = "  " * depth
    for node in nodes:
        kind = node.kind
        if kind == "line":
            text = node.texts[0]
            for i, expr in enumerate(node.exprs):
                text += "{" + expr.show() + "}" + node.texts[i + 1]
            out.append(indent + text)
            continue
        words = indent + "% " + kind
        if kind == "for":
            words += " " + ", ".join(node.names) + " in " + node.exprs[0].show()
        elif kind == "let":
            words += " " + node.names[0] + " = " + node.exprs[0].show()
        elif kind == "call":
            words += " " + node.names[0]
            if len(node.exprs) > 0:
                words += " with " + ", ".join([expr.show() for expr in node.exprs])
        elif kind not in LOOP_EXITS:
            words += " " + node.exprs[0].show()
        out.append(words)
        if kind in BLOCK_STATEMENTS:
            show_nodes(node.body, depth + 1, out)
            if node.has_else:
                out.append(indent + "% else")
                show_nodes(node.other, depth + 1, out)
            out.append(indent + "% end")


# ---------------------------------------------------------------- rendering

class Renderer:
    def __init__(self, templates, values):
        self.templates = templates
        self.values = values
        self.steps = 0
        self.depth = 0

    def find(self, name, count):
        if name not in self.templates:
            raise Failure(f"no template {name}")
        template = self.templates[name]
        template.check_count(count)
        return template

    def fill(self, template, arguments, out):
        variables = {}
        for i, param in enumerate(template.params):
            if i < len(arguments):
                variables[param.name] = arguments[i]
            else:
                variables[param.name] = param.default
        self.depth += 1
        self.run(template.nodes, Scope(variables, self.values), out)
        self.depth -= 1

    def run(self, nodes, scope, out):
        """Do the lines; the result is the skip or leave that ended them, or ""."""
        for node in nodes:
            self.steps += 1
            if self.steps > LIMIT_STEPS:
                raise Stopped(node.line, "too many steps")
            try:
                ended_by = self.step(node, scope, out)
            except Failure as failure:
                raise Stopped(node.line, failure.message)
            if ended_by != "":
                return ended_by
        return ""

    def step(self, node, scope, out):
        """Do one line; the result is like that of run."""
        kind = node.kind
        ended_by = ""
        if kind in LOOP_EXITS:
            ended_by = kind
        elif kind == "line":
            out.append(self.text_line(node, scope))
        elif kind == "let":
            scope.variables[node.names[0]] = evaluate(node.exprs[0], scope)
        elif kind == "if":
            if evaluate(node.exprs[0], scope):
                ended_by = self.run(node.body, scope, out)
            else:
                ended_by = self.run(node.other, scope, out)
        elif kind == "for":
            ended_by = self.loop(node, scope, out)
        elif kind == "call":
            arguments = [evaluate(expr, scope) for expr in node.exprs]
            template = self.find(node.names[0], len(arguments))
            if self.depth >= LIMIT_CALLS:
                raise Failure("calls nested too deep")
            self.fill(template, arguments, out)
        elif kind == "prefix":
            before = need_text(kind, evaluate(node.exprs[0], scope))
            inside = []
            ended_by = self.run(node.body, scope, inside)
            for line in inside:
                out.append(check_length(before + line))
        else:
            between = need_text(kind, evaluate(node.exprs[0], scope))
            inside = []
            ended_by = self.run(node.body, scope, inside)
            if len(inside) > 0:
                total = len(between) * (len(inside) - 1)
                for line in inside:
                    total += len(line)
                if total > LIMIT_TEXT:
                    raise Failure("text too long")
                out.append(between.join(inside))
        return ended_by

    def text_line(self, node, scope):
        text = node.texts[0].replace("{{", "{").replace("}}", "}")
        for i, expr in enumerate(node.exprs):
            value = evaluate(expr, scope)
            text += need_text("insertion", value)
            text += node.texts[i + 1].replace("{{", "{").replace("}}", "}")
            check_length(text)
        return check_length(text)

    def loop(self, node, scope, out):
        """Do a for; a skip or leave in its else part belongs to one outside."""
        value = evaluate(node.exprs[0], scope)
        entries = []
        if isinstance(value, list):
            for i, item in enumerate(value):
                entries.append((item, i + 1))
        elif isinstance(value, dict):
            for key in value:
                entries.append((value[key], key))
        else:
            raise wrong_kind("for", value)
        if len(entries) == 0:
            return self.run(node.other, scope, out)
        for item, place in entries:
            scope.variables[node.names[0]] = item
            if len(node.names) > 1:
                scope.variables[node.names[1]] = place
            if self.run(node.body, scope, out) == "leave":
                break
        return ""


# ---------------------------------------------------------------- data

class DataReader:
    """Reads the lines of a data block; only the first error is kept."""

    def __init__(self):
        self.root = {}
        self.stack = [self.root]
        self.error = ""
        self.count = 0

    def read(self, number, line):
        if self.error != "":
            return
        text = line.strip(" ")
        top = self.stack[-1]
        if isinstance(top, list):
            if text == "]":
                self.stack.pop()
            elif text.startswith("-"):
                top.append(self.value(text[1:].lstrip(" ")))
            else:
                self.error = f"line {number}: bad line"
            return
        colon = text.find(":")
        if text == "}" and len(self.stack) > 1:
            self.stack.pop()
        elif colon > 0 and is_name(text[:colon]):
            key = text[:colon]
            if key in top:
                self.error = f"line {number}: {key} is there twice"
            else:
                top[key] = self.value(text[colon + 1:].lstrip(" "))
        else:
            self.error = f"line {number}: bad line"

    def value(self, text):
        if text == "[":
            items = []
            self.stack.append(items)
            return items
        if text == "{":
            record = {}
            self.stack.append(record)
            return record
        self.count += 1
        return convert_text(text)


# ---------------------------------------------------------------- commands

def parse_path(field):
    """The parts of a PATH, or None if the field has a wrong form."""
    parts = field.split(".")
    if not is_name(parts[0]):
        return None
    result = [parts[0]]
    for part in parts[1:]:
        if is_name(part):
            result.append(part)
        elif is_digits(part) and 1 <= int(part) <= 9999:
            result.append(str(int(part)))
        else:
            return None
    return result


class Program:
    def __init__(self, lines):
        self.lines = lines
        self.position = 0
        self.values = {}
        self.templates = {}

    def run(self):
        while self.position < len(self.lines):
            line = self.lines[self.position]
            self.position += 1
            text = line.strip(" ")
            if text == "" or text.startswith("#"):
                continue
            number = self.position
            try:
                self.command(number, line)
            except Failure as failure:
                print(f"line {number}: {failure.message}")

    def block(self):
        """The lines of a block with their numbers, and whether end was found."""
        body = []
        while self.position < len(self.lines):
            line = self.lines[self.position]
            self.position += 1
            text = line.strip(" ")
            if text == "end":
                return body, True
            if text != "" and not text.startswith("#"):
                body.append((self.position, line))
        return body, False

    def command(self, number, line):
        words = line.split()
        word = words[0]
        args = words[1:]
        if word == "data":
            self.data(number, args)
        elif word == "template":
            self.template(args)
        elif word == "set":
            self.set_value(line, args)
        elif word == "drop":
            self.drop(args)
        elif word == "print":
            if len(args) == 0:
                raise Failure("wrong number of fields")
            text = line.rstrip(" ")
            start = text.index("print") + len("print")
            expr = parse_expression(text, start, len(text))
            print(format_value(evaluate(expr, Scope({}, self.values))))
        elif word == "render":
            self.render(line, args)
        elif word == "show":
            self.show(args)
        elif word == "calls":
            self.calls(args)
        else:
            raise Failure(f"unknown command {word}")

    def data(self, number, args):
        body, ended = self.block()
        if len(args) != 1:
            raise Failure("wrong number of fields")
        name = args[0]
        if not is_name(name):
            raise Failure(f"bad field {name}")
        if not ended:
            raise Failure("data without end")
        reader = DataReader()
        for line_number, line in body:
            reader.read(line_number, line)
        if reader.error != "":
            print(reader.error)
        elif len(reader.stack) > 1:
            raise Failure(f"{len(reader.stack) - 1} parts are open")
        else:
            self.values[name] = reader.root
            print(f"data {name}: {reader.count} values")

    def template(self, args):
        body, ended = self.block()
        if len(args) == 0:
            raise Failure("wrong number of fields")
        name = args[0]
        if not is_name(name):
            raise Failure(f"bad field {name}")
        params = [Param(field) for field in args[1:]]
        for param in params:
            if not is_name(param.name):
                raise Failure(f"bad field {param.field}")
        if not ended:
            raise Failure("template without end")
        check_params(params)
        reader = TemplateReader()
        for line_number, line in body:
            reader.read(line_number, line)
        reader.finish()
        if len(reader.errors) > 0:
            for error in reader.errors:
                print(error)
            return
        self.templates[name] = Template(name, params, reader.nodes)
        print(f"template {name}: {reader.count} lines")

    def walk(self, parts):
        """The list or record that has the last part of the PATH."""
        name = parts[0]
        if name not in self.values:
            raise Failure(f"no value {name}")
        value = self.values[name]
        before = name
        for i in range(1, len(parts)):
            part = parts[i]
            if not isinstance(value, list) and not isinstance(value, dict):
                raise Failure(f"{before} has no parts")
            if i == len(parts) - 1:
                return value
            if isinstance(value, list) and is_digits(part) and int(part) <= len(value):
                value = value[int(part) - 1]
            elif isinstance(value, dict) and part in value:
                value = value[part]
            else:
                raise Failure(f"{before} has no part {part}")
            before += "." + part
        return value

    def set_value(self, line, args):
        if len(args) < 2:
            raise Failure("wrong number of fields")
        parts = parse_path(args[0])
        if parts is None:
            raise Failure(f"bad field {args[0]}")
        rest = line.strip(" ")[len("set"):].lstrip(" ")
        value = convert_text(rest[len(args[0]):].strip(" "))
        if len(parts) == 1:
            self.values[parts[0]] = value
            return
        holder = self.walk(parts)
        part = parts[-1]
        if isinstance(holder, list) and is_digits(part) and int(part) <= len(holder) + 1:
            position = int(part) - 1
            if position == len(holder):
                holder.append(value)
            else:
                holder[position] = value
        elif isinstance(holder, dict) and not is_digits(part):
            holder[part] = value
        else:
            raise Failure(f"{'.'.join(parts[:-1])} has no part {part}")

    def drop(self, args):
        if len(args) != 1:
            raise Failure("wrong number of fields")
        parts = parse_path(args[0])
        if parts is None:
            raise Failure(f"bad field {args[0]}")
        if len(parts) == 1:
            if parts[0] not in self.values:
                raise Failure(f"no value {parts[0]}")
            del self.values[parts[0]]
            return
        holder = self.walk(parts)
        part = parts[-1]
        if isinstance(holder, list) and is_digits(part) and int(part) <= len(holder):
            del holder[int(part) - 1]
        elif isinstance(holder, dict) and part in holder:
            del holder[part]
        else:
            raise Failure(f"{'.'.join(parts[:-1])} has no part {part}")

    def render(self, line, args):
        if len(args) == 0 or len(args) == 2:
            raise Failure("wrong number of fields")
        name = args[0]
        if not is_name(name):
            raise Failure(f"bad field {name}")
        exprs = []
        if len(args) > 2:
            if args[1] != "with":
                raise Failure(f"bad field {args[1]}")
            text = line.rstrip(" ")
            after_word = text.index("render") + len("render")
            after_name = text.index(name, after_word) + len(name)
            start = text.index("with", after_name) + len("with")
            parser = Parser(tokenize(text, start, len(text)))
            exprs = parser.expression_list()
            parser.finish()
        renderer = Renderer(self.templates, self.values)
        template = renderer.find(name, len(exprs))
        scope = Scope({}, self.values)
        arguments = [evaluate(expr, scope) for expr in exprs]
        out = []
        try:
            renderer.fill(template, arguments, out)
        except Stopped as stopped:
            raise Failure(f"stopped at line {stopped.line}: {stopped.message}")
        printed = False
        for text in out:
            text = text.rstrip(" ")
            if text != "":
                print(text)
                printed = True
        if not printed:
            print("nothing to print")

    def existing_template(self, args):
        """The template that is the only field of a command."""
        if len(args) != 1:
            raise Failure("wrong number of fields")
        name = args[0]
        if not is_name(name):
            raise Failure(f"bad field {name}")
        if name not in self.templates:
            raise Failure(f"no template {name}")
        return self.templates[name]

    def show(self, args):
        template = self.existing_template(args)
        fields = [param.field for param in template.params]
        print(" ".join(["template", template.name] + fields))
        out = []
        show_nodes(template.nodes, 1, out)
        for text in out:
            print(text.rstrip(" "))
        print("end")

    def calls(self, args):
        name = self.existing_template(args).name
        called = []
        for other in self.templates[name].called_names():
            if other in self.templates:
                called.append(other)
            else:
                called.append(other + " (not there)")
        callers = []
        for other in sorted(self.templates):
            if name in self.templates[other].called_names():
                callers.append(other)
        print(f"{name} calls {', '.join(called) or 'nothing'}")
        print(f"{name} is called by {', '.join(callers) or 'nothing'}")


def main():
    sys.setrecursionlimit(20000)
    Program(sys.stdin.read().split("\n")).run()


main()
