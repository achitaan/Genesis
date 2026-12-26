#!/usr/bin/env python3
"""render.py - make configuration files from templates and settings."""

import functools
import os
import re
import sys
from dataclasses import dataclass

USAGE = """usage: render.py TEMPLATES OUT [--vars FILE]... [--profile NAME] [--set KEY=VALUE]...
  [--suffix TEXT] [--exclude PATTERN]... [--prune] [--keep PATTERN]... [--check] [--quiet]"""

BLANKS = " \t"
NAME = "[A-Za-z_][A-Za-z0-9_.-]*"

# Bytes that are not valid text survive reading and writing unchanged.
TEXT_FORMAT = {"encoding": "utf-8", "errors": "surrogateescape"}


class Error(Exception):
    """A problem that ends the program with exit status 2."""


# ---------------------------------------------------------------- command line

FLAG, VALUE, LIST = "flag", "value", "list"

OPTIONS = {"--vars": LIST, "--profile": VALUE, "--set": LIST, "--suffix": VALUE,
           "--exclude": LIST, "--prune": FLAG, "--keep": LIST, "--check": FLAG,
           "--quiet": FLAG}


def parse_arguments(args, kinds):
    """Split args into the leading arguments and a dictionary of all options.

    kinds maps each option to FLAG, VALUE or LIST. Options that are not given
    are False, None or [] in the result.
    """
    count = 0
    while count < len(args) and not args[count].startswith("--"):
        count += 1
    defaults = {FLAG: False, VALUE: None}
    options = {name: [] if kind == LIST else defaults[kind]
               for name, kind in kinds.items()}
    rest = iter(args[count:])
    for name in rest:
        if name not in kinds:
            raise Error(f"unexpected argument: {name}\n{USAGE}")
        if kinds[name] == FLAG:
            options[name] = True
            continue
        value = next(rest, None)
        if value is None:
            raise Error(f"{name} needs a value")
        if kinds[name] == LIST:
            options[name].append(value)
        else:
            options[name] = value
    return args[:count], options


# ---------------------------------------------------------------- patterns

class Patterns:
    """A list of patterns with "*" and "?" for files."""

    def __init__(self, patterns):
        self.expressions = [self._compile(pattern) for pattern in patterns]

    @staticmethod
    def _compile(pattern):
        wildcards = {"*": ".*", "?": "."}
        pattern = re.sub(r"\*+", "*", pattern)
        return re.compile(
            "".join(wildcards.get(char) or re.escape(char) for char in pattern), re.DOTALL)

    def match(self, path):
        """Whether a pattern fits the whole path or the whole file name."""
        filename = path.rpartition("/")[2]
        return any(expression.fullmatch(path) or expression.fullmatch(filename)
                   for expression in self.expressions)


# ---------------------------------------------------------------- settings

def read_text(path):
    with open(path, newline="", **TEXT_FORMAT) as file:
        return file.read()


def read_settings(path):
    """The variables of each section of a settings file; the common ones have the name None."""
    sections = {None: {}}
    variables = sections[None]
    for number, line in enumerate(read_text(path).split("\n"), 1):
        line = line.strip(BLANKS)
        if not line or line[0] in "#;":
            continue
        section = re.fullmatch(rf"\[({NAME})\]", line)
        if section:
            variables = sections.setdefault(section[1], {})
            continue
        key, divider, value = line.partition("=")
        key = key.rstrip(BLANKS)
        value = value.lstrip(BLANKS)
        if not divider or not re.fullmatch(NAME, key):
            raise Error(f"{path}:{number}: neither [NAME] nor KEY = VALUE")
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1]
        variables[key] = value
    return sections


def load_variables(paths, profile, assignments):
    """The final values of all variables."""
    files = [read_settings(path) for path in paths]
    if profile is not None and not any(profile in sections for sections in files):
        raise Error(f"no section [{profile}] in the settings files")
    variables = {}
    for section in [None] if profile is None else [None, profile]:
        for sections in files:
            variables.update(sections.get(section, {}))
    for assignment in assignments:
        key, divider, value = assignment.partition("=")
        if not divider or not re.fullmatch(NAME, key):
            raise Error(f"--set needs KEY=VALUE: {assignment}")
        variables[key] = value
    return resolve_references(variables)


def resolve_references(variables):
    """Replace each ${KEY} in the values."""
    resolved = {}
    in_progress = set()

    def resolve(key):
        if key in resolved:
            return resolved[key]
        if key not in variables:
            raise Error(f"reference to unknown variable {key}")
        if key in in_progress:
            raise Error(f"variable {key} refers to itself")
        in_progress.add(key)
        resolved[key] = re.sub(rf"\$\{{({NAME})\}}", lambda match: resolve(match[1]),
                               variables[key])
        in_progress.remove(key)
        return resolved[key]

    return {key: resolve(key) for key in variables}


def as_list(value):
    items = [item.strip(BLANKS) for item in value.split(",")]
    return [item for item in items if item]


def is_true(value):
    return value.lower() not in ("", "0", "no", "off", "false")


# ---------------------------------------------------------------- placeholders

FILTERS = {
    "upper": lambda value, text: value.upper(),
    "lower": lambda value, text: value.lower(),
    "quote": lambda value, text: '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"',
    "join": lambda value, text: text.join(as_list(value)),
    "default": lambda value, text: value or text,
}

FILTER = re.compile(r'(upper|lower|quote)|(join|default)[ \t]+"([^"|}]*)"')


@dataclass
class Placeholder:
    name: str
    filters: list  # pairs of the filter name and its TEXT or None

    @classmethod
    def parse(cls, content):
        """Parse what is between "{{" and "}}"."""
        name, *filters = [part.strip(BLANKS) for part in content.split("|")]
        matches = [FILTER.fullmatch(part) for part in filters]
        if not re.fullmatch(NAME, name) or not all(matches):
            raise Error(f"bad placeholder {{{{{content}}}}}")
        return cls(name, [(match[1] or match[2], match[3]) for match in matches])

    def value(self, variables):
        value = variables.get(self.name)
        if value is None:
            if not self.filters or self.filters[0][0] != "default":
                raise Error(f"unknown variable {self.name}")
            value = ""
        for name, text in self.filters:
            value = FILTERS[name](value, text)
        return value


@functools.lru_cache(maxsize=None)
def parse_line(line):
    """Split a line into texts and Placeholders."""
    parts = []
    end = 0
    while (start := line.find("{{", end)) >= 0:
        close = line.find("}}", start + 2)
        if close < 0:
            raise Error("{{ without }}")
        parts += [line[end:start], Placeholder.parse(line[start + 2:close])]
        end = close + 2
    return parts + [line[end:]]


def fill_in(line, variables):
    """Replace the placeholders of a line."""
    return "".join(part if isinstance(part, str) else part.value(variables)
                   for part in parse_line(line))


# ---------------------------------------------------------------- templates

# A template is parsed into a list of nodes. Each node has a method render that
# returns its text; renderer is the Renderer that includes other files.

@dataclass
class TextLine:
    line: str   # with its LF if it has one
    place: str  # for error messages

    def render(self, variables, renderer):
        try:
            return fill_in(self.line, variables)
        except Error as error:
            raise Error(f"{self.place}: {error}") from None


@dataclass
class IfBlock:
    name: str
    text: str | None  # what the value is compared with; None: whether it is true
    negated: bool
    body: list
    else_body: list

    def render(self, variables, renderer):
        value = variables.get(self.name, "")
        holds = is_true(value) if self.text is None else value == self.text
        body = self.body if holds != self.negated else self.else_body
        return render_nodes(body, variables, renderer)


@dataclass
class ForBlock:
    name: str
    list_name: str
    body: list
    place: str

    def render(self, variables, renderer):
        if self.list_name not in variables:
            raise Error(f"{self.place}: unknown variable {self.list_name}")
        return "".join(render_nodes(self.body, {**variables, self.name: item}, renderer)
                       for item in as_list(variables[self.list_name]))


@dataclass
class Include:
    path: str
    place: str

    def render(self, variables, renderer):
        try:
            text = renderer.render(self.path, variables)
        except OSError as error:
            raise Error(f"{self.place}: cannot include {self.path}: {error}") from error
        return text + "\n" if text and not text.endswith("\n") else text


def render_nodes(nodes, variables, renderer):
    return "".join(node.render(variables, renderer) for node in nodes)


class TemplateParser:
    """Parses the content of one template file."""

    CONDITION = re.compile(rf"(?:(not)[ \t]+)?({NAME})|({NAME})[ \t]*(==|!=)[ \t]*(.*)",
                           re.DOTALL)
    LOOP = re.compile(rf"({NAME})[ \t]+in[ \t]+({NAME})")

    def __init__(self, path, content):
        self.path = path
        self.lines = re.findall(r"[^\n]*\n|[^\n]+", content)  # with their LFs
        self.position = 0

    def parse(self):
        nodes, _ = self._parse_block(())
        return nodes

    def _place(self):
        return f"{self.path}:{self.position}"

    def _error(self, message):
        return Error(f"{self._place()}: {message}")

    def _parse_block(self, closing):
        """Parse up to a directive in closing; return the nodes and this directive.

        Without closing directives the block ends at the end of the file.
        """
        nodes = []
        while self.position < len(self.lines):
            line = self.lines[self.position]
            self.position += 1
            start = line.lstrip(BLANKS)
            if not start.startswith("%"):
                nodes.append(TextLine(line, self._place()))
            elif start.startswith("%%"):
                indent = line[:len(line) - len(start)]
                nodes.append(TextLine(indent + start[1:], self._place()))
            else:
                directive = start[1:].rstrip("\n").strip(BLANKS)
                if directive in closing:
                    return nodes, directive
                nodes.append(self._parse_directive(directive))
        if closing:
            raise self._error("missing end")
        return nodes, None

    def _parse_directive(self, directive):
        word, *rest = re.split(r"[ \t]+", directive, maxsplit=1)
        argument = rest[0] if rest else ""
        if word == "if":
            return self._parse_if(argument)
        if word == "for":
            return self._parse_for(argument)
        if word == "include":
            return self._parse_include(argument)
        raise self._error(f"bad directive: {directive}")

    def _parse_if(self, condition):
        match = self.CONDITION.fullmatch(condition)
        if not match:
            raise self._error(f"bad condition: {condition}")
        negation, tested, compared, operator, text = match.groups()
        name = tested or compared
        if name == "not":
            raise self._error("not is no variable name")
        body, directive = self._parse_block(("else", "end"))
        else_body = []
        if directive == "else":
            else_body, _ = self._parse_block(("end",))
        return IfBlock(name, text, bool(negation) or operator == "!=", body, else_body)

    def _parse_for(self, loop):
        match = self.LOOP.fullmatch(loop)
        if not match:
            raise self._error(f"bad loop: {loop}")
        place = self._place()
        body, _ = self._parse_block(("end",))
        return ForBlock(match[1], match[2], body, place)

    def _parse_include(self, path):
        if has_bad_part(path):
            raise self._error(f"bad path: {path}")
        return Include(path, self._place())


class Renderer:
    """Renders the template files of a folder."""

    def __init__(self, folder):
        self.folder = folder
        self.parsed = {}
        self.in_progress = []

    def render(self, path, variables):
        """The text that the file path (below the folder) produces."""
        if path in self.in_progress:
            raise Error(f"{path} includes itself")
        if path not in self.parsed:
            content = read_text(os.path.join(self.folder, path))
            self.parsed[path] = TemplateParser(path, content).parse()
        self.in_progress.append(path)
        text = render_nodes(self.parsed[path], variables, self)
        self.in_progress.pop()
        return text


# ---------------------------------------------------------------- output files

def has_bad_part(path):
    return any(part in ("", ".", "..") for part in path.split("/"))


def folders_above(path):
    """All folders that the relative path needs: a/b/c gives a and a/b."""
    parts = path.split("/")
    return ["/".join(parts[:count]) for count in range(1, len(parts))]


def raise_error(error):
    raise error


def list_files(folder):
    """The paths of all files below the folder, sorted."""
    return sorted(os.path.relpath(os.path.join(parent, filename), folder)
                  for parent, _, filenames in os.walk(folder, onerror=raise_error)
                  for filename in filenames)


def produce_files(folder, variables, suffix, excluded):
    """The contents of all output files by their paths."""
    renderer = Renderer(folder)
    outputs = {}
    for path in list_files(folder):
        filename = path.rpartition("/")[2]
        if filename.startswith("_") or excluded.match(path):
            continue
        is_template = filename.endswith(suffix)
        try:
            output_path = fill_in(path[:len(path) - len(suffix)] if is_template else path,
                                  variables)
        except Error as error:
            raise Error(f"file name {path}: {error}") from None
        if has_bad_part(output_path):
            raise Error(f"bad output path for {path}: {output_path}")
        if output_path in outputs:
            raise Error(f"two files have the output path {output_path}")
        if is_template:
            outputs[output_path] = renderer.render(path, variables).encode(**TEXT_FORMAT)
        else:
            outputs[output_path] = read_bytes(os.path.join(folder, path))
    for path in outputs:
        for above in folders_above(path):
            if above in outputs:
                raise Error(f"output path {above} is a file and a folder")
    return outputs


def read_bytes(path):
    with open(path, "rb") as file:
        return file.read()


def check_folders(templates, out):
    if not os.path.isdir(templates):
        raise Error(f"not a folder: {templates}")
    inside, outside = os.path.realpath(templates), os.path.realpath(out)
    if os.path.commonpath([inside, outside]) in (inside, outside):
        raise Error(f"{templates} and {out} must be separate folders")
    require_possible_folder(out)


def require_possible_folder(path):
    """Raise an error if path or a folder above it exists as a file."""
    while path and not os.path.lexists(path):
        path = os.path.dirname(path)
    if path and not os.path.isdir(path):
        raise Error(f"{path} is not a folder")


# The kinds of results in the order of the last line of the output.
CREATE, UPDATE, SAME, DELETE = "create", "update", "same", "delete"


def compare(outputs, out, prune, kept):
    """What has to be done in the folder out: the kind of result for each path."""
    results = {}
    for path, content in outputs.items():
        target = os.path.join(out, path)
        if os.path.isdir(target):
            raise Error(f"{target} is a folder")
        require_possible_folder(os.path.dirname(target))
        if not os.path.lexists(target):
            results[path] = CREATE
        else:
            results[path] = SAME if read_bytes(target) == content else UPDATE
    if prune and os.path.isdir(out):
        for path in list_files(out):
            if path not in outputs and not kept.match(path):
                results[path] = DELETE
    return results


def carry_out(results, outputs, out):
    for path, result in results.items():
        target = os.path.join(out, path)
        if result == DELETE:
            os.remove(target)
        elif result != SAME:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as file:
                file.write(outputs[path])


def remove_empty_folders(out):
    """Remove the folders below out that contain no files."""
    for folder, _, _ in os.walk(out, topdown=False):
        if folder != out and not os.listdir(folder):
            os.rmdir(folder)


def report(results, quiet):
    lines = [f"{result} {path}" for path, result in sorted(results.items())
             if not (quiet and result == SAME)]
    counts = {kind: list(results.values()).count(kind)
              for kind in (CREATE, UPDATE, SAME, DELETE)}
    lines.append(f"created {counts[CREATE]}, updated {counts[UPDATE]}, "
                 f"same {counts[SAME]}, deleted {counts[DELETE]}")
    return lines


# ---------------------------------------------------------------- main program

def run(args):
    """Do everything; return the output lines and the exit status."""
    arguments, options = parse_arguments(args, OPTIONS)
    if len(arguments) != 2:
        raise Error(USAGE)
    templates, out = map(os.path.normpath, arguments)
    check_folders(templates, out)
    variables = load_variables(options["--vars"], options["--profile"], options["--set"])
    suffix = ".tmpl" if options["--suffix"] is None else options["--suffix"]
    outputs = produce_files(templates, variables, suffix, Patterns(options["--exclude"]))
    results = compare(outputs, out, options["--prune"], Patterns(options["--keep"]))

    lines = report(results, options["--quiet"])
    if options["--check"]:
        return lines, 1 if any(result != SAME for result in results.values()) else 0
    carry_out(results, outputs, out)
    if options["--prune"]:
        remove_empty_folders(out)
    return lines, 0


def main():
    sys.stdout.reconfigure(errors="surrogateescape")
    try:
        lines, status = run(sys.argv[1:])
    except (Error, OSError) as error:
        print(f"render.py: {error}", file=sys.stderr)
        return 2
    sys.stdout.write("".join(line + "\n" for line in lines))
    return status


if __name__ == "__main__":
    sys.exit(main())
