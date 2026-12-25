#!/usr/bin/env python3
"""render.py - make configuration files from templates and settings.

The program works in three stages: the settings give the variables, the
templates and variables give the wanted output files, and a plan compares these
with the folder OUT. Only a complete plan without errors is carried out.
"""

import graphlib
import os
import re
import sys
from dataclasses import dataclass, field

USAGE = "usage: render.py TEMPLATES OUT [options]"
BLANKS = " \t"
NAME = r"[A-Za-z_][A-Za-z0-9_.-]*"
FALSE_WORDS = {"", "0", "no", "off", "false"}


class RenderError(Exception):
    """Anything that ends the program with exit status 2."""


# ---------------------------------------------------------------- command line

@dataclass
class Options:
    templates: str
    out: str
    vars: list = field(default_factory=list)
    profile: str = None
    set: list = field(default_factory=list)
    suffix: str = ".tmpl"
    exclude: list = field(default_factory=list)
    prune: bool = False
    keep: list = field(default_factory=list)
    check: bool = False
    quiet: bool = False


FLAGS = {"--prune", "--check", "--quiet"}
SINGLE = {"--profile", "--suffix"}
REPEATABLE = {"--vars", "--set", "--exclude", "--keep"}


def parse_command_line(args):
    if len(args) < 2 or any(a == "" or a.startswith("--") for a in args[:2]):
        raise RenderError(USAGE)
    options = Options(args[0], args[1])
    rest = iter(args[2:])
    for option in rest:
        attribute = option[2:]
        if option in FLAGS:
            setattr(options, attribute, True)
        elif option in SINGLE or option in REPEATABLE:
            value = next(rest, None)
            if value is None:
                raise RenderError(f"{option} needs a value")
            if option in SINGLE:
                setattr(options, attribute, value)
            else:
                getattr(options, attribute).append(value)
        else:
            raise RenderError(f"unknown argument {option!r}\n{USAGE}")
    return options


# ----------------------------------------------------------------------- files

def read_bytes(path):
    with open(path, "rb") as file:
        return file.read()


def read_text(path):
    return os.fsdecode(read_bytes(path))


def files_below(folder):
    """Return the paths, relative to folder, of all files at any depth."""
    paths = []
    for parent, _, names in os.walk(folder):
        for name in names:
            paths.append(os.path.relpath(os.path.join(parent, name), folder))
    return sorted(paths)


def lines_of(text):
    """Return the lines of text, each with its LF if it has one."""
    return re.findall(r"[^\n]*\n|[^\n]+", text)


def base_name(path):
    return path.rpartition("/")[2]


def ancestors(path):
    """Yield the folders of a relative path: a/b/c gives a/b and a."""
    while "/" in path:
        path = path.rpartition("/")[0]
        yield path


class PatternSet:
    """Patterns with * and ? that fit a whole path or a whole file name."""

    def __init__(self, patterns):
        self._regexes = [self._compile(pattern) for pattern in patterns]

    @staticmethod
    def _compile(pattern):
        wildcards = {"*": ".*", "?": "."}
        pattern = re.sub(r"\*+", "*", pattern)
        return re.compile(
            "".join(wildcards.get(c) or re.escape(c) for c in pattern), re.DOTALL)

    def matches(self, path):
        return any(regex.fullmatch(path) or regex.fullmatch(base_name(path))
                   for regex in self._regexes)


# -------------------------------------------------------------------- settings

def is_name(text):
    return re.fullmatch(NAME, text) is not None


def parse_settings(text, source):
    """Return {section: {key: value}}; the common settings have section None."""
    sections = {None: {}}
    current = sections[None]
    for number, line in enumerate(text.split("\n"), 1):
        line = line.strip(BLANKS)
        if not line or line[0] in "#;":
            continue
        if line[0] == "[" and line[-1] == "]" and is_name(line[1:-1]):
            current = sections.setdefault(line[1:-1], {})
            continue
        key, equals, value = line.partition("=")
        key = key.rstrip(BLANKS)
        if not equals or not is_name(key):
            raise RenderError(f"{source}:{number}: bad line")
        current[key] = unquote(value.lstrip(BLANKS))
    return sections


def unquote(value):
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return value[1:-1]
    return value


def parse_assignment(text):
    key, equals, value = text.partition("=")
    if not equals or not is_name(key):
        raise RenderError(f"--set needs KEY=VALUE, not {text!r}")
    return key, value


def load_variables(options):
    """Return the final values of all variables, references replaced."""
    files = [parse_settings(read_text(path), path) for path in options.vars]
    variables = {}
    for sections in files:
        variables.update(sections[None])
    if options.profile is not None:
        chosen = [s[options.profile] for s in files if options.profile in s]
        if not chosen:
            raise RenderError(f"no settings file has a section [{options.profile}]")
        for section in chosen:
            variables.update(section)
    variables.update(parse_assignment(text) for text in options.set)
    return resolve_references(variables)


def resolve_references(variables):
    reference = re.compile(r"\$\{(" + NAME + r")\}")
    needs = {key: set(reference.findall(value)) for key, value in variables.items()}
    for key, names in needs.items():
        for name in names - variables.keys():
            raise RenderError(f"variable {key} refers to unknown variable {name}")
    try:
        order = list(graphlib.TopologicalSorter(needs).static_order())
    except graphlib.CycleError as error:
        raise RenderError("variables refer to themselves: " + ", ".join(error.args[1]))
    resolved = {}
    for key in order:
        resolved[key] = reference.sub(lambda m: resolved[m[1]], variables[key])
    return resolved


def as_list(value):
    items = (item.strip(BLANKS) for item in value.split(","))
    return [item for item in items if item]


# ---------------------------------------------------------------- placeholders

def quote(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


PLAIN_FILTERS = {"upper": str.upper, "lower": str.lower, "quote": quote}
TEXT_FILTERS = {
    "join": lambda value, text: text.join(as_list(value)),
    "default": lambda value, text: value or text,
}
TEXT_FILTER = re.compile(r'(join|default)[ \t]+"([^"|}]*)"')


def apply_filter(value, source):
    if source in PLAIN_FILTERS:
        return PLAIN_FILTERS[source](value)
    match = TEXT_FILTER.fullmatch(source)
    if not match:
        raise RenderError(f"bad filter {source!r}")
    return TEXT_FILTERS[match[1]](value, match[2])


def evaluate_placeholder(source, variables):
    """Return the value for the text between "{{" and "}}"."""
    name, *filters = (part.strip(BLANKS) for part in source.split("|"))
    if not is_name(name):
        raise RenderError(f"bad placeholder {{{{{source}}}}}")
    value = variables.get(name)
    if value is None:
        if not filters or not re.match(r"default\b", filters[0]):
            raise RenderError(f"unknown variable {name}")
        value = ""
    for filter_source in filters:
        value = apply_filter(value, filter_source)
    return value


def fill_placeholders(line, variables):
    result = []
    position = 0
    while (start := line.find("{{", position)) >= 0:
        end = line.find("}}", start + 2)
        if end < 0:
            raise RenderError('"{{" without "}}"')
        result.append(line[position:start])
        result.append(evaluate_placeholder(line[start + 2:end], variables))
        position = end + 2
    result.append(line[position:])
    return "".join(result)


# ------------------------------------------------------- templates: the parser

@dataclass
class Text:
    line: str           # with its LF, if it has one
    number: int


@dataclass
class If:
    name: str
    expected: str       # None: test for truth instead of comparing
    negated: bool
    then: list = field(default_factory=list)
    otherwise: list = None

    def holds(self, variables):
        value = variables.get(self.name, "")
        if self.expected is None:
            result = value.lower() not in FALSE_WORDS
        else:
            result = value == self.expected
        return result != self.negated


@dataclass
class For:
    name: str
    list_name: str
    number: int
    body: list = field(default_factory=list)


@dataclass
class Include:
    path: str
    number: int


IF_TRUE = re.compile(rf"(?:(not)[ \t]+)?({NAME})")
IF_EQUAL = re.compile(rf"({NAME})[ \t]*(==|!=)[ \t]*(.*)", re.DOTALL)


def parse_condition(source):
    """Return an If for what follows the word "if", or None if it is wrong."""
    if match := IF_TRUE.fullmatch(source):
        node = If(match[2], None, match[1] is not None)
    elif match := IF_EQUAL.fullmatch(source):
        node = If(match[1], match[3], match[2] == "!=")
    else:
        return None
    return None if node.name == "not" else node


def is_include_path(path):
    return not any(part in ("", ".", "..") for part in path.split("/"))


class TemplateParser:
    """Turns the text of one template into a list of nodes."""

    def __init__(self, text, source):
        self._text = text
        self._source = source
        self._number = 0
        self._nodes = []        # the list that takes the next node
        self._open = []         # (block, list around the block), innermost last

    def parse(self):
        for line in lines_of(self._text):
            self._number += 1
            self._parse_line(line)
        if self._open:
            raise self._error('missing "end"')
        return self._nodes

    def _error(self, message):
        return RenderError(f"{self._source}:{self._number}: {message}")

    def _parse_line(self, line):
        content = line.lstrip(BLANKS)
        if content.startswith("%%"):
            indent = line[:len(line) - len(content)]
            self._nodes.append(Text(indent + content[1:], self._number))
        elif content.startswith("%"):
            self._parse_directive(content[1:].removesuffix("\n").strip(BLANKS))
        else:
            self._nodes.append(Text(line, self._number))

    def _parse_directive(self, directive):
        word, *rest = re.split(r"[ \t]+", directive, maxsplit=1)
        argument = rest[0] if rest else ""
        words = re.split(r"[ \t]+", argument) if argument else []
        if word == "if" and (node := parse_condition(argument)):
            self._open_block(node, node.then)
        elif (word == "for" and len(words) == 3 and words[1] == "in"
              and is_name(words[0]) and is_name(words[2])):
            node = For(words[0], words[2], self._number)
            self._open_block(node, node.body)
        elif word == "include" and len(words) == 1 and is_include_path(argument):
            self._nodes.append(Include(argument, self._number))
        elif word == "else" and not words:
            self._start_else()
        elif word == "end" and not words:
            self._close_block()
        else:
            raise self._error(f"bad directive {directive!r}")

    def _open_block(self, node, content):
        self._nodes.append(node)
        self._open.append((node, self._nodes))
        self._nodes = content

    def _start_else(self):
        block = self._open[-1][0] if self._open else None
        if not isinstance(block, If) or block.otherwise is not None:
            raise self._error('"else" in the wrong place')
        block.otherwise = self._nodes = []

    def _close_block(self):
        if not self._open:
            raise self._error('surplus "end"')
        _, self._nodes = self._open.pop()


# ----------------------------------------------------- templates: the renderer

class Renderer:
    """Renders the templates below one folder."""

    def __init__(self, folder):
        self._folder = folder
        self._parsed = {}       # path -> nodes
        self._active = []       # the files being processed, outermost first

    def render(self, path, variables):
        """Return the text that the template file path produces."""
        if path in self._active:
            raise RenderError(f"{path} includes itself")
        nodes = self._load(path)
        self._active.append(path)
        output = []
        self._run(nodes, variables, output)
        self._active.pop()
        return "".join(output)

    def _load(self, path):
        if path not in self._parsed:
            full_path = os.path.join(self._folder, path)
            if not os.path.isfile(full_path):
                raise RenderError(f"included file {path} is missing")
            self._parsed[path] = TemplateParser(read_text(full_path), path).parse()
        return self._parsed[path]

    def _error(self, number, message):
        return RenderError(f"{self._active[-1]}:{number}: {message}")

    def _run(self, nodes, variables, output):
        for node in nodes:
            match node:
                case Text():
                    output.append(self._fill(node, variables))
                case If():
                    branch = node.then if node.holds(variables) else node.otherwise
                    self._run(branch or [], variables, output)
                case For():
                    if node.list_name not in variables:
                        raise self._error(node.number, f"unknown list {node.list_name}")
                    for item in as_list(variables[node.list_name]):
                        self._run(node.body, {**variables, node.name: item}, output)
                case Include():
                    text = self.render(node.path, variables)
                    output.append(text)
                    if text and not text.endswith("\n"):
                        output.append("\n")

    def _fill(self, node, variables):
        try:
            return fill_placeholders(node.line, variables)
        except RenderError as error:
            raise self._error(node.number, error)


# ------------------------------------------------------------- the output files

def output_path(path, suffix, variables):
    try:
        result = fill_placeholders(path.removesuffix(suffix), variables)
    except RenderError as error:
        raise RenderError(f"file name {path}: {error}")
    if any(part in ("", ".", "..") for part in result.split("/")):
        raise RenderError(f"{path}: bad output path {result!r}")
    return result


def produce_files(options, variables):
    """Return {output path: content} for all files below TEMPLATES."""
    excluded = PatternSet(options.exclude)
    renderer = Renderer(options.templates)
    produced = {}
    for path in files_below(options.templates):
        if base_name(path).startswith("_") or excluded.matches(path):
            continue
        is_template = base_name(path).endswith(options.suffix)
        target = output_path(path, options.suffix if is_template else "", variables)
        if target in produced:
            raise RenderError(f"two files have the output path {target}")
        if is_template:
            produced[target] = os.fsencode(renderer.render(path, variables))
        else:
            produced[target] = read_bytes(os.path.join(options.templates, path))
    for target in produced:
        for folder in ancestors(target):
            if folder in produced:
                raise RenderError(f"{folder} would be a file and a folder")
    return produced


# -------------------------------------------------------- the plan and its work

def check_folders(templates, out):
    if not os.path.isdir(templates):
        raise RenderError(f"{templates} is not a folder")
    source, target = os.path.realpath(templates), os.path.realpath(out)
    if os.path.commonpath([source, target]) in (source, target):
        raise RenderError("TEMPLATES and OUT must not contain each other")
    for path in (out, *ancestors(out)):
        if path and os.path.lexists(path) and not os.path.isdir(path):
            raise RenderError(f"{path} is not a folder")


def check_target(out, target):
    if os.path.isdir(os.path.join(out, target)):
        raise RenderError(f"output path {target} is a folder")
    for folder in ancestors(target):
        full_path = os.path.join(out, folder)
        if os.path.lexists(full_path) and not os.path.isdir(full_path):
            raise RenderError(f"output path {target} needs a folder in place of {folder}")


def make_plan(options, produced):
    """Return {path below OUT: action} with the paths sorted."""
    plan = {}
    for target, content in produced.items():
        check_target(options.out, target)
        full_path = os.path.join(options.out, target)
        if not os.path.lexists(full_path):
            plan[target] = "create"
        elif read_bytes(full_path) == content:
            plan[target] = "same"
        else:
            plan[target] = "update"
    if options.prune:
        kept = PatternSet(options.keep)
        for path in files_below(options.out):
            if path not in produced and not kept.matches(path):
                plan[path] = "delete"
    return dict(sorted(plan.items()))


def carry_out(plan, produced, options):
    for path, action in plan.items():
        full_path = os.path.join(options.out, path)
        if action == "delete":
            os.remove(full_path)
        elif action != "same":
            os.makedirs(os.path.dirname(full_path), exist_ok=True)
            with open(full_path, "wb") as file:
                file.write(produced[path])
    if options.prune:
        remove_empty_folders(options.out)


def remove_empty_folders(out):
    """Remove the folders below out, but not out, that contain no files."""
    for parent, folders, _ in os.walk(out, topdown=False):
        for name in folders:
            path = os.path.join(parent, name)
            if not os.path.islink(path) and not os.listdir(path):
                os.rmdir(path)


def report(plan, quiet):
    lines = [f"{action} {path}" for path, action in plan.items()
             if not (quiet and action == "same")]
    actions = list(plan.values())
    lines.append(
        f"created {actions.count('create')}, updated {actions.count('update')}, "
        f"same {actions.count('same')}, deleted {actions.count('delete')}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- main program

def run(args):
    """Do the work of one call; return the exit status and the output."""
    options = parse_command_line(args)
    options.out = os.path.normpath(options.out)
    check_folders(options.templates, options.out)
    produced = produce_files(options, load_variables(options))
    plan = make_plan(options, produced)
    if not options.check:
        carry_out(plan, produced, options)
    changed = any(action != "same" for action in plan.values())
    return int(options.check and changed), report(plan, options.quiet)


def main():
    try:
        status, output = run(sys.argv[1:])
    except (RenderError, OSError) as error:
        print(f"render.py: {error}", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(os.fsencode(output))
    return status


if __name__ == "__main__":
    sys.exit(main())
