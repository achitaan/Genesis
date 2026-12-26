"""Make configuration files from templates and settings."""
import argparse
import os
import re
import sys

NAME = r"[A-Za-z_][A-Za-z0-9_.-]*"
NAME_RE = re.compile(NAME)
SECTION_RE = re.compile(r"\[(%s)\]" % NAME)
REFERENCE_RE = re.compile(r"\$\{(%s)\}" % NAME)
FILTER = r'(?:upper|lower|quote|(?:join|default)[ \t]+"[^"|}]*")'
EXPRESSION_RE = re.compile(
    r"[ \t]*(%s)[ \t]*((?:\|[ \t]*%s[ \t]*)*)" % (NAME, FILTER))
FILTER_RE = re.compile(r'(upper|lower|quote|join|default)(?:[ \t]+"([^"]*)")?')
IF_RE = re.compile(r"if[ \t]+(?:(not)[ \t]+)?(%s)" % NAME)
COMPARE_RE = re.compile(r"if[ \t]+(%s)[ \t]*(==|!=)[ \t]*(.*)" % NAME)
FOR_RE = re.compile(r"for[ \t]+(%s)[ \t]+in[ \t]+(%s)" % (NAME, NAME))
INCLUDE_RE = re.compile(r"include[ \t]+(.+)")
BLANKS = " \t"
FALSE_WORDS = ("", "0", "no", "off", "false")


class Failure(Exception):
    """Any error that ends the run with status 2."""


# ---------------------------------------------------------------- files

def read_text(path):
    try:
        with open(path, encoding="ascii", newline="") as handle:
            return handle.read()
    except (OSError, UnicodeError) as error:
        raise Failure("cannot read %s: %s" % (path, error))


def split_lines(text):
    """Lines with their LF (only LF ends a line)."""
    return re.findall(r"[^\n]*\n|[^\n]+", text)


def files_below(folder):
    found = []
    for where, _, names in os.walk(folder):
        for name in names:
            found.append(os.path.relpath(os.path.join(where, name), folder))
    return sorted(found)


def matches(path, patterns):
    for pattern in patterns:
        parts = {"*": ".*", "?": "."}
        regex = "".join(parts.get(c, re.escape(c)) for c in pattern)
        for text in (path, path.rsplit("/", 1)[-1]):
            if re.fullmatch(regex, text, re.DOTALL):
                return True
    return False


# ------------------------------------------------------------- settings

def parse_settings(path):
    """Return {section: {key: value}}; common settings are under None."""
    sections = {None: {}}
    current = sections[None]
    for number, line in enumerate(read_text(path).split("\n"), 1):
        line = line.strip(BLANKS)
        if not line or line[0] in "#;":
            continue
        section = SECTION_RE.fullmatch(line)
        if section:
            current = sections.setdefault(section.group(1), {})
            continue
        key, equals, value = line.partition("=")
        key, value = key.strip(BLANKS), value.strip(BLANKS)
        if not equals or not NAME_RE.fullmatch(key):
            raise Failure("%s:%d: not a setting" % (path, number))
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1]
        current[key] = value
    return sections


def load_variables(files, profile, assignments):
    parsed = [parse_settings(path) for path in files]
    values = {}
    for sections in parsed:
        values.update(sections[None])
    if profile is not None:
        chosen = [s[profile] for s in parsed if profile in s]
        if not chosen:
            raise Failure("no section [%s]" % profile)
        for section in chosen:
            values.update(section)
    for text in assignments:
        key, equals, value = text.partition("=")
        if not equals or not NAME_RE.fullmatch(key):
            raise Failure("bad --set %s" % text)
        values[key] = value
    return resolve_references(values)


def resolve_references(values):
    done = {}

    def resolve(key, active):
        if key in done:
            return done[key]
        if key not in values:
            raise Failure("unknown variable %s" % key)
        if key in active:
            raise Failure("variable %s refers to itself" % key)
        done[key] = REFERENCE_RE.sub(
            lambda m: resolve(m.group(1), active + [key]), values[key])
        return done[key]

    return {key: resolve(key, []) for key in values}


def as_list(value):
    items = (item.strip(BLANKS) for item in value.split(","))
    return [item for item in items if item]


# ------------------------------------------------------------ templates

def apply_filter(name, text, value):
    if name == "default":
        return value or text
    if name == "upper":
        return value.upper()
    if name == "lower":
        return value.lower()
    if name == "join":
        return text.join(as_list(value))
    return '"%s"' % value.replace("\\", "\\\\").replace('"', '\\"')


def evaluate(expression, variables):
    match = EXPRESSION_RE.fullmatch(expression)
    if not match:
        raise Failure("bad placeholder {{%s}}" % expression)
    name = match.group(1)
    filters = FILTER_RE.findall(match.group(2))
    value = variables.get(name)
    if value is None:
        if not filters or filters[0][0] != "default":
            raise Failure("unknown variable %s" % name)
        value = ""
    for filter_name, text in filters:
        value = apply_filter(filter_name, text, value)
    return value


def fill(line, variables):
    """Replace the placeholders of one line."""
    result = []
    position = 0
    while True:
        start = line.find("{{", position)
        if start < 0:
            return "".join(result) + line[position:]
        end = line.find("}}", start + 2)
        if end < 0:
            raise Failure("placeholder without end: %s" % line)
        result.append(line[position:start])
        result.append(evaluate(line[start + 2:end], variables))
        position = end + 2


class Block:
    """An if or for directive with its lines."""

    def __init__(self, kind, details):
        self.kind = kind
        self.details = details
        self.body = []
        self.other = None  # the else part


def parse_template(text, path):
    """Return a list of nodes: str (text line), Block or ("include", path)."""
    root = []
    target = root
    stack = []  # (block, list to go back to)
    for number, line in enumerate(split_lines(text), 1):
        stripped = line.strip(" \t\n")
        if not stripped.startswith("%"):
            target.append(line)
            continue
        if stripped.startswith("%%"):
            target.append(line.replace("%", "", 1))
            continue
        words = stripped[1:].strip(BLANKS)
        block = parse_block_start(words)
        include = INCLUDE_RE.fullmatch(words)
        if block:
            target.append(block)
            stack.append((block, target))
            target = block.body
        elif include:
            target.append(("include", include.group(1)))
        elif words == "end" and stack:
            target = stack.pop()[1]
        elif (words == "else" and stack and stack[-1][0].kind == "if"
              and stack[-1][0].other is None):
            target = stack[-1][0].other = []
        else:
            raise Failure("%s:%d: bad directive" % (path, number))
    if stack:
        raise Failure("%s: end is missing" % path)
    return root


def parse_block_start(words):
    match = IF_RE.fullmatch(words)
    if match and match.group(2) != "not":
        operator = "false" if match.group(1) else "true"
        return Block("if", (match.group(2), operator, ""))
    match = COMPARE_RE.fullmatch(words)
    if match and match.group(1) != "not":
        return Block("if", match.groups())
    match = FOR_RE.fullmatch(words)
    if match:
        return Block("for", match.groups())
    return None


def is_true(details, variables):
    name, operator, text = details
    value = variables.get(name, "")
    if operator in ("==", "!="):
        return (value == text) == (operator == "==")
    return (value.lower() not in FALSE_WORDS) == (operator == "true")


class Renderer:
    def __init__(self, folder):
        self.folder = folder
        self.parsed = {}

    def render(self, path, variables, active=()):
        if path in active:
            raise Failure("%s includes itself" % path)
        if path not in self.parsed:
            text = read_text(os.path.join(self.folder, path))
            self.parsed[path] = parse_template(text, path)
        output = []
        self.run(self.parsed[path], variables, active + (path,), output)
        return "".join(output)

    def run(self, nodes, variables, active, output):
        for node in nodes:
            if isinstance(node, str):
                output.append(fill(node, variables))
            elif isinstance(node, tuple):
                output.append(self.include(node[1], variables, active))
            elif node.kind == "if":
                chosen = node.body
                if not is_true(node.details, variables):
                    chosen = node.other or []
                self.run(chosen, variables, active, output)
            else:
                name, source = node.details
                if source not in variables:
                    raise Failure("unknown variable %s" % source)
                for item in as_list(variables[source]):
                    inner = dict(variables)
                    inner[name] = item
                    self.run(node.body, inner, active, output)

    def include(self, path, variables, active):
        if any(part in ("", ".", "..") for part in path.split("/")):
            raise Failure("bad include path %s" % path)
        text = self.render(path, variables, active)
        if text and not text.endswith("\n"):
            text += "\n"
        return text


# --------------------------------------------------------------- output

def produce(options, variables):
    """Return {output path: text} for all files of the template folder."""
    renderer = Renderer(options.templates)
    result = {}
    for path in files_below(options.templates):
        if path.rsplit("/", 1)[-1].startswith("_"):
            continue
        if matches(path, options.exclude):
            continue
        target = path
        if path.endswith(options.suffix):
            target = path[:len(path) - len(options.suffix)]
            text = renderer.render(path, variables)
        else:
            text = read_text(os.path.join(options.templates, path))
        target = fill(target, variables)
        if any(part in ("", ".", "..") for part in target.split("/")):
            raise Failure("bad output path '%s'" % target)
        if target in result:
            raise Failure("two files produce %s" % target)
        result[target] = text
    for target in result:
        for parent in parents(target):
            if parent in result:
                raise Failure("%s is a file and a folder" % parent)
    return result


def parents(path):
    parts = path.split("/")
    return ["/".join(parts[:n]) for n in range(1, len(parts))]


def check_folders(templates, out):
    if not os.path.isdir(templates):
        raise Failure("%s is not a folder" % templates)
    source, target = os.path.abspath(templates), os.path.abspath(out)
    if os.path.commonpath([source, target]) in (source, target):
        raise Failure("the folders overlap")
    place = target
    while not os.path.isdir(place):
        if os.path.lexists(place):
            raise Failure("%s is not a folder" % place)
        place = os.path.dirname(place)


def plan_changes(options, produced):
    """Return a sorted list of (path, action)."""
    actions = {}
    for path, text in produced.items():
        full = os.path.join(options.out, path)
        if os.path.isdir(full):
            raise Failure("%s is a folder" % full)
        for parent in parents(path):
            if os.path.isfile(os.path.join(options.out, parent)):
                raise Failure("%s is not a folder" % parent)
        if not os.path.exists(full):
            actions[path] = "create"
        elif open(full, "rb").read() == text.encode("ascii"):
            actions[path] = "same"
        else:
            actions[path] = "update"
    if options.prune:
        for path in files_below(options.out):
            if path not in produced and not matches(path, options.keep):
                actions[path] = "delete"
    return sorted(actions.items())


def carry_out(options, produced, changes):
    os.makedirs(options.out, exist_ok=True)
    for path, action in changes:
        full = os.path.join(options.out, path)
        if action == "delete":
            os.remove(full)
        elif action != "same":
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="ascii", newline="") as handle:
                handle.write(produced[path])
    if options.prune:
        for where, _, _ in os.walk(options.out, topdown=False):
            if where != options.out and not os.listdir(where):
                os.rmdir(where)


def parse_arguments():
    parser = argparse.ArgumentParser(prog="render.py", allow_abbrev=False)
    parser.add_argument("templates")
    parser.add_argument("out")
    parser.add_argument("--vars", action="append", default=[])
    parser.add_argument("--profile")
    parser.add_argument("--set", action="append", default=[])
    parser.add_argument("--suffix", default=".tmpl")
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--prune", action="store_true")
    parser.add_argument("--keep", action="append", default=[])
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    return parser.parse_args()


def main():
    options = parse_arguments()
    try:
        check_folders(options.templates, options.out)
        variables = load_variables(options.vars, options.profile, options.set)
        produced = produce(options, variables)
        changes = plan_changes(options, produced)
    except Failure as failure:
        print("render.py: %s" % failure, file=sys.stderr)
        return 2
    if not options.check:
        carry_out(options, produced, changes)
    counts = {"create": 0, "update": 0, "same": 0, "delete": 0}
    for path, action in changes:
        counts[action] += 1
        if action != "same" or not options.quiet:
            print(action, path)
    print("created %(create)d, updated %(update)d, same %(same)d, "
          "deleted %(delete)d" % counts)
    changed = len(changes) - counts["same"]
    return 1 if options.check and changed else 0


if __name__ == "__main__":
    sys.exit(main())
