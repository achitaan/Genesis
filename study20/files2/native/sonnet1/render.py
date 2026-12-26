#!/usr/bin/env python3
"""render.py - make configuration files from templates and settings.

Usage: render.py TEMPLATES OUT [options]

The run has two phases. First everything is worked out in memory (settings,
templates, checks); any error there ends the program with status 2 before a
file is touched. Then the changes are reported and, without --check, made.
"""

import os
import re
import sys

BLANKS = " \t"
NAME_PATTERN = r"[A-Za-z_][A-Za-z0-9_.\-]*"
NAME_RE = re.compile(NAME_PATTERN)
REFERENCE_RE = re.compile(r"\$\{(" + NAME_PATTERN + r")\}")
COMPARISON_RE = re.compile(r"(" + NAME_PATTERN + r")[ \t]*(==|!=)(.*)")
TEXT_FILTER_RE = re.compile(r'(join|default)[ \t]+"([^"]*)"')
FALSE_WORDS = ["", "0", "no", "off", "false"]


class RenderError(Exception):
    pass


def is_name(text):
    return NAME_RE.fullmatch(text) is not None


def read_file(path):
    """Read a file; latin-1 keeps every byte as it is."""
    with open(path, "rb") as handle:
        return handle.read().decode("latin-1")


def split_lines(text):
    """Split into lines; the second result says if the last line has its LF."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
        return lines, True
    return lines, False


# ---------------------------------------------------------------- arguments

class Options:
    def __init__(self):
        self.templates = ""
        self.out = ""
        self.vars_files = []
        self.profile = ""
        self.has_profile = False
        self.settings = []
        self.suffix = ".tmpl"
        self.excludes = []
        self.keeps = []
        self.prune = False
        self.check = False
        self.quiet = False


def parse_arguments(argv):
    if len(argv) < 2 or argv[0].startswith("--") or argv[1].startswith("--"):
        raise RenderError("usage: render.py TEMPLATES OUT [options]")
    options = Options()
    options.templates = argv[0]
    options.out = argv[1]
    index = 2
    while index < len(argv):
        option = argv[index]
        index += 1
        if option == "--prune":
            options.prune = True
        elif option == "--check":
            options.check = True
        elif option == "--quiet":
            options.quiet = True
        elif option in ["--vars", "--profile", "--set", "--suffix", "--exclude", "--keep"]:
            if index >= len(argv):
                raise RenderError("missing value for " + option)
            value = argv[index]
            index += 1
            if option == "--vars":
                options.vars_files.append(value)
            elif option == "--profile":
                options.profile = value
                options.has_profile = True
            elif option == "--set":
                options.settings.append(value)
            elif option == "--suffix":
                options.suffix = value
            elif option == "--exclude":
                options.excludes.append(value)
            else:
                options.keeps.append(value)
        else:
            raise RenderError("unknown option " + option)
    return options


# ----------------------------------------------------------------- settings

def parse_settings(path, common, sections):
    """Add the settings of one file to `common` and `sections`."""
    lines, _ = split_lines(read_file(path))
    current = common
    for number, raw in enumerate(lines):
        line = raw.strip(BLANKS)
        if line == "" or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]") and is_name(line[1:-1]):
            name = line[1:-1]
            if name not in sections:
                sections[name] = {}
            current = sections[name]
            continue
        key, separator, value = line.partition("=")
        key = key.strip(BLANKS)
        value = value.strip(BLANKS)
        if separator == "" or not is_name(key):
            raise RenderError(path + ": bad line " + str(number + 1))
        if len(value) >= 2 and value.startswith('"') and value.endswith('"'):
            value = value[1:-1]
        current[key] = value


def expand(name, raw, done, active):
    """Value of `name` with all ${KEY} references replaced."""
    if name in done:
        return done[name]
    if name not in raw:
        raise RenderError("unknown variable " + name)
    if name in active:
        raise RenderError("variable refers to itself: " + name)
    active.add(name)
    value = raw[name]
    pieces = []
    position = 0
    for match in REFERENCE_RE.finditer(value):
        pieces.append(value[position:match.start()])
        pieces.append(expand(match.group(1), raw, done, active))
        position = match.end()
    pieces.append(value[position:])
    active.remove(name)
    done[name] = "".join(pieces)
    return done[name]


def load_variables(options):
    common = {}
    sections = {}
    for path in options.vars_files:
        parse_settings(path, common, sections)
    raw = dict(common)
    if options.has_profile:
        if options.profile not in sections:
            raise RenderError("no section [" + options.profile + "]")
        raw.update(sections[options.profile])
    for setting in options.settings:
        key, separator, value = setting.partition("=")
        if separator == "" or not is_name(key):
            raise RenderError("bad --set " + setting)
        raw[key] = value
    done = {}
    for name in raw:
        expand(name, raw, done, set())
    return done


def list_items(value):
    items = []
    for part in value.split(","):
        item = part.strip(BLANKS)
        if item != "":
            items.append(item)
    return items


# ------------------------------------------------------------- placeholders

def evaluate_placeholder(inner, scope):
    """The text for one placeholder; `inner` is what stands between {{ }}."""
    parts = inner.split("|")
    name = parts[0].strip(BLANKS)
    if not is_name(name):
        raise RenderError("bad placeholder: " + inner)
    filters = []
    for part in parts[1:]:
        text = part.strip(BLANKS)
        match = TEXT_FILTER_RE.fullmatch(text)
        if match is not None and "}" not in match.group(2):
            filters.append((match.group(1), match.group(2)))
        elif text in ["upper", "lower", "quote"]:
            filters.append((text, ""))
        else:
            raise RenderError("bad filter: " + inner)

    known = name in scope
    if not known and (len(filters) == 0 or filters[0][0] != "default"):
        raise RenderError("unknown variable " + name)
    value = scope.get(name, "")
    for kind, argument in filters:
        if kind == "upper":
            value = value.upper()
        elif kind == "lower":
            value = value.lower()
        elif kind == "quote":
            value = '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
        elif kind == "join":
            value = argument.join(list_items(value))
        elif value == "":
            value = argument
    return value


def substitute(line, scope):
    pieces = []
    position = 0
    while True:
        start = line.find("{{", position)
        if start < 0:
            break
        end = line.find("}}", start + 2)
        if end < 0:
            raise RenderError("{{ without }}: " + line)
        pieces.append(line[position:start])
        pieces.append(evaluate_placeholder(line[start + 2:end], scope))
        position = end + 2
    pieces.append(line[position:])
    return "".join(pieces)


# ---------------------------------------------------------------- templates

class Node:
    """One element of a parsed template.

    kind is "text", "if", "for" or "include". `name` is the variable of an if
    or for, or the path of an include; `argument` is the compared text of an
    if, or the list of a for; `test` is "true", "not", "==" or "!=".
    """

    def __init__(self, kind, name, argument, test):
        self.kind = kind
        self.name = name
        self.argument = argument
        self.test = test
        self.body = []
        self.other = []
        self.has_else = False


def normalize_include(path):
    parts = path.split("/")
    if parts[0] == "" or parts[-1] == "" or "." in parts or ".." in parts:
        raise RenderError("bad include path " + path)
    return "/".join([part for part in parts if part != ""])


def parse_directive(text):
    """Make the node for an if, for or include directive."""
    words = text.replace("\t", " ").split(" ")
    words = [word for word in words if word != ""]
    if len(words) == 0:
        raise RenderError("empty directive")
    command = words[0]
    if command == "include" and len(words) == 2:
        return Node("include", normalize_include(words[1]), "", "")
    if command == "for" and len(words) == 4 and words[2] == "in":
        if is_name(words[1]) and is_name(words[3]):
            return Node("for", words[1], words[3], "")
    if command == "if" and len(words) >= 2:
        rest = text[2:].strip(BLANKS)
        match = COMPARISON_RE.fullmatch(rest)
        if match is not None and match.group(1) != "not":
            return Node("if", match.group(1), match.group(3).strip(BLANKS), match.group(2))
        if len(words) == 2 and words[1] != "not" and is_name(words[1]):
            return Node("if", words[1], "", "true")
        if len(words) == 3 and words[1] == "not" and words[2] != "not" and is_name(words[2]):
            return Node("if", words[2], "", "not")
    raise RenderError("bad directive: " + text)


def parse_template(text):
    lines, last_has_lf = split_lines(text)
    root = Node("if", "", "", "")
    open_blocks = [root]
    target = root.body
    for number, line in enumerate(lines):
        stripped = line.lstrip(BLANKS)
        if stripped.startswith("%") and not stripped.startswith("%%"):
            directive = stripped[1:].strip(BLANKS)
            if directive == "end":
                if len(open_blocks) == 1:
                    raise RenderError("surplus end")
                open_blocks.pop()
                block = open_blocks[-1]
                target = block.other if block.has_else else block.body
            elif directive == "else":
                block = open_blocks[-1]
                if len(open_blocks) == 1 or block.kind != "if" or block.has_else:
                    raise RenderError("else in the wrong place")
                block.has_else = True
                target = block.other
            else:
                node = parse_directive(directive)
                target.append(node)
                if node.kind != "include":
                    open_blocks.append(node)
                    target = node.body
        else:
            if stripped.startswith("%%"):
                line = line[:len(line) - len(stripped)] + stripped[1:]
            ending = "\n"
            if number == len(lines) - 1 and not last_has_lf:
                ending = ""
            target.append(Node("text", line, ending, ""))
    if len(open_blocks) != 1:
        raise RenderError("missing end")
    return root.body


def condition_holds(node, scope):
    value = scope.get(node.name, "")
    if node.test == "==":
        return value == node.argument
    if node.test == "!=":
        return value != node.argument
    truth = value.lower() not in FALSE_WORDS
    if node.test == "not":
        return not truth
    return truth


class Renderer:
    def __init__(self, root):
        self.root = root
        self.active = []

    def render_file(self, relative, scope):
        """The text a template file produces with the variables in `scope`."""
        if relative in self.active:
            raise RenderError("file includes itself: " + relative)
        path = os.path.join(self.root, relative)
        if not os.path.isfile(path):
            raise RenderError("missing file " + relative)
        nodes = parse_template(read_file(path))
        self.active.append(relative)
        output = []
        self.render_nodes(nodes, scope, output)
        self.active.pop()
        return "".join(output)

    def render_nodes(self, nodes, scope, output):
        for node in nodes:
            if node.kind == "text":
                output.append(substitute(node.name, scope) + node.argument)
            elif node.kind == "if":
                if condition_holds(node, scope):
                    self.render_nodes(node.body, scope, output)
                else:
                    self.render_nodes(node.other, scope, output)
            elif node.kind == "for":
                if node.argument not in scope:
                    raise RenderError("unknown list " + node.argument)
                for item in list_items(scope[node.argument]):
                    inner = dict(scope)
                    inner[node.name] = item
                    self.render_nodes(node.body, inner, output)
            else:
                text = self.render_file(node.name, scope)
                if text != "" and not text.endswith("\n"):
                    text += "\n"
                output.append(text)


# ------------------------------------------------------------------ outputs

def matches(path, patterns):
    """Does a pattern fit the whole path or the whole file name?"""
    name = path.split("/")[-1]
    for pattern in patterns:
        pieces = []
        for char in pattern:
            if char == "*":
                pieces.append(".*")
            elif char == "?":
                pieces.append(".")
            else:
                pieces.append(re.escape(char))
        regex = re.compile("".join(pieces), re.DOTALL)
        if regex.fullmatch(path) is not None or regex.fullmatch(name) is not None:
            return True
    return False


def list_files(root):
    """All files below `root`, as sorted paths relative to it."""
    found = []
    for folder, _, names in os.walk(root):
        for name in names:
            relative = os.path.relpath(os.path.join(folder, name), root)
            found.append(relative.replace(os.sep, "/"))
    found.sort()
    return found


def output_path(relative, variables):
    path = substitute(relative, variables)
    for part in path.split("/"):
        if part in ["", ".", ".."]:
            raise RenderError("bad output path from " + relative)
    return path


def parent_paths(path):
    """The folders above `path`: "a/b/c" gives "a" and "a/b"."""
    parts = path.split("/")
    return ["/".join(parts[:count]) for count in range(1, len(parts))]


def build_outputs(options, variables):
    """Map every output path to the content it must get."""
    outputs = {}
    renderer = Renderer(options.templates)
    suffix = options.suffix
    for relative in list_files(options.templates):
        name = relative.split("/")[-1]
        if name.startswith("_") or matches(relative, options.excludes):
            continue
        if name.endswith(suffix):
            stem = relative[:len(relative) - len(suffix)]
            path = output_path(stem, variables)
            content = renderer.render_file(relative, variables)
        else:
            path = output_path(relative, variables)
            content = read_file(os.path.join(options.templates, relative))
        if path in outputs:
            raise RenderError("two files make " + path)
        outputs[path] = content
    for path in outputs:
        for parent in parent_paths(path):
            if parent in outputs:
                raise RenderError(parent + " is both a file and a folder")
    return outputs


def check_folders(options):
    if not os.path.isdir(options.templates):
        raise RenderError("no such folder: " + options.templates)
    if options.out == "":
        raise RenderError("OUT is empty")
    current = os.path.abspath(options.out)
    while True:
        if os.path.exists(current) and not os.path.isdir(current):
            raise RenderError(current + " is a file")
        above = os.path.dirname(current)
        if above == current:
            break
        current = above
    templates = os.path.realpath(options.templates).rstrip("/") + "/"
    out = os.path.realpath(options.out).rstrip("/") + "/"
    if out.startswith(templates) or templates.startswith(out):
        raise RenderError("OUT and TEMPLATES overlap")


def check_targets(out, outputs):
    for path in outputs:
        if os.path.isdir(os.path.join(out, path)):
            raise RenderError(path + " is a folder")
        for parent in parent_paths(path):
            full = os.path.join(out, parent)
            if os.path.exists(full) and not os.path.isdir(full):
                raise RenderError(parent + " is a file")


def plan_actions(options, outputs):
    """Map every path below OUT that is reported to what happens with it."""
    actions = {}
    for path in outputs:
        target = os.path.join(options.out, path)
        if not os.path.exists(target):
            actions[path] = "create"
        elif read_file(target) == outputs[path]:
            actions[path] = "same"
        else:
            actions[path] = "update"
    if options.prune and os.path.isdir(options.out):
        for path in list_files(options.out):
            if path not in outputs and not matches(path, options.keeps):
                actions[path] = "delete"
    return actions


def remove_empty_folders(root):
    folders = [folder for folder, _, _ in os.walk(root) if folder != root]
    folders.sort(key=len, reverse=True)
    for folder in folders:
        if not os.path.islink(folder) and len(os.listdir(folder)) == 0:
            os.rmdir(folder)


def apply_actions(options, outputs, actions):
    for path in actions:
        if actions[path] == "delete":
            os.remove(os.path.join(options.out, path))
    if options.prune and os.path.isdir(options.out):
        remove_empty_folders(options.out)
    for path in actions:
        if actions[path] == "create" or actions[path] == "update":
            target = os.path.join(options.out, path)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as handle:
                handle.write(outputs[path].encode("latin-1", "replace"))


def run(argv):
    options = parse_arguments(argv)
    check_folders(options)
    variables = load_variables(options)
    outputs = build_outputs(options, variables)
    check_targets(options.out, outputs)
    actions = plan_actions(options, outputs)
    if not options.check:
        apply_actions(options, outputs, actions)

    counts = {"create": 0, "update": 0, "same": 0, "delete": 0}
    for path in sorted(actions):
        action = actions[path]
        counts[action] += 1
        if not (options.quiet and action == "same"):
            print(action + " " + path)
    print("created " + str(counts["create"]) + ", updated " + str(counts["update"])
          + ", same " + str(counts["same"]) + ", deleted " + str(counts["delete"]))
    changes = counts["create"] + counts["update"] + counts["delete"]
    if options.check and changes > 0:
        return 1
    return 0


def main():
    try:
        status = run(sys.argv[1:])
    except (RenderError, OSError, RecursionError) as error:
        sys.stderr.write("render.py: " + str(error) + "\n")
        status = 2
    sys.exit(status)


if __name__ == "__main__":
    main()
