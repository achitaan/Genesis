"""Keep data and text templates, and fill the templates with the data."""

import re
import sys

LIMIT = 999999999999
MAX_TEXT = 10000
MAX_STEPS = 100000
MAX_DEPTH = 40

RESERVED = ("and", "or", "not", "in")
NAME_RE = re.compile(r"[a-z][a-z0-9_]*\Z")
CANONICAL_RE = re.compile(r"(0|-?[1-9][0-9]*)\Z")
TOKEN_RE = re.compile(
    r'(?P<word>[a-z][a-z0-9_]*)|(?P<number>[0-9]+)|(?P<text>"[^"]*")'
    r"|(?P<op>!=|<=|>=|[=<>&+\-*/%|()\[\],.])"
)

FILTER_ARGS = {
    "upper": 0, "lower": 0, "size": 0, "money": 0, "first": 0, "last": 0,
    "sort": 0, "min": 0, "max": 0, "sum": 0, "keys": 0, "pad": 1, "right": 1,
    "cut": 1, "join": 1, "split": 1, "replace": 2, "by": 1, "pick": 1,
    "where": 2, "group": 1, "default": 1,
}

# Strength of the operators, from the weakest to the strongest.
FILTER_LEVEL = 0
NOT_LEVEL = 3
COMPARE_LEVEL = 4
NEGATE_LEVEL = 8
PRIMARY_LEVEL = 9
BINARY_LEVELS = {
    "or": 1, "and": 2,
    "=": 4, "!=": 4, "<": 4, "<=": 4, ">": 4, ">=": 4, "in": 4,
    "&": 5, "+": 6, "-": 6, "*": 7, "/": 7, "%": 7,
}


class CommandError(Exception):
    """A message about the line that is being read or calculated."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class Stopped(Exception):
    """A message about a template line, met while a template is filled."""

    def __init__(self, line, message):
        super().__init__(message)
        self.line = line
        self.message = message


def is_name(word):
    return NAME_RE.match(word) is not None and word not in RESERVED


def to_value(text):
    """A written text becomes a number if it is written like one."""
    if CANONICAL_RE.match(text) and len(text) <= 14 and abs(int(text)) <= LIMIT:
        return int(text)
    return text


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


def wrong(operator, value):
    return CommandError(operator + " cannot take " + kind_of(value))


def need_number(operator, value):
    if isinstance(value, int):
        return value
    raise wrong(operator, value)


def need_text(operator, value):
    if isinstance(value, str):
        return value
    if isinstance(value, int):
        return str(value)
    raise wrong(operator, value)


def need_list(operator, value):
    if isinstance(value, list):
        return value
    raise wrong(operator, value)


def check_number(number):
    if number < -LIMIT or number > LIMIT:
        raise CommandError("number too large")
    return number


def check_text(text):
    if len(text) > MAX_TEXT:
        raise CommandError("text too long")
    return text


def show_value(value):
    if value is None:
        return "nothing"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return '"' + value + '"'
    if isinstance(value, list):
        return "[" + ", ".join(show_value(item) for item in value) + "]"
    pairs = [key + ": " + show_value(item) for key, item in value.items()]
    return "{" + ", ".join(pairs) + "}"


# ---------------------------------------------------------------- filters

def sort_key(value):
    if isinstance(value, int):
        return (0, value, "")
    return (1, 0, value)


def sorted_values(name, value):
    items = need_list(name, value)
    for item in items:
        if not isinstance(item, (int, str)):
            raise wrong(name, item)
    return sorted(items, key=sort_key)


def money(number):
    sign = "-" if number < 0 else ""
    number = abs(number)
    return "%s%s.%02d" % (sign, format(number // 100, ","), number % 100)


def pad_filter(name, value, width_value):
    text = need_text(name, value)
    width = need_number(name, width_value)
    if width > MAX_TEXT:
        raise CommandError("text too long")
    if name == "pad":
        return text + " " * max(0, width - len(text))
    return " " * max(0, width - len(text)) + text


def join_filter(value, between_value):
    items = need_list("join", value)
    between = need_text("join", between_value)
    pieces = [need_text("join", item) for item in items]
    total = sum(len(piece) for piece in pieces)
    total += len(between) * max(0, len(pieces) - 1)
    if total > MAX_TEXT:
        raise CommandError("text too long")
    return between.join(pieces)


def split_filter(value, between_value):
    text = need_text("split", value)
    between = need_text("split", between_value)
    if between == "":
        pieces = list(text)
    else:
        pieces = text.split(between)
    return [to_value(piece) for piece in pieces]


def replace_filter(value, old_value, new_value):
    text = need_text("replace", value)
    old = need_text("replace", old_value)
    new = need_text("replace", new_value)
    if old == "":
        return text
    if len(text) + text.count(old) * (len(new) - len(old)) > MAX_TEXT:
        raise CommandError("text too long")
    return text.replace(old, new)


def record_filter(name, value, args):
    """The filters by, pick, where and group, which work on records."""
    items = need_list(name, value)
    key = need_text(name, args[0])
    for item in items:
        if not isinstance(item, dict):
            raise wrong(name, item)
        if name in ("by", "group") and not isinstance(item.get(key), (int, str)):
            raise wrong(name, item.get(key))
    if name == "by":
        return sorted(items, key=lambda record: sort_key(record[key]))
    if name == "pick":
        return [item[key] for item in items if key in item]
    if name == "where":
        return [item for item in items if item.get(key) == args[1]]
    groups = {}
    for item in items:
        groups.setdefault(item[key], []).append(item)
    return [{"key": found, "items": members} for found, members in groups.items()]


def apply_filter(name, value, args):
    if name == "upper":
        return need_text(name, value).upper()
    if name == "lower":
        return need_text(name, value).lower()
    if name == "size":
        if isinstance(value, (list, dict)):
            return len(value)
        return len(need_text(name, value))
    if name == "money":
        return money(need_number(name, value))
    if name in ("first", "last"):
        items = need_list(name, value)
        if not items:
            return None
        return items[0] if name == "first" else items[-1]
    if name in ("sort", "min", "max"):
        ordered = sorted_values(name, value)
        if name == "sort":
            return ordered
        if not ordered:
            return None
        return ordered[0] if name == "min" else ordered[-1]
    if name == "sum":
        items = need_list(name, value)
        total = 0
        for item in items:
            total += need_number(name, item)
        return check_number(total)
    if name == "keys":
        if not isinstance(value, dict):
            raise wrong(name, value)
        return list(value.keys())
    if name in ("pad", "right"):
        return pad_filter(name, value, args[0])
    if name == "cut":
        text = need_text(name, value)
        count = need_number(name, args[0])
        return text[:max(0, count)]
    if name == "join":
        return join_filter(value, args[0])
    if name == "split":
        return split_filter(value, args[0])
    if name == "replace":
        return replace_filter(value, args[0], args[1])
    if name == "default":
        return args[0] if value is None else value
    return record_filter(name, value, args)


# ---------------------------------------------------------------- expressions

class Expr:
    level = PRIMARY_LEVEL

    def evaluate(self, scope):
        raise NotImplementedError

    def source(self):
        raise NotImplementedError

    def wrapped(self, needed):
        """The source, in parentheses if it is weaker than needed."""
        if self.level < needed:
            return "(" + self.source() + ")"
        return self.source()


class Literal(Expr):
    def __init__(self, value):
        self.value = value

    def evaluate(self, scope):
        return self.value

    def source(self):
        return show_value(self.value)


class Variable(Expr):
    def __init__(self, name):
        self.name = name

    def evaluate(self, scope):
        if self.name in scope.variables:
            return scope.variables[self.name]
        return scope.values.get(self.name)

    def source(self):
        return self.name


class Member(Expr):
    def __init__(self, base, name):
        self.base = base
        self.name = name

    def evaluate(self, scope):
        base = self.base.evaluate(scope)
        if base is None:
            return None
        if isinstance(base, dict):
            return base.get(self.name)
        raise wrong(".", base)

    def source(self):
        return self.base.wrapped(PRIMARY_LEVEL) + "." + self.name


class Index(Expr):
    def __init__(self, base, key):
        self.base = base
        self.key = key

    def evaluate(self, scope):
        base = self.base.evaluate(scope)
        key = self.key.evaluate(scope)
        if base is None:
            return None
        if isinstance(base, dict):
            return base.get(need_text("[]", key))
        if isinstance(base, list):
            position = need_number("[]", key)
            if 1 <= position <= len(base):
                return base[position - 1]
            return None
        raise wrong("[]", base)

    def source(self):
        return self.base.wrapped(PRIMARY_LEVEL) + "[" + self.key.source() + "]"


class Not(Expr):
    level = NOT_LEVEL

    def __init__(self, operand):
        self.operand = operand

    def evaluate(self, scope):
        return 0 if self.operand.evaluate(scope) else 1

    def source(self):
        return "not " + self.operand.wrapped(NOT_LEVEL)


class Negate(Expr):
    level = NEGATE_LEVEL

    def __init__(self, operand):
        self.operand = operand

    def evaluate(self, scope):
        return check_number(-need_number("-", self.operand.evaluate(scope)))

    def source(self):
        return "-" + self.operand.wrapped(NEGATE_LEVEL)


def compare(operator, left, right):
    if not isinstance(left, (int, str)):
        raise wrong(operator, left)
    if kind_of(right) != kind_of(left):
        raise wrong(operator, right)
    if operator == "<":
        return int(left < right)
    if operator == "<=":
        return int(left <= right)
    if operator == ">":
        return int(left > right)
    return int(left >= right)


def contains(left, right):
    if isinstance(right, list):
        return int(left in right)
    if isinstance(right, (dict, str, int)):
        if isinstance(right, int):
            right = str(right)
        return int(need_text("in", left) in right)
    raise wrong("in", right)


def arithmetic(operator, left, right):
    first = need_number(operator, left)
    second = need_number(operator, right)
    if operator == "+":
        return check_number(first + second)
    if operator == "-":
        return check_number(first - second)
    if operator == "*":
        return check_number(first * second)
    if second == 0:
        raise CommandError("division by zero")
    if operator == "/":
        return check_number(first // second)
    return first % second


class Binary(Expr):
    def __init__(self, operator, left, right):
        self.operator = operator
        self.left = left
        self.right = right
        self.level = BINARY_LEVELS[operator]

    def evaluate(self, scope):
        operator = self.operator
        left = self.left.evaluate(scope)
        if operator == "or":
            return left if left else self.right.evaluate(scope)
        if operator == "and":
            return self.right.evaluate(scope) if left else left
        right = self.right.evaluate(scope)
        if operator == "=":
            return int(left == right)
        if operator == "!=":
            return int(left != right)
        if operator == "in":
            return contains(left, right)
        if operator == "&":
            return check_text(need_text("&", left) + need_text("&", right))
        if operator in ("<", "<=", ">", ">="):
            return compare(operator, left, right)
        return arithmetic(operator, left, right)

    def source(self):
        left_needed = self.level
        if self.level == COMPARE_LEVEL:
            left_needed += 1
        return (self.left.wrapped(left_needed) + " " + self.operator + " "
                + self.right.wrapped(self.level + 1))


class Filtered(Expr):
    level = FILTER_LEVEL

    def __init__(self, value, name, args):
        self.value = value
        self.name = name
        self.args = args

    def evaluate(self, scope):
        value = self.value.evaluate(scope)
        args = [arg.evaluate(scope) for arg in self.args]
        result = apply_filter(self.name, value, args)
        if isinstance(result, str):
            check_text(result)
        return result

    def source(self):
        text = self.value.source() + " | " + self.name
        for arg in self.args:
            text += " " + arg.wrapped(PRIMARY_LEVEL)
        return text


class Scope:
    """The global values and the variables of one template."""

    def __init__(self, values, variables):
        self.values = values
        self.variables = variables


# ---------------------------------------------------------------- parsing

class Token:
    def __init__(self, kind, text, column):
        self.kind = kind
        self.text = text
        self.column = column


class Parser:
    """Reads expressions from line[start:stop] of an input line."""

    def __init__(self, line, start, stop):
        self.tokens = tokenize(line, start, stop)
        self.position = 0
        end = len(line[:stop].rstrip(" "))
        self.end_column = max(end, start) + 1

    def peek(self):
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return Token("end", "", self.end_column)

    def next_is(self, text):
        token = self.peek()
        return token.kind in ("op", "word") and token.text == text

    def take(self):
        token = self.peek()
        self.position += 1
        return token

    def accept(self, text):
        if self.next_is(text):
            self.position += 1
            return True
        return False

    def fail(self):
        token = self.peek()
        what = "end" if token.kind == "end" else token.text
        raise CommandError("column %d: unexpected %s" % (token.column, what))

    def expect(self, text):
        if not self.accept(text):
            self.fail()

    def finish(self):
        if self.peek().kind != "end":
            self.fail()

    def name(self):
        token = self.peek()
        if token.kind != "word" or token.text in RESERVED:
            self.fail()
        self.position += 1
        return token.text

    def expression(self):
        result = self.binary(1)
        while self.accept("|"):
            token = self.peek()
            if token.kind != "word" or token.text in RESERVED:
                self.fail()
            if token.text not in FILTER_ARGS:
                raise CommandError("column %d: unknown filter %s"
                                   % (token.column, token.text))
            self.take()
            args = [self.primary() for _ in range(FILTER_ARGS[token.text])]
            result = Filtered(result, token.text, args)
        return result

    def binary(self, level):
        if level == NOT_LEVEL:
            if self.accept("not"):
                return Not(self.binary(NOT_LEVEL))
            return self.binary(level + 1)
        if level == NEGATE_LEVEL:
            if self.accept("-"):
                return Negate(self.binary(NEGATE_LEVEL))
            return self.primary()
        result = self.binary(level + 1)
        while True:
            token = self.peek()
            if token.kind not in ("op", "word") or BINARY_LEVELS.get(token.text) != level:
                return result
            self.take()
            result = Binary(token.text, result, self.binary(level + 1))
            if level == COMPARE_LEVEL:
                return result

    def primary(self):
        token = self.peek()
        if token.kind == "number":
            self.take()
            result = Literal(int(token.text))
        elif token.kind == "text":
            self.take()
            result = Literal(token.text[1:-1])
        elif token.kind == "word" and token.text not in RESERVED:
            self.take()
            result = Variable(token.text)
        elif self.accept("("):
            result = self.expression()
            self.expect(")")
        else:
            self.fail()
        while True:
            if self.accept("."):
                result = Member(result, self.name())
            elif self.accept("["):
                result = Index(result, self.expression())
                self.expect("]")
            else:
                return result

    def expression_list(self):
        result = [self.expression()]
        while self.accept(","):
            result.append(self.expression())
        return result


def tokenize(line, start, stop):
    tokens = []
    position = start
    while position < stop:
        if line[position] == " ":
            position += 1
            continue
        match = TOKEN_RE.match(line, position, stop)
        if match is None:
            if line[position] == '"':
                raise CommandError("column %d: text without end" % (position + 1))
            raise CommandError("column %d: unexpected character %s"
                               % (position + 1, line[position]))
        kind = match.lastgroup
        text = match.group()
        if kind == "number" and (len(text.lstrip("0")) > 12):
            raise CommandError("column %d: number too large" % (position + 1))
        tokens.append(Token(kind, text, position + 1))
        position = match.end()
    return tokens


# ---------------------------------------------------------------- templates

# What a statement can return to end the turns of the innermost for around it.
SKIP = "skip"
LEAVE = "leave"


class Run:
    """The state of one render command."""

    def __init__(self, values, templates):
        self.values = values
        self.templates = templates
        self.steps = 0
        self.depth = 0

    def count(self, line):
        self.steps += 1
        if self.steps > MAX_STEPS:
            raise Stopped(line, "too many steps")

    def call(self, template, args, output):
        self.depth += 1
        scope = Scope(self.values, template.variables(args))
        self.run_block(template.body, scope, output)
        self.depth -= 1

    def run_block(self, statements, scope, output):
        """Do the statements; returns SKIP or LEAVE if one of these ended them."""
        for statement in statements:
            self.count(statement.line)
            try:
                signal = statement.run(self, scope, output)
            except CommandError as error:
                raise Stopped(statement.line, error.message)
            if signal is not None:
                return signal
        return None


class Statement:
    word = ""

    def __init__(self, line):
        self.line = line
        self.body = []
        self.orelse = []
        self.has_else = False

    def run(self, run, scope, output):
        """Do the statement; returns SKIP, LEAVE or None, as run_block does."""
        raise NotImplementedError

    def called_names(self):
        """The names in the call statements in here."""
        names = set()
        for statement in self.body + self.orelse:
            names |= statement.called_names()
        return names

    def header(self):
        raise NotImplementedError

    def has_block(self):
        return False

    def show(self, depth, output):
        indent = "  " * depth
        output.append(indent + self.header())
        if not self.has_block():
            return
        for statement in self.body:
            statement.show(depth + 1, output)
        if self.has_else:
            output.append(indent + "% else")
            for statement in self.orelse:
                statement.show(depth + 1, output)
        output.append(indent + "% end")


class TextLine(Statement):
    """A text line, made of literal parts and insertions."""

    def __init__(self, line, parts):
        super().__init__(line)
        self.parts = parts

    def run(self, run, scope, output):
        pieces = []
        length = 0
        for source, value, expr in self.parts:
            if expr is not None:
                result = expr.evaluate(scope)
                value = need_text("insertion", result)
            pieces.append(value)
            length += len(value)
            if length > MAX_TEXT:
                raise CommandError("text too long")
        output.append("".join(pieces))

    def show(self, depth, output):
        pieces = []
        for source, value, expr in self.parts:
            if expr is None:
                pieces.append(source)
            else:
                pieces.append("{" + expr.source() + "}")
        output.append("  " * depth + "".join(pieces))


class Let(Statement):
    def __init__(self, line, name, expr):
        super().__init__(line)
        self.name = name
        self.expr = expr

    def run(self, run, scope, output):
        scope.variables[self.name] = self.expr.evaluate(scope)

    def header(self):
        return "% let " + self.name + " = " + self.expr.source()


class Call(Statement):
    def __init__(self, line, name, args):
        super().__init__(line)
        self.name = name
        self.args = args

    def run(self, run, scope, output):
        args = [arg.evaluate(scope) for arg in self.args]
        template = run.templates.get(self.name)
        if template is None:
            raise CommandError("no template " + self.name)
        template.check_count(len(args))
        if run.depth >= MAX_DEPTH:
            raise CommandError("calls nested too deep")
        run.call(template, args, output)

    def called_names(self):
        return {self.name}

    def header(self):
        text = "% call " + self.name
        if self.args:
            text += " with " + ", ".join(arg.source() for arg in self.args)
        return text


class LoopExit(Statement):
    """The statements skip and leave; the word is also the signal."""

    def __init__(self, line, word):
        super().__init__(line)
        self.word = word

    def run(self, run, scope, output):
        return self.word

    def header(self):
        return "% " + self.word


class For(Statement):
    word = "for"

    def __init__(self, line, name, second, expr):
        super().__init__(line)
        self.name = name
        self.second = second
        self.expr = expr

    def has_block(self):
        return True

    def run(self, run, scope, output):
        value = self.expr.evaluate(scope)
        if isinstance(value, list):
            pairs = [(item, position + 1) for position, item in enumerate(value)]
        elif isinstance(value, dict):
            pairs = [(item, key) for key, item in value.items()]
        else:
            raise wrong("for", value)
        for item, position in pairs:
            scope.variables[self.name] = item
            if self.second is not None:
                scope.variables[self.second] = position
            if run.run_block(self.body, scope, output) == LEAVE:
                break
        if not pairs:
            return run.run_block(self.orelse, scope, output)
        return None

    def header(self):
        names = self.name
        if self.second is not None:
            names += ", " + self.second
        return "% for " + names + " in " + self.expr.source()


class If(Statement):
    word = "if"

    def __init__(self, line, expr):
        super().__init__(line)
        self.expr = expr

    def has_block(self):
        return True

    def run(self, run, scope, output):
        if self.expr.evaluate(scope):
            return run.run_block(self.body, scope, output)
        return run.run_block(self.orelse, scope, output)

    def header(self):
        return "% if " + self.expr.source()


class Prefix(Statement):
    word = "prefix"

    def __init__(self, line, expr):
        super().__init__(line)
        self.expr = expr

    def has_block(self):
        return True

    def run(self, run, scope, output):
        prefix = need_text("prefix", self.expr.evaluate(scope))
        lines = []
        signal = run.run_block(self.body, scope, lines)
        for text in lines:
            output.append(check_text(prefix + text))
        return signal

    def header(self):
        return "% prefix " + self.expr.source()


class Join(Statement):
    word = "join"

    def __init__(self, line, expr):
        super().__init__(line)
        self.expr = expr

    def has_block(self):
        return True

    def run(self, run, scope, output):
        between = need_text("join", self.expr.evaluate(scope))
        lines = []
        signal = run.run_block(self.body, scope, lines)
        if lines:
            output.append(check_text(between.join(lines)))
        return signal

    def header(self):
        return "% join " + self.expr.source()


class Param:
    """A PARAM of a template, typed as NAME or, with a default, as NAME=TEXT."""

    def __init__(self, source):
        self.source = source
        self.name, equals, text = source.partition("=")
        self.has_default = equals != ""
        self.default = to_value(text) if self.has_default else None


def check_params(params):
    names = set()
    for param in params:
        if param.name in names:
            raise CommandError(param.name + " is there twice")
        names.add(param.name)
    defaults_begun = False
    for param in params:
        if defaults_begun and not param.has_default:
            raise CommandError(param.name + " has no default")
        defaults_begun = param.has_default


class Template:
    def __init__(self, name, params, body):
        self.name = name
        self.params = params
        self.body = body

    def check_count(self, count):
        """Check that this number of values fits the PARAMs."""
        most = len(self.params)
        least = sum(not param.has_default for param in self.params)
        if least <= count <= most:
            return
        if least < most:
            raise CommandError("%s takes %d to %d values" % (self.name, least, most))
        raise CommandError("%s takes %d values" % (self.name, most))

    def variables(self, args):
        """The variables at the beginning, with defaults where args are missing."""
        result = {param.name: param.default for param in self.params}
        result.update(zip(result, args))
        return result

    def called_names(self):
        names = set()
        for statement in self.body:
            names |= statement.called_names()
        return names


def parse_text_line(number, line):
    """Split a text line into literal parts and insertions."""
    parts = []
    position = len(line) - len(line.lstrip(" "))
    stop = len(line.rstrip(" "))
    while position < stop:
        pair = line[position:position + 2]
        if pair in ("{{", "}}"):
            parts.append((pair, pair[0], None))
            position += 2
        elif line[position] == "{":
            close = line.find("}", position + 1)
            if close < 0:
                raise CommandError("column %d: { without }" % (position + 1))
            parser = Parser(line, position + 1, close)
            expr = parser.expression()
            parser.finish()
            parts.append(("", "", expr))
            position = close + 1
        elif line[position] == "}":
            raise CommandError("column %d: } without {" % (position + 1))
        else:
            parts.append((line[position], line[position], None))
            position += 1
    return TextLine(number, parts)


class Frame:
    """A statement that is not ended yet."""

    def __init__(self, line, word):
        self.line = line
        self.word = word
        self.statement = None
        self.in_else = False


class TemplateReader:
    """Builds the statements of a template from the lines of its block."""

    def __init__(self):
        self.body = []
        self.frames = []
        self.errors = []

    def add(self, statement):
        if not self.frames:
            self.body.append(statement)
            return
        frame = self.frames[-1]
        if frame.statement is None:
            return
        if frame.in_else:
            frame.statement.orelse.append(statement)
        else:
            frame.statement.body.append(statement)

    def read(self, number, line):
        try:
            stripped = line.strip(" ")
            if stripped.startswith("%"):
                self.read_statement(number, line)
            else:
                self.add(parse_text_line(number, line))
        except CommandError as error:
            self.errors.append((number, error.message))

    def read_statement(self, number, line):
        stop = len(line.rstrip(" "))
        position = line.index("%") + 1
        while position < stop and line[position] == " ":
            position += 1
        if position >= stop:
            raise CommandError("empty statement")
        end = line.find(" ", position, stop)
        if end < 0:
            end = stop
        word = line[position:end]
        if word in ("else", "end"):
            self.read_closing(word, line, end, stop)
        elif word in ("for", "if", "prefix", "join"):
            frame = Frame(number, word)
            try:
                frame.statement = self.read_opening(number, word, Parser(line, end, stop))
                self.add(frame.statement)
            finally:
                self.frames.append(frame)
        elif word == "let":
            parser = Parser(line, end, stop)
            name = parser.name()
            parser.expect("=")
            expr = parser.expression()
            parser.finish()
            self.add(Let(number, name, expr))
        elif word == "call":
            parser = Parser(line, end, stop)
            name = parser.name()
            args = []
            if parser.accept("with"):
                args = parser.expression_list()
            parser.finish()
            self.add(Call(number, name, args))
        elif word in (SKIP, LEAVE):
            if not self.inside_loop():
                raise CommandError(word + " does not fit here")
            Parser(line, end, stop).finish()
            self.add(LoopExit(number, word))
        else:
            raise CommandError("unknown statement " + word)

    def inside_loop(self):
        """Whether a for is open that skip and leave can act on here."""
        return any(frame.word == "for" and not frame.in_else for frame in self.frames)

    def read_opening(self, number, word, parser):
        if word == "for":
            name = parser.name()
            second = None
            if parser.accept(","):
                second = parser.name()
            parser.expect("in")
            expr = parser.expression()
            parser.finish()
            return For(number, name, second, expr)
        expr = parser.expression()
        parser.finish()
        if word == "if":
            return If(number, expr)
        if word == "prefix":
            return Prefix(number, expr)
        return Join(number, expr)

    def read_closing(self, word, line, start, stop):
        if not self.frames:
            raise CommandError(word + " does not fit here")
        frame = self.frames[-1]
        if word == "end":
            self.frames.pop()
        else:
            if frame.word not in ("for", "if") or frame.in_else:
                raise CommandError("else does not fit here")
            frame.in_else = True
            if frame.statement is not None:
                frame.statement.has_else = True
        Parser(line, start, stop).finish()

    def finish(self):
        for frame in self.frames:
            self.errors.append((frame.line, frame.word + " is not ended"))


# ---------------------------------------------------------------- data

def read_data(lines):
    """Read the lines of a data block; returns (record, count, open parts, error)."""
    root = {}
    stack = [root]
    count = 0
    for number, line in lines:
        text = line.strip(" ")
        current = stack[-1]
        if len(stack) > 1 and text == ("]" if isinstance(current, list) else "}"):
            stack.pop()
            continue
        if isinstance(current, list):
            if not text.startswith("-"):
                return root, count, 0, (number, "bad line")
            key = None
            rest = text[1:].lstrip(" ")
        else:
            key, colon, rest = text.partition(":")
            if not colon or not is_name(key):
                return root, count, 0, (number, "bad line")
            if key in current:
                return root, count, 0, (number, key + " is there twice")
            rest = rest.lstrip(" ")
        if rest == "[":
            value = []
        elif rest == "{":
            value = {}
        else:
            value = to_value(rest)
            count += 1
        if key is None:
            current.append(value)
        else:
            current[key] = value
        if rest in ("[", "{"):
            stack.append(value)
    return root, count, len(stack) - 1, None


def parse_path(text):
    """The parts of a PATH: names and positions; None if it has a wrong form."""
    pieces = text.split(".")
    if not is_name(pieces[0]):
        return None
    parts = [pieces[0]]
    for piece in pieces[1:]:
        if is_name(piece):
            parts.append(piece)
        elif re.match(r"[0-9]+\Z", piece) and 1 <= int(piece) <= 9999:
            parts.append(int(piece))
        else:
            return None
    return parts


def has_part(holder, part):
    if isinstance(holder, dict):
        return isinstance(part, str) and part in holder
    return isinstance(part, int) and part <= len(holder)


def follow_path(values, parts, adding):
    """The holder of the last part of a PATH."""
    if len(parts) > 1 or not adding:
        if parts[0] not in values:
            raise CommandError("no value " + parts[0])
    holder = values
    so_far = parts[0]
    for index in range(1, len(parts)):
        value = holder[parts[index - 1]] if isinstance(holder, dict) else holder[parts[index - 1] - 1]
        part = parts[index]
        if not isinstance(value, (dict, list)):
            raise CommandError(so_far + " has no parts")
        last = index == len(parts) - 1
        fits = has_part(value, part)
        if not fits and last and adding:
            if isinstance(value, dict):
                fits = isinstance(part, str)
            else:
                fits = part == len(value) + 1
        if not fits:
            raise CommandError("%s has no part %s" % (so_far, part))
        holder = value
        so_far += "." + str(part)
    return holder


# ---------------------------------------------------------------- commands

class Word:
    def __init__(self, text, start):
        self.text = text
        self.start = start


def split_words(line):
    return [Word(match.group(), match.start()) for match in re.finditer(r"[^ ]+", line)]


class Program:
    def __init__(self, lines):
        self.lines = lines
        self.position = 0
        self.values = {}
        self.templates = {}
        self.output = []

    def say(self, text):
        self.output.append(text)

    def error(self, number, message):
        self.say("line %d: %s" % (number, message))

    def read_block(self):
        """The lines up to "end", and whether it was found."""
        block = []
        while self.position < len(self.lines):
            number, line = self.lines[self.position]
            self.position += 1
            if line.strip(" ") == "end":
                return block, True
            block.append((number, line))
        return block, False

    def run(self):
        while self.position < len(self.lines):
            number, line = self.lines[self.position]
            self.position += 1
            words = split_words(line)
            command = words[0].text
            try:
                self.execute(number, line, command, words[1:])
            except CommandError as error:
                self.error(number, error.message)

    def execute(self, number, line, command, fields):
        if command == "data":
            self.data_command(number, fields)
        elif command == "template":
            self.template_command(number, fields)
        elif command == "set":
            self.set_command(line, fields)
        elif command == "drop":
            self.drop_command(fields)
        elif command == "print":
            self.print_command(line, fields)
        elif command == "render":
            self.render_command(number, line, fields)
        elif command == "show":
            self.show_command(fields)
        elif command == "calls":
            self.calls_command(fields)
        else:
            raise CommandError("unknown command " + command)

    def data_command(self, number, fields):
        block, ended = self.read_block()
        if len(fields) != 1:
            raise CommandError("wrong number of fields")
        name = fields[0].text
        if not is_name(name):
            raise CommandError("bad field " + name)
        if not ended:
            raise CommandError("data without end")
        record, count, open_parts, problem = read_data(block)
        if problem is not None:
            self.error(problem[0], problem[1])
        elif open_parts:
            raise CommandError("%d parts are open" % open_parts)
        else:
            self.values[name] = record
            self.say("data %s: %d values" % (name, count))

    def template_command(self, number, fields):
        block, ended = self.read_block()
        if not fields:
            raise CommandError("wrong number of fields")
        name = fields[0].text
        if not is_name(name):
            raise CommandError("bad field " + name)
        params = [Param(field.text) for field in fields[1:]]
        for param in params:
            if not is_name(param.name):
                raise CommandError("bad field " + param.source)
        if not ended:
            raise CommandError("template without end")
        check_params(params)
        reader = TemplateReader()
        for line_number, line in block:
            reader.read(line_number, line)
        reader.finish()
        if reader.errors:
            for line_number, message in reader.errors:
                self.error(line_number, message)
            return
        self.templates[name] = Template(name, params, reader.body)
        self.say("template %s: %d lines" % (name, len(block)))

    def set_command(self, line, fields):
        if len(fields) < 2:
            raise CommandError("wrong number of fields")
        parts = parse_path(fields[0].text)
        if parts is None:
            raise CommandError("bad field " + fields[0].text)
        value = to_value(line[fields[1].start:].rstrip(" "))
        holder = follow_path(self.values, parts, True)
        last = parts[-1]
        if isinstance(holder, list) and last > len(holder):
            holder.append(value)
        elif isinstance(holder, list):
            holder[last - 1] = value
        else:
            holder[last] = value

    def drop_command(self, fields):
        if len(fields) != 1:
            raise CommandError("wrong number of fields")
        parts = parse_path(fields[0].text)
        if parts is None:
            raise CommandError("bad field " + fields[0].text)
        holder = follow_path(self.values, parts, False)
        last = parts[-1]
        if isinstance(holder, list):
            del holder[last - 1]
        else:
            del holder[last]

    def print_command(self, line, fields):
        if not fields:
            raise CommandError("wrong number of fields")
        parser = Parser(line, fields[0].start, len(line))
        expr = parser.expression()
        parser.finish()
        self.say(show_value(expr.evaluate(Scope(self.values, {}))))

    def render_command(self, number, line, fields):
        if len(fields) == 0 or len(fields) == 2:
            raise CommandError("wrong number of fields")
        name = fields[0].text
        if not is_name(name):
            raise CommandError("bad field " + name)
        exprs = []
        if len(fields) > 1:
            if fields[1].text != "with":
                raise CommandError("bad field " + fields[1].text)
            parser = Parser(line, fields[2].start, len(line))
            exprs = parser.expression_list()
            parser.finish()
        template = self.templates.get(name)
        if template is None:
            raise CommandError("no template " + name)
        template.check_count(len(exprs))
        scope = Scope(self.values, {})
        args = [expr.evaluate(scope) for expr in exprs]
        lines = []
        try:
            Run(self.values, self.templates).call(template, args, lines)
        except Stopped as stopped:
            raise CommandError("stopped at line %d: %s" % (stopped.line, stopped.message))
        printed = [text.rstrip(" ") for text in lines if text.rstrip(" ")]
        if not printed:
            self.say("nothing to print")
        for text in printed:
            self.say(text)

    def template_field(self, fields):
        """The template named by the only field of a command."""
        if len(fields) != 1:
            raise CommandError("wrong number of fields")
        name = fields[0].text
        if not is_name(name):
            raise CommandError("bad field " + name)
        template = self.templates.get(name)
        if template is None:
            raise CommandError("no template " + name)
        return template

    def show_command(self, fields):
        template = self.template_field(fields)
        sources = [param.source for param in template.params]
        self.say(" ".join(["template", template.name] + sources))
        for statement in template.body:
            statement.show(1, self.output)
        self.say("end")

    def calls_command(self, fields):
        template = self.template_field(fields)
        called = [name if name in self.templates else name + " (not there)"
                  for name in sorted(template.called_names())]
        callers = [name for name, other in sorted(self.templates.items())
                   if template.name in other.called_names()]
        self.say("%s calls %s" % (template.name, ", ".join(called) or "nothing"))
        self.say("%s is called by %s" % (template.name, ", ".join(callers) or "nothing"))


def main():
    sys.setrecursionlimit(20000)
    lines = []
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        stripped = line.strip(" ")
        if stripped and not stripped.startswith("#"):
            lines.append((number, line))
    program = Program(lines)
    program.run()
    for text in program.output:
        print(text)


if __name__ == "__main__":
    main()
