#!/usr/bin/env python3
"""Mail merge: fill a small template language with records and print one letter each.

Input is a template, a line '---DATA---', then records as 'field: value' lines
separated by blank lines.  Tags: {{name|filter:arg}}, {% if %}, {% else %},
{% for x in list %} and {% end %}.
"""
import re
import sys
import textwrap
from abc import ABC, abstractmethod
from collections import ChainMap

TOKEN = re.compile(r"(\{\{.*?\}\}|\{%.*?%\})")


class TemplateError(Exception):
    pass


class MissingField(TemplateError):
    pass


FILTERS = {}
HONORIFICS = {"Mr", "Mrs", "Ms", "Mx", "Dr", "Prof"}


def template_filter(function):
    FILTERS[function.__name__.removesuffix("_")] = function
    return function


@template_filter
def upper(value):
    return str(value).upper()


@template_filter
def title(value):
    return " ".join(w[:1].upper() + w[1:] for w in str(value).split())


@template_filter
def first(value):
    words = str(value).split()
    if len(words) > 1 and words[0].rstrip(".") in HONORIFICS:
        return f"{words[0]} {words[-1]}"
    return words[0] if words else ""


@template_filter
def money(value, symbol="$"):
    try:
        number = float(value)
    except ValueError:
        raise TemplateError(f"'{value}' is not an amount") from None
    sign = "-" if number < 0 else ""
    return f"{sign}{symbol}{abs(number):,.2f}"


@template_filter
def default(value, fallback=""):
    return value or fallback


@template_filter
def join(value, separator=", "):
    if not isinstance(value, list):
        return value
    if len(value) > 1 and separator == "and":
        return ", ".join(value[:-1]) + " and " + value[-1]
    return separator.join(value)


@template_filter
def count(value):
    return len(value) if isinstance(value, list) else int(bool(value))


class Node(ABC):
    @abstractmethod
    def render(self, context, out):
        ...


class Text(Node):
    def __init__(self, text):
        self.text = text

    def render(self, context, out):
        out.append(self.text)


class Value(Node):
    def __init__(self, source):
        name, *steps = source.split("|")
        self.name = name.strip()
        if not self.name:
            raise TemplateError("empty {{ }} tag")
        self.steps = []
        for step in steps:
            label, _, argument = step.strip().partition(":")
            if label not in FILTERS:
                raise TemplateError(f"unknown filter '{label}'")
            self.steps.append((FILTERS[label], [argument.strip('"')] if argument else []))

    def render(self, context, out):
        value = context.get(self.name, "")
        if self.name not in context and not any(f is default for f, _ in self.steps):
            raise MissingField(f"no value for '{self.name}'")
        for function, args in self.steps:
            value = function(value, *args)
        if isinstance(value, list):
            value = ", ".join(value)
        out.append(str(value))


class Block(Node):
    def __init__(self):
        self.body = []
        self.other = []

    @staticmethod
    def render_all(nodes, context, out):
        for node in nodes:
            node.render(context, out)

    def render(self, context, out):
        self.render_all(self.body, context, out)


class If(Block):
    PATTERN = re.compile(r"^(not\s+)?(\w+)(?:\s*(==|!=|>|<)\s*(.+))?$")

    def __init__(self, condition):
        super().__init__()
        match = self.PATTERN.match(condition)
        if not match:
            raise TemplateError(f"bad condition '{condition}'")
        self.negate, self.name, self.operator, self.operand = match.groups()

    def test(self, context):
        value = context.get(self.name, "")
        if self.operator is None:
            return bool(value) and value != "no"
        wanted = self.operand.strip().strip('"')
        if self.operator in ("==", "!="):
            return (value == wanted) == (self.operator == "==")
        try:
            left, right = float(value or 0), float(wanted)
        except ValueError:
            raise TemplateError(f"cannot compare '{value}' with '{wanted}'") from None
        return left > right if self.operator == ">" else left < right

    def render(self, context, out):
        chosen = self.body if self.test(context) != bool(self.negate) else self.other
        self.render_all(chosen, context, out)


class For(Block):
    def __init__(self, variable, source):
        super().__init__()
        self.variable = variable
        self.source = source

    def render(self, context, out):
        items = context.get(self.source, [])
        if not isinstance(items, list):
            items = [items] if items else []
        if not items:
            self.render_all(self.other, context, out)
        for index, item in enumerate(items, 1):
            self.render_all(self.body, context.new_child({self.variable: item, "index": index}), out)


def compile_template(source):
    """Turn template text into a tree using an explicit stack of open blocks."""
    # A block tag alone on its line should not leave an empty line behind.
    source = re.sub(r"(?m)^[ \t]*(\{%.*?%\})[ \t]*\n", r"\1", source)
    root = Block()
    stack = [(root, root.body)]
    for piece in TOKEN.split(source):
        block, target = stack[-1]
        if piece.startswith("{{"):
            target.append(Value(piece[2:-2]))
        elif piece.startswith("{%"):
            words = piece[2:-2].split()
            match words:
                case ["if", *condition] if condition:
                    node = If(" ".join(condition))
                    target.append(node)
                    stack.append((node, node.body))
                case ["for", variable, "in", name]:
                    node = For(variable, name)
                    target.append(node)
                    stack.append((node, node.body))
                case ["else"] if block is not root and target is block.body:
                    stack[-1] = (block, block.other)
                case ["end"] if block is not root:
                    stack.pop()
                case _:
                    raise TemplateError(f"unexpected tag {piece}")
        elif piece:
            if "{{" in piece or "{%" in piece:
                raise TemplateError("unclosed tag")
            target.append(Text(piece))
    if len(stack) > 1:
        raise TemplateError("missing {% end %}")
    return root


def parse_records(text):
    record, bad = {}, []
    for line in text.splitlines() + [""]:
        if not line.strip():
            if record or bad:
                yield record, bad
                record, bad = {}, []
            continue
        key, colon, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if not colon or not key.isidentifier():
            bad.append(line.strip())
        elif key.endswith("s") and ";" in value:
            record[key] = [v.strip() for v in value.split(";") if v.strip()]
        elif key in record:
            previous = record[key]
            record[key] = (previous if isinstance(previous, list) else [previous]) + [value]
        else:
            record[key] = value


def reflow(text, width=60):
    """Wrap long paragraphs while keeping short lines, lists and blank lines."""
    result = []
    for line in text.split("\n"):
        if len(line) <= width:
            result.append(line.rstrip())
        else:
            indent = "  " if line.lstrip().startswith(("-", "*")) else ""
            result.extend(textwrap.wrap(line, width, subsequent_indent=indent))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(result)).strip("\n")


def main():
    template_text, marker, data = sys.stdin.read().partition("\n---DATA---\n")
    if not marker:
        sys.exit("error: no ---DATA--- line")
    try:
        template = compile_template(template_text)
    except TemplateError as error:
        sys.exit(f"template error: {error}")
    defaults = {}
    printed, skipped = 0, []
    for number, (record, bad) in enumerate(parse_records(data), 1):
        if record.get("kind") == "defaults":
            defaults.update(record)
            del defaults["kind"]
            continue
        who = record.get("name", f"record {number}")
        out = []
        try:
            template.render(ChainMap(record, defaults), out)
        except TemplateError as error:
            skipped.append(f"{who}: {error}")
            continue
        if printed:
            print("\n" + "~" * 60 + "\n")
        print(reflow("".join(out)))
        for line in bad:
            print(f"[warning: unreadable data line '{line}']")
        printed += 1
    print(f"\n{printed} letter(s) written, {len(skipped)} skipped")
    for reason in skipped:
        print(" -", reason)


if __name__ == "__main__":
    main()
