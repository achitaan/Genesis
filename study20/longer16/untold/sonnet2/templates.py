#!/usr/bin/env python3
"""Keep data and text templates, and fill the templates with the data.

Values are None (nothing), int, str, list and dict (record).
Sections: errors, tokenizer, parser, formatter, evaluator, template
compiler, renderer, data blocks and the command interpreter.
"""
import re
import sys

LIMIT_NUMBER = 999999999999
LIMIT_TEXT = 10000
LIMIT_STEPS = 100000
LIMIT_DEPTH = 40

KEYWORDS = {"and", "or", "not", "in"}
NAME_RE = re.compile(r"[a-z][a-z0-9_]*\Z")
CANONICAL_RE = re.compile(r"(0|-?[1-9][0-9]{0,11})\Z")
TOKEN_RE = re.compile(
    r'(?P<word>[a-z][a-z0-9_]*)|(?P<number>[0-9]+)|(?P<text>"[^"]*")'
    r"|(?P<op>!=|<=|>=|[|=<>&+\-*/%()\[\],.])"
)
FILTERS = {
    "upper": 0, "lower": 0, "size": 0, "money": 0, "first": 0, "last": 0,
    "sort": 0, "min": 0, "max": 0, "sum": 0, "keys": 0, "pad": 1, "right": 1,
    "cut": 1, "join": 1, "split": 1, "by": 1, "pick": 1, "where": 2,
    "group": 1, "default": 1,
}
# Binding strength of the binary operators.
BINARY_LEVEL = {
    "or": 1, "and": 2,
    "=": 4, "!=": 4, "<": 4, "<=": 4, ">": 4, ">=": 4, "in": 4,
    "&": 5, "+": 6, "-": 6, "*": 7, "/": 7, "%": 7,
}
LEVEL_NOT, LEVEL_COMPARE, LEVEL_NEG, LEVEL_PRIMARY = 3, 4, 8, 9


class Error(Exception):
    """An error message without its line number."""


def is_name(word):
    return bool(NAME_RE.match(word)) and word not in KEYWORDS


def to_value(text):
    """A written text becomes a number if it is written canonically."""
    if CANONICAL_RE.match(text) and abs(int(text)) <= LIMIT_NUMBER:
        return int(text)
    return text


# ---------------------------------------------------------------- tokenizer

class Token:
    def __init__(self, kind, text, column):
        self.kind = kind
        self.text = text
        self.column = column


def tokenize(source, offset):
    """Cut source into tokens; offset is its 0-based position in the line."""
    tokens = []
    position = 0
    while position < len(source):
        if source[position] == " ":
            position += 1
            continue
        column = offset + position + 1
        match = TOKEN_RE.match(source, position)
        if not match:
            if source[position] == '"':
                raise Error("column %d: text without end" % column)
            raise Error("column %d: unexpected character %s"
                        % (column, source[position]))
        kind = match.lastgroup
        if kind == "number" and int(match.group()) > LIMIT_NUMBER:
            raise Error("column %d: number too large" % column)
        tokens.append(Token(kind, match.group(), column))
        position = match.end()
    end_column = offset + len(source.rstrip(" ")) + 1
    tokens.append(Token("end", "", end_column))
    return tokens


# ------------------------------------------------------------------- parser

class Parser:
    """Recursive descent parser. Expressions are tuples."""

    def __init__(self, source, offset):
        self.tokens = tokenize(source, offset)
        self.index = 0

    @property
    def token(self):
        return self.tokens[self.index]

    def fail(self):
        token = self.token
        what = "end" if token.kind == "end" else token.text
        raise Error("column %d: unexpected %s" % (token.column, what))

    def accept(self, *texts):
        token = self.token
        if token.kind in ("op", "word") and token.text in texts:
            self.index += 1
            return token.text
        return None

    def expect(self, text):
        if not self.accept(text):
            self.fail()

    def name(self):
        token = self.token
        if token.kind != "word" or token.text in KEYWORDS:
            self.fail()
        self.index += 1
        return token.text

    def end(self):
        if self.token.kind != "end":
            self.fail()

    def expression(self):
        node = self.binary_left(("or",), self.conjunction)
        while self.accept("|"):
            token = self.token
            if token.kind != "word" or token.text in KEYWORDS:
                self.fail()
            if token.text not in FILTERS:
                raise Error("column %d: unknown filter %s"
                            % (token.column, token.text))
            self.index += 1
            args = [self.primary() for _ in range(FILTERS[token.text])]
            node = ("filter", node, token.text, args)
        return node

    def expression_list(self):
        nodes = [self.expression()]
        while self.accept(","):
            nodes.append(self.expression())
        return nodes

    def binary_left(self, operators, operand):
        node = operand()
        while True:
            operator = self.accept(*operators)
            if not operator:
                return node
            node = ("binary", operator, node, operand())

    def conjunction(self):
        return self.binary_left(("and",), self.negation)

    def negation(self):
        if self.accept("not"):
            return ("not", self.negation())
        return self.comparison()

    def comparison(self):
        node = self.concatenation()
        operator = self.accept("=", "!=", "<", "<=", ">", ">=", "in")
        if operator:
            node = ("binary", operator, node, self.concatenation())
        return node

    def concatenation(self):
        return self.binary_left(("&",), self.additive)

    def additive(self):
        return self.binary_left(("+", "-"), self.multiplicative)

    def multiplicative(self):
        return self.binary_left(("*", "/", "%"), self.unary)

    def unary(self):
        if self.accept("-"):
            return ("negate", self.unary())
        return self.primary()

    def primary(self):
        token = self.token
        if token.kind == "number":
            self.index += 1
            node = ("literal", int(token.text))
        elif token.kind == "text":
            self.index += 1
            node = ("literal", token.text[1:-1])
        elif token.kind == "word" and token.text not in KEYWORDS:
            self.index += 1
            node = ("name", token.text)
        elif self.accept("("):
            node = self.expression()
            self.expect(")")
        else:
            self.fail()
        while True:
            if self.accept("."):
                node = ("attribute", node, self.name())
            elif self.accept("["):
                node = ("item", node, self.expression())
                self.expect("]")
            else:
                return node


# ---------------------------------------------------------------- formatter

def level_of(node):
    kind = node[0]
    if kind == "filter":
        return 0
    if kind == "binary":
        return BINARY_LEVEL[node[1]]
    if kind == "not":
        return LEVEL_NOT
    if kind == "negate":
        return LEVEL_NEG
    return LEVEL_PRIMARY


def format_expression(node, minimum=0):
    """Canonical form; parentheses if node binds weaker than minimum."""
    kind = node[0]
    level = level_of(node)
    if kind == "literal":
        value = node[1]
        text = '"%s"' % value if isinstance(value, str) else str(value)
    elif kind == "name":
        text = node[1]
    elif kind == "attribute":
        text = "%s.%s" % (format_expression(node[1], LEVEL_PRIMARY), node[2])
    elif kind == "item":
        text = "%s[%s]" % (format_expression(node[1], LEVEL_PRIMARY),
                           format_expression(node[2]))
    elif kind == "negate":
        text = "-" + format_expression(node[1], LEVEL_NEG)
    elif kind == "not":
        text = "not " + format_expression(node[1], LEVEL_NOT)
    elif kind == "binary":
        left_minimum = level + 1 if level == LEVEL_COMPARE else level
        text = "%s %s %s" % (format_expression(node[2], left_minimum), node[1],
                             format_expression(node[3], level + 1))
    else:
        parts = [format_expression(node[1]), "|", node[2]]
        parts += [format_expression(a, LEVEL_PRIMARY) for a in node[3]]
        text = " ".join(parts)
    return "(%s)" % text if level < minimum else text


# ---------------------------------------------------------------- evaluator

def kind_of(value):
    if value is None:
        return "nothing"
    return {int: "number", str: "text", list: "list", dict: "record"}[
        type(value)]


def wrong(operator, value):
    return Error("%s cannot take %s" % (operator, kind_of(value)))


def need(operator, value, *types):
    if type(value) not in types:
        raise wrong(operator, value)
    return value


def need_text(operator, value):
    return str(need(operator, value, str, int))


def checked_number(number):
    if abs(number) > LIMIT_NUMBER:
        raise Error("number too large")
    return number


def checked_text(text):
    if len(text) > LIMIT_TEXT:
        raise Error("text too long")
    return text


def truth(value):
    return value not in (None, 0, "", [], {})


def equal(left, right):
    if type(left) is not type(right):
        return False
    if isinstance(left, list):
        return len(left) == len(right) and all(map(equal, left, right))
    if isinstance(left, dict):
        return (left.keys() == right.keys()
                and all(equal(left[k], right[k]) for k in left))
    return left == right


def evaluate(node, lookup):
    """Calculate an expression; lookup gives the value of a name."""
    kind = node[0]
    if kind == "literal":
        return node[1]
    if kind == "name":
        return lookup(node[1])
    if kind == "attribute":
        base = evaluate(node[1], lookup)
        if base is None:
            return None
        return need(".", base, dict).get(node[2])
    if kind == "item":
        base = evaluate(node[1], lookup)
        return get_item(base, evaluate(node[2], lookup))
    if kind == "negate":
        return -need("-", evaluate(node[1], lookup), int)
    if kind == "not":
        return 0 if truth(evaluate(node[1], lookup)) else 1
    if kind == "binary":
        operator = node[1]
        left = evaluate(node[2], lookup)
        if operator == "or":
            return left if truth(left) else evaluate(node[3], lookup)
        if operator == "and":
            return evaluate(node[3], lookup) if truth(left) else left
        return operate(operator, left, evaluate(node[3], lookup))
    value = evaluate(node[1], lookup)
    args = [evaluate(a, lookup) for a in node[3]]
    return apply_filter(node[2], value, args)


def get_item(base, index):
    if base is None:
        return None
    need("[]", base, list, dict)
    if isinstance(base, dict):
        return base.get(need_text("[]", index))
    position = need("[]", index, int)
    return base[position - 1] if 1 <= position <= len(base) else None


def operate(operator, left, right):
    if operator == "=":
        return int(equal(left, right))
    if operator == "!=":
        return int(not equal(left, right))
    if operator in ("<", "<=", ">", ">="):
        need(operator, left, int, str)
        need(operator, right, type(left))
        result = {"<": left < right, "<=": left <= right,
                  ">": left > right, ">=": left >= right}[operator]
        return int(result)
    if operator == "in":
        need("in", right, list, dict, str, int)
        if isinstance(right, list):
            return int(any(equal(left, item) for item in right))
        needle = need_text("in", left)
        if isinstance(right, dict):
            return int(needle in right)
        return int(needle in str(right))
    if operator == "&":
        first = need_text("&", left)
        return checked_text(first + need_text("&", right))
    need(operator, left, int)
    need(operator, right, int)
    if operator == "+":
        return checked_number(left + right)
    if operator == "-":
        return checked_number(left - right)
    if operator == "*":
        return checked_number(left * right)
    if right == 0:
        raise Error("division by zero")
    return checked_number(left // right if operator == "/" else left % right)


def sort_key(value):
    return (0, value, "") if isinstance(value, int) else (1, 0, value)


def apply_filter(name, value, args):
    if name in ("upper", "lower"):
        text = need_text(name, value)
        return checked_text(text.upper() if name == "upper" else text.lower())
    if name == "size":
        need(name, value, str, int, list, dict)
        return len(str(value) if isinstance(value, int) else value)
    if name == "money":
        need(name, value, int)
        sign = "-" if value < 0 else ""
        return "%s%d.%02d" % (sign, abs(value) // 100, abs(value) % 100)
    if name in ("first", "last"):
        need(name, value, list)
        if not value:
            return None
        return value[0] if name == "first" else value[-1]
    if name in ("sort", "min", "max"):
        need(name, value, list)
        for item in value:
            need(name, item, int, str)
        ordered = sorted(value, key=sort_key)
        if name == "sort":
            return ordered
        if not ordered:
            return None
        return ordered[0] if name == "min" else ordered[-1]
    if name == "sum":
        need(name, value, list)
        for item in value:
            need(name, item, int)
        return checked_number(sum(value))
    if name == "keys":
        return list(need(name, value, dict))
    if name in ("pad", "right", "cut"):
        text = need_text(name, value)
        count = need(name, args[0], int)
        if name == "cut":
            return checked_text(text[:max(count, 0)])
        if count > LIMIT_TEXT:
            raise Error("text too long")
        padded = text.ljust(count) if name == "pad" else text.rjust(count)
        return checked_text(padded)
    if name == "join":
        need(name, value, list)
        separator = need_text(name, args[0])
        return checked_text(separator.join(
            [need_text(name, item) for item in value]))
    if name == "split":
        text = need_text(name, value)
        separator = need_text(name, args[0])
        pieces = text.split(separator) if separator else list(text)
        return [to_value(piece) for piece in pieces]
    if name == "default":
        return args[0] if value is None else value
    return apply_record_filter(name, value, args)


def apply_record_filter(name, value, args):
    """The filters by, pick, where and group on a list of records."""
    need(name, value, list)
    key = need_text(name, args[0])
    for record in value:
        need(name, record, dict)
    if name == "pick":
        return [record[key] for record in value if key in record]
    if name == "where":
        return [r for r in value if equal(r.get(key), args[1])]
    for record in value:
        need(name, record.get(key), int, str)
    if name == "by":
        return sorted(value, key=lambda record: sort_key(record[key]))
    groups = {}
    for record in value:
        found = record[key]
        group = groups.setdefault((type(found), found),
                                  {"key": found, "items": []})
        group["items"].append(record)
    return list(groups.values())


def format_value(value):
    if value is None:
        return "nothing"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return '"%s"' % value
    if isinstance(value, list):
        return "[%s]" % ", ".join(format_value(v) for v in value)
    return "{%s}" % ", ".join("%s: %s" % (k, format_value(v))
                              for k, v in value.items())


# -------------------------------------------------------- template compiler

class Statement:
    """One line of a template; blocks have a body and maybe an else part."""

    def __init__(self, word, number):
        self.word = word
        self.number = number
        self.expressions = []
        self.names = []
        self.template = None
        self.parts = []  # of text lines: str and expression tuples
        self.body = []
        self.other = None


def parse_text_line(text, offset, statement):
    """Split a text line into literal source pieces and insertions."""
    position = 0
    literal = ""
    while position < len(text):
        pair = text[position:position + 2]
        char = text[position]
        column = offset + position + 1
        if pair in ("{{", "}}"):
            literal += pair
            position += 2
        elif char == "{":
            close = text.find("}", position)
            if close < 0:
                raise Error("column %d: { without }" % column)
            parser = Parser(text[position + 1:close], offset + position + 1)
            node = parser.expression()
            parser.end()
            statement.parts += [literal, node]
            literal = ""
            position = close + 1
        elif char == "}":
            raise Error("column %d: } without {" % column)
        else:
            literal += char
            position += 1
    statement.parts.append(literal)


def parse_statement_rest(statement, parser):
    word = statement.word
    if word == "for":
        statement.names.append(parser.name())
        if parser.accept(","):
            statement.names.append(parser.name())
        parser.expect("in")
        statement.expressions = [parser.expression()]
    elif word in ("if", "prefix", "join"):
        statement.expressions = [parser.expression()]
    elif word == "let":
        statement.names.append(parser.name())
        parser.expect("=")
        statement.expressions = [parser.expression()]
    elif word == "call":
        statement.template = parser.name()
        if parser.accept("with"):
            statement.expressions = parser.expression_list()
    parser.end()


def compile_template(lines):
    """Compile (number, line) pairs. Return (statements, errors)."""
    root = []
    errors = []
    stack = []  # open block statements

    def current():
        if not stack:
            return root
        top = stack[-1]
        return top.body if top.other is None else top.other

    for number, line in lines:
        text = line.strip(" ")
        offset = len(line) - len(line.lstrip(" "))
        try:
            if not text.startswith("%"):
                statement = Statement("text", number)
                current().append(statement)
                parse_text_line(text, offset, statement)
                continue
            after = text[1:].lstrip(" ")
            word = after.split(" ")[0]
            rest_offset = offset + len(text) - len(after) + len(word)
            rest = after[len(word):]
            if not word:
                raise Error("empty statement")
            if word not in ("for", "if", "else", "end", "let", "call",
                            "prefix", "join"):
                raise Error("unknown statement " + word)
            statement = Statement(word, number)
            if word == "end":
                if not stack:
                    raise Error("end does not fit here")
                stack.pop()
            elif word == "else":
                if not (stack and stack[-1].word in ("for", "if")
                        and stack[-1].other is None):
                    raise Error("else does not fit here")
                stack[-1].other = []
            else:
                current().append(statement)
                if word in ("for", "if", "prefix", "join"):
                    stack.append(statement)
            parse_statement_rest(statement, Parser(rest, rest_offset))
        except Error as error:
            errors.append((number, str(error)))
    for statement in stack:
        errors.append((statement.number, "%s is not ended" % statement.word))
    return root, errors


def show_statements(statements, depth, output):
    indent = "  " * depth
    for statement in statements:
        word = statement.word
        if word == "text":
            pieces = [p if isinstance(p, str)
                      else "{%s}" % format_expression(p)
                      for p in statement.parts]
            output.append(indent + "".join(pieces))
            continue
        expressions = [format_expression(e) for e in statement.expressions]
        if word == "for":
            head = "for %s in %s" % (", ".join(statement.names),
                                     expressions[0])
        elif word == "let":
            head = "let %s = %s" % (statement.names[0], expressions[0])
        elif word == "call":
            head = "call " + statement.template
            if expressions:
                head += " with " + ", ".join(expressions)
        else:
            head = "%s %s" % (word, expressions[0])
        output.append("%s%% %s" % (indent, head))
        if word in ("for", "if", "prefix", "join"):
            show_statements(statement.body, depth + 1, output)
            if statement.other is not None:
                output.append(indent + "% else")
                show_statements(statement.other, depth + 1, output)
            output.append(indent + "% end")


# ----------------------------------------------------------------- renderer

class Stopped(Exception):
    def __init__(self, number, message):
        super().__init__(message)
        self.number = number
        self.message = message


class Template:
    def __init__(self, name, params, body):
        self.name = name
        self.params = params
        self.body = body


def find_template(templates, name, count):
    template = templates.get(name)
    if template is None:
        raise Error("no template " + name)
    if len(template.params) != count:
        raise Error("%s takes %d values" % (name, len(template.params)))
    return template


class Renderer:
    def __init__(self, templates, global_values):
        self.templates = templates
        self.global_values = global_values
        self.steps = 0
        self.depth = 0

    def render(self, template, values):
        output = []
        self.call(template, values, output)
        return output

    def call(self, template, values, output):
        variables = dict(zip(template.params, values))
        self.depth += 1
        self.run(template.body, variables, output)
        self.depth -= 1

    def run(self, statements, variables, output):
        for statement in statements:
            try:
                self.step(statement, variables, output)
            except Error as error:
                raise Stopped(statement.number, str(error))

    def step(self, statement, variables, output):
        self.steps += 1
        if self.steps > LIMIT_STEPS:
            raise Error("too many steps")

        def lookup(name):
            if name in variables:
                return variables[name]
            return self.global_values.get(name)

        def value_of(node):
            return evaluate(node, lookup)

        word = statement.word
        if word == "text":
            pieces = []
            for part in statement.parts:
                if isinstance(part, str):
                    pieces.append(part.replace("{{", "{").replace("}}", "}"))
                else:
                    pieces.append(need_text("insertion", value_of(part)))
            output.append(checked_text("".join(pieces)))
        elif word == "call":
            values = [value_of(e) for e in statement.expressions]
            template = find_template(self.templates, statement.template,
                                     len(values))
            if self.depth >= LIMIT_DEPTH:
                raise Error("calls nested too deep")
            self.call(template, values, output)
        else:
            value = value_of(statement.expressions[0])
            if word == "let":
                variables[statement.names[0]] = value
            elif word == "if":
                branch = statement.body if truth(value) else statement.other
                self.run(branch or [], variables, output)
            elif word == "for":
                self.loop(statement, value, variables, output)
            elif word == "prefix":
                prefix = need_text("prefix", value)
                lines = []
                self.run(statement.body, variables, lines)
                output.extend([checked_text(prefix + line) for line in lines])
            else:
                separator = need_text("join", value)
                lines = []
                self.run(statement.body, variables, lines)
                if lines:
                    output.append(checked_text(separator.join(lines)))

    def loop(self, statement, value, variables, output):
        need("for", value, list, dict)
        if isinstance(value, dict):
            pairs = list(value.items())
        else:
            pairs = list(enumerate(value, 1))
        if not pairs:
            self.run(statement.other or [], variables, output)
        for key, item in pairs:
            variables[statement.names[0]] = item
            if len(statement.names) > 1:
                variables[statement.names[1]] = key
            self.run(statement.body, variables, output)


# -------------------------------------------------------------- data blocks

class DataError(Exception):
    def __init__(self, number, message):
        super().__init__(message)
        self.number = number
        self.message = message


def read_data(lines, command_number):
    """Build the record of a data block; return (record, count of values)."""
    root = {}
    stack = [root]
    count = 0
    for number, line in lines:
        text = line.strip(" ")
        top = stack[-1]
        if isinstance(top, dict):
            if text == "}" and len(stack) > 1:
                stack.pop()
                continue
            key, colon, rest = text.partition(":")
            if not colon or not is_name(key):
                raise DataError(number, "bad line")
            if key in top:
                raise DataError(number, "%s is there twice" % key)
        else:
            if text == "]":
                stack.pop()
                continue
            if not text.startswith("-"):
                raise DataError(number, "bad line")
            rest = text[1:]
        rest = rest.lstrip(" ")
        if rest == "[":
            value = []
        elif rest == "{":
            value = {}
        else:
            value = to_value(rest)
            count += 1
        if isinstance(top, dict):
            top[key] = value
        else:
            top.append(value)
        if rest in ("[", "{"):
            stack.append(value)
    if len(stack) > 1:
        raise DataError(command_number, "%d parts are open" % (len(stack) - 1))
    return root, count


# ----------------------------------------------------------------- commands

def parse_path(field):
    name, *parts = field.split(".")
    if not is_name(name):
        raise Error("bad field " + field)
    result = [name]
    for part in parts:
        if is_name(part):
            result.append(part)
        elif re.match(r"[0-9]+\Z", part) and 1 <= int(part) <= 9999:
            result.append(int(part))
        else:
            raise Error("bad field " + field)
    return result


class Interpreter:
    BLOCKS = ("data", "template")

    def __init__(self):
        self.values = {}
        self.templates = {}
        self.output = []

    def error(self, number, message):
        self.output.append("line %d: %s" % (number, message))

    def run(self, source):
        lines = iter([
            (number, line) for number, line
            in enumerate(source.split("\n"), 1)
            if line.strip(" ") and not line.strip(" ").startswith("#")
        ])
        for number, line in lines:
            command = line.strip(" ").split(" ")[0]
            block, ended = [], True
            if command in self.BLOCKS:
                ended = False
                for entry in lines:
                    if entry[1].strip(" ") == "end":
                        ended = True
                        break
                    block.append(entry)
            try:
                self.execute(command, number, line, block, ended)
            except Error as error:
                self.error(number, str(error))

    def execute(self, command, number, line, block, ended):
        fields = line.split()[1:]
        offset = line.index(command) + len(command)
        rest = line[offset:]
        if command == "data":
            self.check_count(len(fields) == 1)
            self.check_names(fields)
            self.check_ended(command, ended)
            self.do_data(fields[0], number, block)
        elif command == "template":
            self.check_count(len(fields) >= 1)
            self.check_names(fields)
            self.check_ended(command, ended)
            self.do_template(fields[0], fields[1:], block)
        elif command == "set":
            self.check_count(len(fields) >= 2)
            path = parse_path(fields[0])
            text = rest.lstrip(" ")[len(fields[0]):].strip(" ")
            self.do_set(path, to_value(text))
        elif command == "drop":
            self.check_count(len(fields) == 1)
            self.do_drop(parse_path(fields[0]))
        elif command == "print":
            self.check_count(len(fields) >= 1)
            parser = Parser(rest, offset)
            node = parser.expression()
            parser.end()
            value = evaluate(node, self.values.get)
            self.output.append(format_value(value))
        elif command == "render":
            self.do_render(number, line, fields)
        elif command == "show":
            self.check_count(len(fields) == 1)
            self.check_names(fields)
            self.do_show(fields[0])
        else:
            raise Error("unknown command " + command)

    @staticmethod
    def check_count(right):
        if not right:
            raise Error("wrong number of fields")

    @staticmethod
    def check_names(fields):
        for field in fields:
            if not is_name(field):
                raise Error("bad field " + field)

    @staticmethod
    def check_ended(command, ended):
        if not ended:
            raise Error(command + " without end")

    def do_data(self, name, number, block):
        try:
            record, count = read_data(block, number)
        except DataError as error:
            self.error(error.number, error.message)
            return
        self.values[name] = record
        self.output.append("data %s: %d values" % (name, count))

    def do_template(self, name, params, block):
        for index, param in enumerate(params):
            if param in params[:index]:
                raise Error("%s is there twice" % param)
        body, errors = compile_template(block)
        for number, message in errors:
            self.error(number, message)
        if not errors:
            self.templates[name] = Template(name, params, body)
            self.output.append("template %s: %d lines" % (name, len(block)))

    def find_parent(self, path):
        """Walk a path up to the container of its last part."""
        if path[0] not in self.values:
            raise Error("no value " + path[0])
        value = self.values[path[0]]
        for index in range(1, len(path) - 1):
            value = self.child(value, path, index)
        if len(path) > 1 and not isinstance(value, (list, dict)):
            prefix = ".".join(map(str, path[:-1]))
            raise Error(prefix + " has no parts")
        return value

    @staticmethod
    def child(value, path, index):
        part = path[index]
        prefix = ".".join(map(str, path[:index]))
        if not isinstance(value, (list, dict)):
            raise Error(prefix + " has no parts")
        if isinstance(value, list):
            if isinstance(part, int) and part <= len(value):
                return value[part - 1]
        elif part in value:
            return value[part]
        raise Error("%s has no part %s" % (prefix, part))

    def do_set(self, path, new):
        if len(path) == 1:
            self.values[path[0]] = new
            return
        parent = self.find_parent(path)
        part = path[-1]
        if isinstance(parent, dict) and isinstance(part, str):
            parent[part] = new
        elif (isinstance(parent, list) and isinstance(part, int)
                and part <= len(parent) + 1):
            parent[part - 1:part] = [new]
        else:
            raise Error("%s has no part %s"
                        % (".".join(map(str, path[:-1])), part))

    def do_drop(self, path):
        if len(path) == 1:
            if self.values.pop(path[0], None) is None:
                raise Error("no value " + path[0])
            return
        parent = self.find_parent(path)
        self.child(parent, path, len(path) - 1)
        part = path[-1]
        del parent[part - 1 if isinstance(parent, list) else part]

    def do_render(self, number, line, fields):
        self.check_count(len(fields) == 1 or len(fields) >= 3)
        self.check_names(fields[:1])
        expressions = []
        if len(fields) > 1:
            if fields[1] != "with":
                raise Error("bad field " + fields[1])
            match = re.match(r" *render +[^ ]+ +with", line)
            parser = Parser(line[match.end():], match.end())
            expressions = parser.expression_list()
            parser.end()
        template = find_template(self.templates, fields[0], len(expressions))
        values = [evaluate(e, self.values.get) for e in expressions]
        renderer = Renderer(self.templates, self.values)
        try:
            lines = renderer.render(template, values)
        except Stopped as stop:
            raise Error("stopped at line %d: %s" % (stop.number, stop.message))
        lines = [text.rstrip(" ") for text in lines]
        lines = [text for text in lines if text]
        self.output.extend(lines or ["nothing to print"])

    def do_show(self, name):
        template = self.templates.get(name)
        if template is None:
            raise Error("no template " + name)
        self.output.append(" ".join(["template", name] + template.params))
        show_statements(template.body, 1, self.output)
        self.output.append("end")


def main():
    sys.setrecursionlimit(20000)
    interpreter = Interpreter()
    interpreter.run(sys.stdin.read())
    for line in interpreter.output:
        print(line.rstrip(" "))


if __name__ == "__main__":
    main()
