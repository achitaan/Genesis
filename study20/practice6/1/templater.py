"""Render text templates against JSON data.

Standard input is divided by lines of the form "=== NAME". The section called
"data" holds a JSON object; every other section is a template, and those whose
names do not start with "_" are rendered in turn.

    {{ expression | filter(args) }}       {# comment #}
    {% if e %} {% elif e %} {% else %} {% endif %}
    {% for x in e %} {% else %} {% endfor %}      (with loop.index, .first, .last)
    {% set x = e %}   {% include "name" %}
    {% extends "name" %}   {% block name %} {% endblock %}

A "-" inside a tag, as in {%- or -%}, trims the white space on that side.
Expressions use Python syntax, limited to a safe subset.
"""
import ast
import json
import operator
import re
import sys
from collections import ChainMap

TAG = re.compile(r"(\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\})", re.DOTALL)
SECTION = re.compile(r"^=== *(\w+) *$", re.MULTILINE)
MAX_DEPTH = 20

OPERATORS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
    ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
    ast.Gt: operator.gt, ast.GtE: operator.ge, ast.USub: operator.neg, ast.Not: operator.not_,
    ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b,
}


class TemplateError(Exception):
    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


class Undefined:
    """What a missing name evaluates to: empty, false and harmless."""

    def __bool__(self):
        return False

    def __iter__(self):
        return iter(())

    def __str__(self):
        return ""


UNDEFINED = Undefined()


# Filters -------------------------------------------------------------------

def money(value, symbol="$"):
    return f"{'-' if value < 0 else ''}{symbol}{abs(value):,.2f}"


def wrap(text, width=40):
    lines = [""]
    for word in str(text).split():
        if lines[-1] and len(lines[-1]) + 1 + len(word) > width:
            lines.append(word)
        else:
            lines[-1] = f"{lines[-1]} {word}".lstrip()
    return "\n".join(lines)


def plural(count, one="", many="s"):
    return one if count == 1 else many


FILTERS = {
    "upper": lambda v: str(v).upper(),
    "title": lambda v: str(v).title(),
    "length": len,
    "sum": lambda v, key=None: sum(item[key] if key else item for item in v),
    "sort": lambda v, key=None: sorted(v, key=(lambda item: item[key]) if key else None),
    "join": lambda v, glue=", ": glue.join(map(to_text, v)),
    "default": lambda v, other="": other if v is UNDEFINED or v is None else v,
    "left": lambda v, width: to_text(v).ljust(width),
    "right": lambda v, width: to_text(v).rjust(width),
    "escape": lambda v: to_text(v).translate(
        {ord("&"): "&amp;", ord("<"): "&lt;", ord(">"): "&gt;", ord('"'): "&quot;"}),
    "json": lambda v: json.dumps(v, sort_keys=True),
    "items": lambda v: list(v.items()),
    "money": money,
    "wrap": wrap,
    "plural": plural,
}


def to_text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


# Expressions ---------------------------------------------------------------

class Expression:
    """An expression checked and evaluated by walking Python's own syntax tree."""

    def __init__(self, source, line):
        self.source, self.line = source.strip(), line
        if not self.source:
            raise TemplateError("empty expression", line)
        try:
            self.tree = ast.parse(self.source, mode="eval").body
        except SyntaxError:
            raise TemplateError(f"cannot parse expression '{self.source}'", line) from None

    def __call__(self, scope):
        try:
            return self.visit(self.tree, scope)
        except TemplateError as error:
            raise TemplateError(str(error), self.line) from None
        except (TypeError, ValueError, ArithmeticError, LookupError, AttributeError) as error:
            raise TemplateError(f"'{self.source}': {error}", self.line) from None

    def visit(self, node, scope):
        def go(child):
            return self.visit(child, scope)

        match node:
            case ast.Constant(value=value):
                return value
            case ast.Name(id=name):
                return scope.get(name, UNDEFINED)
            case ast.Attribute(value=base, attr=name):
                box = go(base)
                return box.get(name, UNDEFINED) if isinstance(box, dict) else UNDEFINED
            case ast.Subscript(value=base, slice=ast.Slice(lower=low, upper=high, step=None)):
                return go(base)[go(low) if low else None:go(high) if high else None]
            case ast.Subscript(value=base, slice=index):
                return go(base)[go(index)]
            case ast.List(elts=items) | ast.Tuple(elts=items):
                return [go(item) for item in items]
            case ast.BinOp(left=left, op=ast.BitOr(), right=right):
                return self.filter(go(left), right, scope)
            case ast.BinOp(left=left, op=op, right=right) if type(op) in OPERATORS:
                return OPERATORS[type(op)](go(left), go(right))
            case ast.UnaryOp(op=op, operand=operand) if type(op) in OPERATORS:
                return OPERATORS[type(op)](go(operand))
            case ast.BoolOp(op=op, values=values):
                for value in map(go, values):
                    if bool(value) == isinstance(op, ast.Or):
                        break
                return value
            case ast.IfExp(test=test, body=body, orelse=orelse):
                return go(body) if go(test) else go(orelse)
            case ast.Compare(left=left, ops=ops, comparators=others) if all(
                    type(op) in OPERATORS for op in ops):
                values = [go(left), *map(go, others)]
                return all(OPERATORS[type(op)](a, b)
                           for op, a, b in zip(ops, values, values[1:]))
        raise TemplateError(f"'{ast.unparse(node)}' is not allowed in an expression")

    def filter(self, value, node, scope):
        arguments = []
        if isinstance(node, ast.Call) and not node.keywords:
            arguments = [self.visit(argument, scope) for argument in node.args]
            node = node.func
        if not isinstance(node, ast.Name) or node.id not in FILTERS:
            raise TemplateError(f"unknown filter '{ast.unparse(node)}'")
        return FILTERS[node.id](value, *arguments)


# Template nodes: functions taking (scope, context) and yielding text ---------

def text_node(text):
    return lambda scope, context: iter([text])


def output_node(expression):
    return lambda scope, context: iter([to_text(expression(scope))])


def render_all(nodes, scope, context):
    for node in nodes:
        yield from node(scope, context)


def if_node(branches):
    def render(scope, context):
        for condition, body in branches:
            if condition is None or condition(scope):
                yield from render_all(body, scope, context)
                return
    return render


def for_node(names, source, body, otherwise):
    def render(scope, context):
        items = list(source(scope))
        for index, item in enumerate(items):
            loop = {"index": index + 1, "first": index == 0, "last": index == len(items) - 1}
            values = [item] if len(names) == 1 else list(item)
            if len(values) != len(names):
                raise TemplateError(f"cannot unpack {len(values)} values into {', '.join(names)}",
                                    source.line)
            inner = scope.new_child({"loop": loop, **dict(zip(names, values))})
            yield from render_all(body, inner, context)
        if not items:
            yield from render_all(otherwise, scope, context)
    return render


def set_node(name, expression):
    def render(scope, context):
        scope[name] = expression(scope)
        return iter(())
    return render


def include_node(name, line):
    def render(scope, context):
        if context["depth"] >= MAX_DEPTH:
            raise TemplateError(f"includes nested too deeply at '{name}'", line)
        template = context["library"].get(name, line)
        yield from template.stream(scope.new_child(), context | {"depth": context["depth"] + 1})
    return render


def block_node(name, body):
    def render(scope, context):
        return render_all(context["blocks"].get(name, body), scope, context)
    return render


# Parsing -------------------------------------------------------------------

class Template:
    def __init__(self, source):
        self.parent = None
        self.blocks = {}
        self.tokens = list(self.split(source))[::-1]
        self.body, _ = self.parse_until()

    @staticmethod
    def split(source):
        """Yield (kind, content, line), with white space control applied."""
        line, trim = 1, False
        pieces = TAG.split(source)
        for i, piece in enumerate(pieces):
            if i % 2 == 0:
                text = piece.lstrip() if trim else piece
                if i + 1 < len(pieces) and pieces[i + 1][2] == "-":
                    text = text.rstrip()
                elif i + 1 < len(pieces) and pieces[i + 1][1] in "%#":
                    text = re.sub(r"(^|\n)[ \t]+\Z", r"\1", text)
                if stray := re.search(r"\{\{|\{%", text):
                    raise TemplateError("tag is never closed",
                                        line + piece.count("\n", 0, piece.find(stray[0])))
                yield "text", text, line
            else:
                yield piece[1], piece[2:-2].strip("-").strip(), line
                trim = piece[-3] == "-"
                # A statement alone on its line does not leave the line behind.
                if piece[1] != "{" and not trim and pieces[i + 1].startswith("\n"):
                    pieces[i + 1] = pieces[i + 1][1:]
                    line += 1
            line += piece.count("\n")

    def parse_until(self, *stops, opened=None):
        nodes = []
        while self.tokens:
            kind, content, line = self.tokens.pop()
            if kind == "text":
                nodes.append(text_node(content))
            elif kind == "{":
                nodes.append(output_node(Expression(content, line)))
            elif kind == "%":
                word, _, rest = content.partition(" ")
                if word in stops:
                    return nodes, (word, rest, line)
                parse = getattr(self, "tag_" + word, None)
                if parse is None:
                    raise TemplateError(f"unexpected tag '{word}'", line)
                nodes.append(parse(rest.strip(), line))
        if opened:
            raise TemplateError(f"missing '{stops[-1]}'", opened)
        return nodes, None

    def tag_if(self, rest, line):
        branches, condition, word = [], Expression(rest, line), "if"
        while word != "endif":
            stops = ("endif",) if word == "else" else ("elif", "else", "endif")
            body, (word, rest, stop_line) = self.parse_until(*stops, opened=line)
            branches.append((condition, body))
            condition = Expression(rest, stop_line) if word == "elif" else None
        return if_node(branches)

    def tag_for(self, rest, line):
        match = re.fullmatch(r"(\w+(?:\s*,\s*\w+)*)\s+in\s+(.+)", rest, re.DOTALL)
        if not match:
            raise TemplateError(f"bad loop '{rest}'", line)
        body, (word, *_) = self.parse_until("else", "endfor", opened=line)
        otherwise = self.parse_until("endfor", opened=line)[0] if word == "else" else []
        return for_node(re.split(r"\s*,\s*", match[1]), Expression(match[2], line), body, otherwise)

    def tag_set(self, rest, line):
        name, equals, value = rest.partition("=")
        if not equals or not name.strip().isidentifier():
            raise TemplateError(f"bad assignment '{rest}'", line)
        return set_node(name.strip(), Expression(value, line))

    def tag_include(self, rest, line):
        return include_node(rest.strip("\"'"), line)

    def tag_extends(self, rest, line):
        self.parent = rest.strip("\"'"), line
        return text_node("")

    def tag_block(self, rest, line):
        body, _ = self.parse_until("endblock", opened=line)
        self.blocks[rest] = body
        return block_node(rest, body)

    def stream(self, scope, context):
        template, blocks, seen = self, {}, []
        while True:
            blocks = template.blocks | blocks
            if template.parent is None:
                break
            seen.append(template)
            template = context["library"].get(*template.parent)
            if template in seen:
                raise TemplateError("templates extend each other in a circle")
        return render_all(template.body, scope, context | {"blocks": blocks})


class Library:
    def __init__(self, sources):
        self.sources = sources
        self.cache = {}

    def get(self, name, line=None):
        if name not in self.sources:
            raise TemplateError(f"no template called '{name}'", line)
        if name not in self.cache:
            try:
                self.cache[name] = Template(self.sources[name])
            except TemplateError as error:
                raise TemplateError(f"in '{name}': {error}", error.line) from None
        return self.cache[name]


def main():
    _, *parts = SECTION.split(sys.stdin.read())
    sections = {name: body.removeprefix("\n") for name, body in zip(parts[::2], parts[1::2])}
    try:
        data = json.loads(sections.pop("data", "{}"))
        if not isinstance(data, dict):
            raise ValueError("top level must be an object")
    except ValueError as error:
        print(f"bad data section: {error}")
        return
    library = Library(sections)
    for name in sections:
        if name.startswith("_"):
            continue
        print(f"--- {name}")
        try:
            context = {"library": library, "blocks": {}, "depth": 0}
            print("".join(library.get(name).stream(ChainMap({}, data), context)).rstrip("\n"))
        except TemplateError as error:
            where = f" (line {error.line})" if error.line else ""
            print(f"error: {error}{where}")


if __name__ == "__main__":
    main()
