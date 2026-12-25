#!/usr/bin/env python3
"""render.py - make configuration files from templates and settings.

The work is done in stages: read the settings, collect and render all output
files in memory, compare them with what is in OUT, and only then write. Every
error is raised before the last stage, so a failing run changes nothing.
"""

import os
import re
import sys
from dataclasses import dataclass, field

BLANKS = " \t"
NAME = r"[A-Za-z_][A-Za-z0-9_.-]*"
VALID_NAME = re.compile(NAME)
REFERENCE = re.compile(rf"\$\{{({NAME})\}}")
SECTION = re.compile(rf"\[({NAME})\]")
FALSE_WORDS = {"0", "no", "off", "false"}


class Error(Exception):
    """Wrong usage, bad settings, bad templates or an unusable target."""


# ---------------------------------------------------------------- basics

def read_bytes(path):
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except OSError as error:
        raise Error(f"cannot read {path}: {error.strerror}") from error


# Bytes that are not UTF-8 survive the way through text unchanged.

def decode(data):
    return data.decode("utf-8", "surrogateescape")


def encode(text):
    return text.encode("utf-8", "surrogateescape")


def compile_patterns(patterns):
    """A test for "the whole path or the file name fits one of these"."""
    parts = {"*": ".*", "?": "."}
    compiled = [
        re.compile("".join(parts.get(c, re.escape(c)) for c in pattern),
                   re.DOTALL)
        for pattern in patterns
    ]

    def matches(path):
        name = path.rsplit("/", 1)[-1]
        return any(p.fullmatch(path) or p.fullmatch(name) for p in compiled)

    return matches


def split_list(value):
    return [item for item in (part.strip(BLANKS) for part in value.split(","))
            if item]


def walk_files(root):
    """All files below `root` as sorted relative paths with "/".

    A link to a folder is listed like a file, so it is never followed.
    """
    def fail(error):
        raise Error(f"cannot read {error.filename}: {error.strerror}")

    found = []
    for folder, folders, files in os.walk(root, onerror=fail):
        links = [d for d in folders if os.path.islink(os.path.join(folder, d))]
        for name in files + links:
            relative = os.path.relpath(os.path.join(folder, name), root)
            found.append(relative.replace(os.sep, "/"))
    return sorted(found)


# ---------------------------------------------------------------- settings

def parse_settings(path, common, sections):
    """Add the settings of one file to `common` and `sections`."""
    current = common
    for number, line in enumerate(decode(read_bytes(path)).split("\n"), 1):
        line = line.strip(BLANKS)
        if not line or line.startswith(("#", ";")):
            continue
        section = SECTION.fullmatch(line)
        if section:
            current = sections.setdefault(section.group(1), {})
            continue
        key, divider, value = line.partition("=")
        key, value = key.strip(BLANKS), value.strip(BLANKS)
        if not divider or not VALID_NAME.fullmatch(key):
            raise Error(f"{path}:{number}: bad settings line")
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1]
        current[key] = value


def resolve_references(raw):
    """Replace every ${KEY} by the final value of that variable."""
    final = {}
    active = set()

    def resolve(key):
        if key in final:
            return final[key]
        if key not in raw:
            raise Error(f"reference to unknown variable {key}")
        if key in active:
            raise Error(f"variable {key} refers to itself")
        active.add(key)
        final[key] = REFERENCE.sub(lambda m: resolve(m.group(1)), raw[key])
        active.discard(key)
        return final[key]

    for key in raw:
        resolve(key)
    return final


def load_variables(files, profile, assignments):
    common, sections = {}, {}
    for path in files:
        parse_settings(path, common, sections)
    variables = dict(common)
    if profile is not None:
        if profile not in sections:
            raise Error(f"no section [{profile}]")
        variables.update(sections[profile])
    for assignment in assignments:
        key, divider, value = assignment.partition("=")
        if not divider or not VALID_NAME.fullmatch(key):
            raise Error(f"bad --set {assignment}")
        variables[key] = value
    return resolve_references(variables)


# ---------------------------------------------------------------- placeholders

TEXT_FILTER = rf'(?:join|default)[{BLANKS}]+"[^"|}}]*"'
FILTER = rf"(?:upper|lower|quote|{TEXT_FILTER})"
PLACEHOLDER_BODY = re.compile(
    rf"[{BLANKS}]*({NAME})[{BLANKS}]*"
    rf"((?:\|[{BLANKS}]*{FILTER}[{BLANKS}]*)*)")
ONE_FILTER = re.compile(rf'\|[{BLANKS}]*([a-z]+)(?:[{BLANKS}]+"([^"]*)")?')


def quote(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def evaluate(body, variables):
    """The text for the placeholder {{body}}."""
    match = PLACEHOLDER_BODY.fullmatch(body)
    if not match:
        raise Error(f"bad placeholder {{{{{body}}}}}")
    name, chain = match.groups()
    filters = ONE_FILTER.findall(chain)
    value = variables.get(name)
    if value is None and not (filters and filters[0][0] == "default"):
        raise Error(f"unknown variable {name}")
    for kind, argument in filters:
        if kind == "default":
            value = value or argument
        elif kind == "join":
            value = argument.join(split_list(value))
        elif kind == "quote":
            value = quote(value)
        else:
            value = value.upper() if kind == "upper" else value.lower()
    return value


def substitute(line, variables):
    """Replace the placeholders of one line (or of an output path)."""
    pieces = []
    position = 0
    while True:
        start = line.find("{{", position)
        if start < 0:
            return "".join(pieces) + line[position:]
        end = line.find("}}", start + 2)
        if end < 0:
            raise Error(f"{{{{ without }}}}: {line}")
        pieces.append(line[position:start])
        pieces.append(evaluate(line[start + 2:end], variables))
        position = end + 2


# ---------------------------------------------------------------- templates

@dataclass
class Text:
    line: str
    ending: str


@dataclass
class If:
    name: str
    operator: str  # "true", "false", "==" or "!="
    operand: str = ""
    body: list = field(default_factory=list)
    other: list = None  # the else part, once there is one

    def holds(self, variables):
        value = variables.get(self.name, "")
        if self.operator == "==":
            return value == self.operand
        if self.operator == "!=":
            return value != self.operand
        truth = value != "" and value.lower() not in FALSE_WORDS
        return truth == (self.operator == "true")


@dataclass
class For:
    name: str
    items: str
    body: list = field(default_factory=list)


@dataclass
class Include:
    path: str


GAP = rf"[{BLANKS}]+"
IF_NOT = re.compile(rf"if{GAP}not{GAP}({NAME})")
IF_COMPARE = re.compile(
    rf"if{GAP}({NAME})[{BLANKS}]*(==|!=)[{BLANKS}]*(.*)")
IF_PLAIN = re.compile(rf"if{GAP}({NAME})")
FOR = re.compile(rf"for{GAP}({NAME}){GAP}in{GAP}({NAME})")
INCLUDE = re.compile(rf"include{GAP}(.+)")


def parse_if(directive):
    if match := IF_NOT.fullmatch(directive):
        node = If(match.group(1), "false")
    elif match := IF_COMPARE.fullmatch(directive):
        node = If(*match.groups())
    elif match := IF_PLAIN.fullmatch(directive):
        node = If(match.group(1), "true")
    else:
        return None
    return None if node.name == "not" else node


def parse_template(content, source):
    """Turn the text of a template into a tree of nodes."""
    root = []
    current = root
    open_blocks = []  # (block node, the list that contains it)
    lines = content.split("\n")
    last = lines.pop()
    numbered = [(line, "\n") for line in lines]
    if last:
        numbered.append((last, ""))

    for number, (line, ending) in enumerate(numbered, 1):
        stripped = line.lstrip(BLANKS)
        if not stripped.startswith("%"):
            current.append(Text(line, ending))
            continue
        if stripped.startswith("%%"):
            indent = line[:len(line) - len(stripped)]
            current.append(Text(indent + stripped[1:], ending))
            continue
        directive = stripped[1:].strip(BLANKS)
        block = open_blocks[-1][0] if open_blocks else None
        if node := parse_if(directive):
            open_blocks.append((node, current))
            current.append(node)
            current = node.body
        elif match := FOR.fullmatch(directive):
            node = For(*match.groups())
            open_blocks.append((node, current))
            current.append(node)
            current = node.body
        elif (directive == "else" and isinstance(block, If)
                and block.other is None):
            block.other = current = []
        elif directive == "end" and open_blocks:
            current = open_blocks.pop()[1]
        elif (match := INCLUDE.fullmatch(directive)) and not any(
                part in ("", ".", "..") for part in match.group(1).split("/")):
            current.append(Include(match.group(1)))
        else:
            raise Error(f"{source}:{number}: bad directive")
    if open_blocks:
        raise Error(f"{source}: missing % end")
    return root


class Templates:
    """The template folder and the rendering of the files in it."""

    def __init__(self, root):
        self.root = root
        self.parsed = {}

    def render(self, path, variables, active=()):
        """The text made from the template at `path` (relative to root)."""
        full = os.path.join(self.root, path)
        if not os.path.isfile(full):
            raise Error(f"missing file {path}")
        identity = os.path.realpath(full)
        if identity in active:
            raise Error(f"{path} includes itself")
        if path not in self.parsed:
            self.parsed[path] = parse_template(decode(read_bytes(full)), path)
        output = []
        self._run(self.parsed[path], variables, (*active, identity), output)
        return "".join(output)

    def _run(self, nodes, variables, active, output):
        for node in nodes:
            if isinstance(node, Text):
                output.append(substitute(node.line, variables) + node.ending)
            elif isinstance(node, If):
                branch = node.body if node.holds(variables) else node.other
                self._run(branch or [], variables, active, output)
            elif isinstance(node, For):
                if node.items not in variables:
                    raise Error(f"unknown list {node.items}")
                for item in split_list(variables[node.items]):
                    self._run(node.body, {**variables, node.name: item},
                              active, output)
            else:
                text = self.render(node.path, variables, active)
                if text and not text.endswith("\n"):
                    text += "\n"
                output.append(text)


def output_path(relative, variables):
    path = substitute(relative, variables)
    if any(part in ("", ".", "..") for part in path.split("/")) or "\0" in path:
        raise Error(f"bad output path {path!r} from {relative}")
    return path


def parent_paths(path):
    parts = path.split("/")
    return ["/".join(parts[:i]) for i in range(1, len(parts))]


def produce(folder, variables, suffix, excludes):
    """All output files as {path below OUT: content in bytes}."""
    templates = Templates(folder)
    excluded = compile_patterns(excludes)
    outputs = {}
    for relative in walk_files(folder):
        name = relative.rsplit("/", 1)[-1]
        full = os.path.join(folder, relative)
        if name.startswith("_") or excluded(relative) or os.path.isdir(full):
            continue
        is_template = name.endswith(suffix)
        stem = relative[:len(relative) - len(suffix)] if is_template else relative
        path = output_path(stem, variables)
        if path in outputs:
            raise Error(f"two files would become {path}")
        if is_template:
            outputs[path] = encode(templates.render(relative, variables))
        else:
            outputs[path] = read_bytes(full)
    for path in outputs:
        if any(parent in outputs for parent in parent_paths(path)):
            raise Error(f"{path} needs a folder where another file goes")
    return outputs


# ---------------------------------------------------------------- target

def check_folders(templates, out):
    if not os.path.isdir(templates):
        raise Error(f"{templates} is not a folder")
    above = out
    while above:
        if os.path.lexists(above) and not os.path.isdir(above):
            raise Error(f"{above} is not a folder")
        parent = os.path.dirname(above)
        above = "" if parent == above else parent
    real = [os.path.realpath(templates), os.path.realpath(out)]
    if os.path.commonpath(real) in real:
        raise Error("TEMPLATES and OUT must not contain each other")


def compare(outputs, out, prune, keeps):
    """What has to happen to each path below OUT, sorted by path."""
    actions = {}
    for path, content in outputs.items():
        for parent in parent_paths(path):
            full = os.path.join(out, parent)
            if os.path.lexists(full) and not os.path.isdir(full):
                raise Error(f"{full} is a file, a folder is needed")
        full = os.path.join(out, path)
        if os.path.isdir(full):
            raise Error(f"{full} is a folder")
        if not os.path.lexists(full):
            actions[path] = "create"
        elif os.path.exists(full) and read_bytes(full) == content:
            actions[path] = "same"
        else:
            actions[path] = "update"
    if prune and os.path.isdir(out):
        kept = compile_patterns(keeps)
        for path in walk_files(out):
            if path not in outputs and not kept(path):
                actions[path] = "delete"
    return dict(sorted(actions.items()))


def apply(actions, outputs, out, prune):
    os.makedirs(out or ".", exist_ok=True)
    for path, action in actions.items():
        if action == "delete":
            os.remove(os.path.join(out, path))
    for path, action in actions.items():
        if action in ("create", "update"):
            full = os.path.join(out, path)
            os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
            with open(full, "wb") as handle:
                handle.write(outputs[path])
    if prune:
        # Bottom up, so that folders of empty folders go too.
        for folder, _, _ in os.walk(out, topdown=False):
            if folder != out and not os.listdir(folder):
                os.rmdir(folder)


# ---------------------------------------------------------------- command line

@dataclass
class Arguments:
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
REPEATABLE = {"--vars", "--set", "--exclude", "--keep"}
SINGLE = {"--profile", "--suffix"}


def parse_command_line(argv):
    if len(argv) < 2 or any(word.startswith("--") for word in argv[:2]):
        raise Error("usage: render.py TEMPLATES OUT [options]")
    if not all(argv[:2]):
        raise Error("TEMPLATES and OUT must not be empty")
    args = Arguments(*argv[:2])
    words = argv[2:]
    while words:
        option = words.pop(0)
        if option in FLAGS:
            setattr(args, option[2:], True)
            continue
        if option not in REPEATABLE | SINGLE:
            raise Error(f"unexpected argument: {option}")
        if not words:
            raise Error(f"{option} needs a value")
        if option in REPEATABLE:
            getattr(args, option[2:]).append(words.pop(0))
        else:
            setattr(args, option[2:], words.pop(0))
    return args


def run(args):
    out = os.path.normpath(args.out)
    check_folders(args.templates, out)
    variables = load_variables(args.vars, args.profile, args.set)
    outputs = produce(args.templates, variables, args.suffix, args.exclude)
    actions = compare(outputs, out, args.prune, args.keep)
    if not args.check:
        apply(actions, outputs, out, args.prune)

    for path, action in actions.items():
        if not (args.quiet and action == "same"):
            print(f"{action} {path}")
    counts = {kind: list(actions.values()).count(kind)
              for kind in ("create", "update", "same", "delete")}
    print(f"created {counts['create']}, updated {counts['update']}, "
          f"same {counts['same']}, deleted {counts['delete']}")
    changes = len(actions) - counts["same"]
    return 1 if args.check and changes else 0


def main(argv):
    sys.stdout.reconfigure(errors="surrogateescape")
    try:
        return run(parse_command_line(argv))
    except (Error, OSError) as error:
        print(f"render.py: {error}", file=sys.stderr)
    except RecursionError:
        print("render.py: nested too deeply", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
