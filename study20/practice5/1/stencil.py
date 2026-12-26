"""A text template engine driven by a script on standard input.

    set NAME JSON            define a variable
    template NAME            start a template; its text runs up to "endtemplate"
    render NAME              print a template filled in with the variables

Template text may contain
    {{ path.to.value | filter:arg | ... }}
    {% if [not] path %} {% elif [not] path %} {% else %} {% endif %}
    {% for item in path %} ... {% endfor %}      (also sets loop.index, loop.last)
    {% include NAME %}
    {# comment #}
A line holding nothing but a {% tag %} or comment leaves no blank line behind.
"""

import json
import re
import sys
from abc import ABC, abstractmethod
from collections import ChainMap
from collections.abc import Callable, Iterator

MAX_INCLUDE_DEPTH = 8
PIECES = re.compile(r"(\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\})")
LONE_TAG = re.compile(
    r"^[ \t]*(\{%(?:(?!%\})[^\n])*%\}|\{#(?:(?!#\})[^\n])*#\})[ \t]*\n",
    re.MULTILINE,
)
PATH = re.compile(r"\w+(\.\w+)*")


class TemplateError(Exception):
    def __init__(self, message: str, line: int | None = None):
        super().__init__(message)
        self.line = line


# Filters: each takes the value and an optional text argument.

FILTERS: dict[str, tuple[Callable, bool]] = {}


def text_filter(name: str, needs_argument: bool = False):
    def register(function: Callable) -> Callable:
        FILTERS[name] = (function, needs_argument)
        return function
    return register


@text_filter("upper")
def upper(value):
    return to_text(value).upper()


@text_filter("title")
def title(value):
    return to_text(value).title()


@text_filter("length")
def length(value):
    if not isinstance(value, (str, list, dict)):
        raise TemplateError(f"length: {to_text(value)} has no length")
    return len(value)


@text_filter("join", needs_argument=True)
def join(value, separator):
    if not isinstance(value, list):
        raise TemplateError("join: the value is not a list")
    return separator.join(map(to_text, value))


@text_filter("default", needs_argument=True)
def default(value, fallback):
    return fallback if value is None or value == "" else value


@text_filter("fixed", needs_argument=True)
def fixed(value, digits):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TemplateError(f"fixed: '{to_text(value)}' is not a number")
    if not re.fullmatch(r"\d", digits):
        raise TemplateError("fixed: the argument must be a single digit")
    return f"{value:.{digits}f}"


@text_filter("pad", needs_argument=True)
def pad(value, width):
    """Pad to a width: on the right, or on the left when it is negative."""
    if not re.fullmatch(r"-?\d{1,3}", width):
        raise TemplateError("pad: the argument must be a width")
    size = int(width)
    return to_text(value).rjust(-size) if size < 0 else to_text(value).ljust(size)


def to_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (bool, list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


# Template nodes

class Context:
    def __init__(self, values: ChainMap, library: dict[str, "Block"], depth: int = 0):
        self.values = values
        self.library = library
        self.depth = depth

    def lookup(self, path: str, line: int):
        value = self.values
        for part in path.split("."):
            if isinstance(value, (dict, ChainMap)) and part in value:
                value = value[part]
            elif isinstance(value, list) and part.isdecimal() and int(part) < len(value):
                value = value[int(part)]
            else:
                raise TemplateError(f"'{path}' is not defined", line)
        return value

    def scoped(self, **names) -> "Context":
        return Context(self.values.new_child(names), self.library, self.depth)

    def included(self, name: str, line: int) -> tuple["Block", "Context"]:
        if name not in self.library:
            raise TemplateError(f"no template named '{name}'", line)
        if self.depth >= MAX_INCLUDE_DEPTH:
            raise TemplateError("includes are nested too deeply", line)
        return self.library[name], Context(self.values, self.library, self.depth + 1)


class Node(ABC):
    @abstractmethod
    def render(self, context: Context) -> Iterator[str]: ...


class Text(Node):
    def __init__(self, text: str):
        self.text = text

    def render(self, context):
        yield self.text


class Output(Node):
    def __init__(self, source: str, line: int):
        self.line = line
        path, *filters = (part.strip() for part in source.split("|"))
        self.path = checked_path(path, line)
        self.filters = [self._parse_filter(text) for text in filters]

    def _parse_filter(self, source: str) -> Callable:
        name, colon, argument = source.partition(":")
        if name not in FILTERS:
            raise TemplateError(f"unknown filter '{name}'", self.line)
        function, needs_argument = FILTERS[name]
        if needs_argument != bool(colon):
            verb = "needs" if needs_argument else "does not take"
            raise TemplateError(f"filter '{name}' {verb} an argument", self.line)
        if not needs_argument:
            return function
        text = argument.strip()
        if len(text) >= 2 and text[0] == text[-1] == '"':
            text = text[1:-1]
        return lambda value: function(value, text)

    def render(self, context):
        value = context.lookup(self.path, self.line)
        try:
            for apply_filter in self.filters:
                value = apply_filter(value)
        except TemplateError as error:
            raise TemplateError(str(error), self.line) from None
        yield to_text(value)


class Block(Node):
    def __init__(self):
        self.children: list[Node] = []

    def render(self, context):
        for child in self.children:
            yield from child.render(context)


class If(Node):
    def __init__(self):
        self.branches: list[tuple[str | None, bool, int, Block]] = []

    def add_branch(self, condition: str | None, line: int) -> Block:
        """Add a branch; the condition is None for "else"."""
        if self.branches and self.branches[-1][0] is None:
            raise TemplateError("nothing can follow 'else' but 'endif'", line)
        negated = False
        if condition is not None:
            if condition.startswith("not "):
                negated, condition = True, condition[4:].strip()
            checked_path(condition, line)
        body = Block()
        self.branches.append((condition, negated, line, body))
        return body

    def render(self, context):
        for condition, negated, line, body in self.branches:
            if condition is None or bool(context.lookup(condition, line)) != negated:
                yield from body.render(context)
                return


class For(Node):
    def __init__(self, name: str, path: str, line: int):
        self.name = name
        self.path = path
        self.line = line
        self.body = Block()

    def render(self, context):
        items = context.lookup(self.path, self.line)
        if isinstance(items, dict):
            items = [{"key": key, "value": value} for key, value in items.items()]
        if not isinstance(items, list):
            raise TemplateError(f"cannot loop over '{self.path}'", self.line)
        for index, item in enumerate(items, start=1):
            loop = {"index": index, "last": index == len(items)}
            yield from self.body.render(context.scoped(**{self.name: item, "loop": loop}))


class Include(Node):
    def __init__(self, name: str, line: int):
        self.name = name
        self.line = line

    def render(self, context):
        body, inner = context.included(self.name, self.line)
        yield from body.render(inner)


# Compiling template text into nodes

def checked_path(path: str, line: int) -> str:
    if not PATH.fullmatch(path):
        raise TemplateError(f"'{path}' is not a variable path", line)
    return path


def compile_template(text: str, first_line: int) -> Block:
    root = Block()
    # Each open tag: its node, the block now being filled, the line it began on.
    stack: list[tuple[Node, Block, int]] = [(root, root, first_line)]
    line = first_line
    for piece in PIECES.split(drop_lone_newlines(text)):
        body = stack[-1][1].children
        if piece.startswith("{{"):
            body.append(Output(piece[2:-2].strip(), line))
        elif piece.startswith("{%"):
            compile_tag(piece[2:-2].strip(), line, stack)
        elif not piece.startswith("{#") and piece:
            body.append(Text(piece.replace("\0", "")))
        # A NUL marks a removed newline, so that line numbers stay right.
        line += piece.count("\n") + piece.count("\0")
    if len(stack) > 1:
        node, _, opened = stack[-1]
        raise TemplateError(f"'{type(node).__name__.lower()}' is never closed", opened)
    return root


def drop_lone_newlines(text: str) -> str:
    return LONE_TAG.sub("\\1\0", text)


def compile_tag(tag: str, line: int, stack: list[tuple[Node, Block, int]]) -> None:
    word, _, rest = tag.partition(" ")
    rest = rest.strip()
    node, block, opened = stack[-1]
    if word == "if":
        branch = If()
        block.children.append(branch)
        stack.append((branch, branch.add_branch(rest, line), line))
    elif word in ("elif", "else"):
        if not isinstance(node, If):
            raise TemplateError(f"'{word}' outside 'if'", line)
        stack[-1] = (node, node.add_branch(rest if word == "elif" else None, line), opened)
    elif word == "for":
        match = re.fullmatch(r"(\w+)\s+in\s+(\S+)", rest)
        if not match:
            raise TemplateError("expected 'for NAME in PATH'", line)
        loop = For(match[1], checked_path(match[2], line), line)
        block.children.append(loop)
        stack.append((loop, loop.body, line))
    elif word == "include":
        block.children.append(Include(rest, line))
    elif word in ("endif", "endfor"):
        if not isinstance(node, If if word == "endif" else For):
            raise TemplateError(f"'{word}' does not close anything", line)
        stack.pop()
    else:
        raise TemplateError(f"unknown tag '{word}'", line)


# The script

def read_template(lines: Iterator[tuple[int, str]]) -> str | None:
    body = []
    for _, line in lines:
        if line.strip() == "endtemplate":
            return "".join(text + "\n" for text in body)
        body.append(line)
    return None


def main() -> None:
    variables: dict = {}
    library: dict[str, Block] = {}
    lines = enumerate((line.rstrip("\n").replace("\0", "") for line in sys.stdin), start=1)

    for number, line in lines:
        words = line.split(maxsplit=2)
        try:
            match words:
                case []:
                    pass
                case ["set", name, source] if name.isidentifier():
                    variables[name] = json.loads(source)
                case ["template", name]:
                    text = read_template(lines)
                    if text is None:
                        raise TemplateError(f"template '{name}' has no 'endtemplate'")
                    library[name] = compile_template(text, number + 1)
                case ["render", name]:
                    if name not in library:
                        raise TemplateError(f"no template named '{name}'")
                    context = Context(ChainMap(variables), library)
                    output = "".join(library[name].render(context))
                    print(f"--- {name}")
                    print(output, end="")
                case _:
                    raise TemplateError(f"cannot understand '{line}'")
        except json.JSONDecodeError as error:
            print(f"line {number}: bad JSON: {error.msg}")
        except TemplateError as error:
            print(f"line {error.line or number}: {error}")


if __name__ == "__main__":
    main()
