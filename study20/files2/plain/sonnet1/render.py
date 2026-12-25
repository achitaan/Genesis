#!/usr/bin/env python3
"""Make configuration files from templates and settings.

Usage: render.py TEMPLATES OUT [options]

The work is done in two phases. The first reads all input and works out every
output file (any error ends the run here, before anything is touched). The
second compares the result with OUT and applies the differences.
"""

import os
import re
import sys
from dataclasses import dataclass, field

BLANKS = " \t"
NAME = r"[A-Za-z_][A-Za-z0-9_.\-]*"
FILTER = r'(?:upper|lower|quote|(?:join|default)[ \t]+"[^"|}]*")'
FALSE_WORDS = {"0", "no", "off", "false"}

NAME_RE = re.compile(NAME)
SECTION_RE = re.compile(r"\[(%s)\]" % NAME)
REFERENCE_RE = re.compile(r"\$\{(%s)\}" % NAME)
PLACEHOLDER_RE = re.compile(
    r"[ \t]*(%s)[ \t]*((?:\|[ \t]*%s[ \t]*)*)" % (NAME, FILTER))
FILTER_RE = re.compile(r'\|[ \t]*(\w+)(?:[ \t]+"([^"|}]*)")?')
COMPARE_RE = re.compile(r"(%s)[ \t]*(==|!=)[ \t]*(.*)" % NAME)
TEST_RE = re.compile(r"(?:(not)[ \t]+)?(%s)" % NAME)


class RenderError(Exception):
    """Any problem that ends the run with exit status 2."""


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def decode(data):
    return data.decode("utf-8", "surrogateescape")


def encode(text):
    return text.encode("utf-8", "surrogateescape")


# ---------------------------------------------------------------- command line

@dataclass
class Options:
    templates: str
    out: str
    vars_files: list = field(default_factory=list)
    profile: str = None
    sets: list = field(default_factory=list)
    suffix: str = ".tmpl"
    exclude: list = field(default_factory=list)
    keep: list = field(default_factory=list)
    prune: bool = False
    check: bool = False
    quiet: bool = False


def parse_args(argv):
    if len(argv) < 2 or any(a == "" or a.startswith("--") for a in argv[:2]):
        raise RenderError("usage: render.py TEMPLATES OUT [options]")
    options = Options(argv[0], argv[1])
    repeatable = {"--vars": options.vars_files, "--set": options.sets,
                  "--exclude": options.exclude, "--keep": options.keep}
    args = iter(argv[2:])
    for arg in args:
        if arg in ("--prune", "--check", "--quiet"):
            setattr(options, arg[2:], True)
        elif arg in repeatable or arg in ("--profile", "--suffix"):
            value = next(args, None)
            if value is None:
                raise RenderError("%s needs a value" % arg)
            if arg in repeatable:
                repeatable[arg].append(value)
            else:
                setattr(options, arg[2:], value)
        else:
            raise RenderError("unknown argument: %s" % arg)
    return options


# -------------------------------------------------------------------- settings

def read_settings(path):
    """Return (common, sections) of one settings file."""
    common, sections = {}, {}
    current = common
    lines = decode(read_bytes(path)).split("\n")
    for number, raw in enumerate(lines, 1):
        line = raw.strip(BLANKS)
        if not line or line[0] in "#;":
            continue
        section = SECTION_RE.fullmatch(line)
        if section:
            current = sections.setdefault(section.group(1), {})
            continue
        key, separator, value = line.partition("=")
        key = key.strip(BLANKS)
        if not separator or not NAME_RE.fullmatch(key):
            raise RenderError("%s:%d: bad line" % (path, number))
        value = value.strip(BLANKS)
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1]
        current[key] = value
    return common, sections


def parse_set(text):
    key, separator, value = text.partition("=")
    if not separator or not NAME_RE.fullmatch(key):
        raise RenderError("bad --set: %s" % text)
    return key, value


def expand_references(raw):
    """Replace ${KEY} in all values; unknown keys and cycles are errors."""
    final, active = {}, set()

    def resolve(key):
        if key in final:
            return final[key]
        if key not in raw:
            raise RenderError("reference to unknown variable %s" % key)
        if key in active:
            raise RenderError("variable %s refers to itself" % key)
        active.add(key)
        final[key] = REFERENCE_RE.sub(lambda m: resolve(m.group(1)), raw[key])
        active.discard(key)
        return final[key]

    for key in raw:
        resolve(key)
    return final


def load_variables(options):
    files = [read_settings(path) for path in options.vars_files]
    sets = [parse_set(text) for text in options.sets]
    raw = {}
    for common, _ in files:
        raw.update(common)
    if options.profile is not None:
        found = [s[options.profile] for _, s in files if options.profile in s]
        if not found:
            raise RenderError("no section [%s]" % options.profile)
        for values in found:
            raw.update(values)
    raw.update(sets)
    return expand_references(raw)


def as_list(value):
    items = (item.strip(BLANKS) for item in value.split(","))
    return [item for item in items if item]


# ---------------------------------------------------------------- placeholders

def apply_filter(value, name, text):
    """Apply one filter; value is None only for an unknown variable."""
    if name == "default":
        return value or text
    if name == "upper":
        return value.upper()
    if name == "lower":
        return value.lower()
    if name == "quote":
        return '"%s"' % value.replace("\\", "\\\\").replace('"', '\\"')
    return text.join(as_list(value))


def evaluate(inner, variables):
    match = PLACEHOLDER_RE.fullmatch(inner)
    if not match:
        raise RenderError("bad placeholder {{%s}}" % inner)
    name = match.group(1)
    filters = [(f.group(1), f.group(2))
               for f in FILTER_RE.finditer(match.group(2))]
    value = variables.get(name)
    if value is None and not (filters and filters[0][0] == "default"):
        raise RenderError("unknown variable %s" % name)
    for filter_name, text in filters:
        value = apply_filter(value, filter_name, text)
    return value


def substitute(line, variables):
    pieces, position = [], 0
    while True:
        start = line.find("{{", position)
        if start < 0:
            pieces.append(line[position:])
            return "".join(pieces)
        end = line.find("}}", start + 2)
        if end < 0:
            raise RenderError('"{{" without "}}": %s' % line)
        pieces.append(line[position:start])
        pieces.append(evaluate(line[start + 2:end], variables))
        position = end + 2


# ------------------------------------------------------------- template syntax

@dataclass
class Text:
    content: str
    ending: str


@dataclass
class If:
    name: str
    operator: str  # "true", "false", "==" or "!="
    operand: str = ""
    body: list = field(default_factory=list)
    orelse: list = field(default_factory=list)


@dataclass
class For:
    name: str
    list_name: str
    body: list = field(default_factory=list)


@dataclass
class Include:
    path: str


def parse_condition(rest):
    compare = COMPARE_RE.fullmatch(rest)
    if compare and compare.group(1) != "not":
        return If(compare.group(1), compare.group(2), compare.group(3))
    test = TEST_RE.fullmatch(rest)
    if test and test.group(2) != "not":
        return If(test.group(2), "false" if test.group(1) else "true")
    raise RenderError("bad if: %s" % rest)


def parse_include(rest):
    if not rest or any(part in ("", ".", "..") for part in rest.split("/")):
        raise RenderError("bad include path: %r" % rest)
    return Include(rest)


def parse_for(rest):
    words = rest.split()
    if (len(words) != 3 or words[1] != "in"
            or not NAME_RE.fullmatch(words[0])
            or not NAME_RE.fullmatch(words[2])):
        raise RenderError("bad for: %s" % rest)
    return For(words[0], words[2])


def parse_template(text):
    """Turn template text into a tree of nodes, checking all directives."""
    root = []
    target = root      # list that receives the next node
    open_blocks = []   # (node, list containing it, else already seen)
    for line in re.findall(r"[^\n]*\n|[^\n]+$", text):
        content = line[:-1] if line.endswith("\n") else line
        ending = line[len(content):]
        stripped = content.lstrip(BLANKS)
        indent = content[:len(content) - len(stripped)]
        if not stripped.startswith("%"):
            target.append(Text(content, ending))
            continue
        if stripped.startswith("%%"):
            target.append(Text(indent + stripped[1:], ending))
            continue
        directive = stripped[1:].strip(BLANKS)
        word, *tail = re.split(r"[ \t]+", directive, maxsplit=1)
        rest = tail[0] if tail else ""
        if word in ("if", "for"):
            node = (parse_condition if word == "if" else parse_for)(rest)
            target.append(node)
            open_blocks.append((node, target, False))
            target = node.body
        elif directive == "else":
            if (not open_blocks or not isinstance(open_blocks[-1][0], If)
                    or open_blocks[-1][2]):
                raise RenderError("else in the wrong place")
            node, parent, _ = open_blocks[-1]
            open_blocks[-1] = (node, parent, True)
            target = node.orelse
        elif directive == "end":
            if not open_blocks:
                raise RenderError("surplus end")
            target = open_blocks.pop()[1]
        elif word == "include":
            target.append(parse_include(rest))
        else:
            raise RenderError("unknown directive: %s" % content)
    if open_blocks:
        raise RenderError("missing end")
    return root


class Renderer:
    def __init__(self, root):
        self.root = root
        self.cache = {}
        self.active = []  # real paths of the files being processed

    def render_file(self, relative, variables):
        path = os.path.join(self.root, relative)
        real = os.path.realpath(path)
        if real in self.active:
            raise RenderError("%s includes itself" % relative)
        if real not in self.cache:
            if not os.path.isfile(path):
                raise RenderError("no such file: %s" % relative)
            self.cache[real] = parse_template(decode(read_bytes(path)))
        self.active.append(real)
        output = []
        self.render_nodes(self.cache[real], variables, output)
        self.active.pop()
        return "".join(output)

    def render_nodes(self, nodes, variables, output):
        for node in nodes:
            if isinstance(node, Text):
                output.append(substitute(node.content, variables))
                output.append(node.ending)
            elif isinstance(node, If):
                branch = node.body if holds(node, variables) else node.orelse
                self.render_nodes(branch, variables, output)
            elif isinstance(node, For):
                if node.list_name not in variables:
                    raise RenderError("unknown list %s" % node.list_name)
                for item in as_list(variables[node.list_name]):
                    inner = {**variables, node.name: item}
                    self.render_nodes(node.body, inner, output)
            else:
                included = self.render_file(node.path, variables)
                output.append(included)
                if included and not included.endswith("\n"):
                    output.append("\n")


def holds(node, variables):
    value = variables.get(node.name, "")
    if node.operator == "==":
        return value == node.operand
    if node.operator == "!=":
        return value != node.operand
    truth = value != "" and value.lower() not in FALSE_WORDS
    return truth == (node.operator == "true")


# ----------------------------------------------------------- planning a result

def compile_patterns(patterns):
    """Return a test for "path or file name matches one of the patterns"."""
    wildcards = {"*": ".*", "?": "."}
    compiled = [
        re.compile("".join(wildcards.get(c, re.escape(c)) for c in p), re.S)
        for p in patterns]

    def matches(path):
        name = path.rsplit("/", 1)[-1]
        return any(r.fullmatch(path) or r.fullmatch(name) for r in compiled)

    return matches


def raise_error(error):
    raise error


def source_files(root):
    for folder, _, names in os.walk(root, onerror=raise_error,
                                    followlinks=True):
        for name in names:
            path = os.path.relpath(os.path.join(folder, name), root)
            yield path.replace(os.sep, "/")


def parent_paths(path):
    """For "a/b/c" yield "a" and "a/b"."""
    parts = path.split("/")
    for length in range(1, len(parts)):
        yield "/".join(parts[:length])


def build_outputs(options, variables):
    """Return {output path: content as bytes}."""
    renderer = Renderer(options.templates)
    excluded = compile_patterns(options.exclude)
    outputs = {}
    for source in sorted(source_files(options.templates)):
        if source.rsplit("/", 1)[-1].startswith("_") or excluded(source):
            continue
        target = source
        if source.endswith(options.suffix):
            target = source[:len(source) - len(options.suffix)]
            content = encode(renderer.render_file(source, variables))
        else:
            content = read_bytes(os.path.join(options.templates, source))
        target = substitute(target, variables)
        if any(part in ("", ".", "..") for part in target.split("/")):
            raise RenderError("bad output path: %r" % target)
        if target in outputs:
            raise RenderError("two files produce %s" % target)
        outputs[target] = content
    for target in outputs:
        for parent in parent_paths(target):
            if parent in outputs:
                raise RenderError("%s is both a file and a folder" % parent)
    return outputs


# ------------------------------------------------------------------ the folder

def is_file_like(path):
    return os.path.lexists(path) and not os.path.isdir(path)


def check_folders(options, outputs):
    """Reject an OUT or an output path that cannot be written."""
    templates = os.path.realpath(options.templates)
    out = os.path.realpath(options.out)
    if os.path.commonpath([templates, out]) in (templates, out):
        raise RenderError("OUT and TEMPLATES overlap")
    parts = options.out.split("/")
    for length in range(1, len(parts) + 1):
        prefix = "/".join(parts[:length])
        if prefix and is_file_like(prefix):
            raise RenderError("%s is a file" % prefix)
    for target in outputs:
        if os.path.isdir(os.path.join(options.out, target)):
            raise RenderError("%s is a folder" % target)
        for parent in parent_paths(target):
            if is_file_like(os.path.join(options.out, parent)):
                raise RenderError("%s is a file" % parent)


def existing_files(out, outputs):
    """Paths below OUT. Links to folders are not entered; one that leads to
    no output counts as a file."""
    needed = {parent for target in outputs for parent in parent_paths(target)}
    if not os.path.isdir(out):
        return
    for folder, folders, names in os.walk(out, onerror=raise_error):
        relative = os.path.relpath(folder, out).replace(os.sep, "/")
        prefix = "" if relative == "." else relative + "/"
        for name in names:
            yield prefix + name
        for name in folders:
            if (os.path.islink(os.path.join(folder, name))
                    and prefix + name not in needed):
                yield prefix + name


def plan_changes(options, outputs):
    """Return a sorted list of (path, action)."""
    changes = []
    for target, content in outputs.items():
        path = os.path.join(options.out, target)
        if not os.path.exists(path):
            action = "create"
        elif read_bytes(path) != content:
            action = "update"
        else:
            action = "same"
        changes.append((target, action))
    if options.prune:
        kept = compile_patterns(options.keep)
        changes += [(path, "delete")
                    for path in existing_files(options.out, outputs)
                    if path not in outputs and not kept(path)]
    return sorted(changes)


def remove_empty_folders(root):
    for folder, _, _ in os.walk(root, topdown=False):
        if folder != root and not os.listdir(folder):
            os.rmdir(folder)


def apply_changes(options, outputs, changes):
    os.makedirs(options.out, exist_ok=True)
    for target, action in changes:
        path = os.path.join(options.out, target)
        if action in ("create", "update"):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as handle:
                handle.write(outputs[target])
        elif action == "delete":
            os.remove(path)
    if options.prune:
        remove_empty_folders(options.out)


def report(options, changes):
    counts = dict.fromkeys(("create", "update", "same", "delete"), 0)
    for target, action in changes:
        counts[action] += 1
        if not (options.quiet and action == "same"):
            print(action, target)
    print("created {create}, updated {update}, same {same}, "
          "deleted {delete}".format(**counts))
    return counts


def run(argv):
    options = parse_args(argv)
    if not os.path.isdir(options.templates):
        raise RenderError("%s is not a folder" % options.templates)
    outputs = build_outputs(options, load_variables(options))
    check_folders(options, outputs)
    changes = plan_changes(options, outputs)
    if not options.check:
        apply_changes(options, outputs, changes)
    counts = report(options, changes)
    changed = counts["create"] + counts["update"] + counts["delete"]
    return 1 if options.check and changed else 0


def main():
    sys.stdout.reconfigure(errors="surrogateescape")
    sys.stderr.reconfigure(errors="backslashreplace")
    try:
        return run(sys.argv[1:])
    except (RenderError, OSError) as error:
        print("render.py: %s" % error, file=sys.stderr)
    except RecursionError:
        print("render.py: nesting is too deep", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
