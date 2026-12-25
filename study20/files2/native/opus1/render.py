"""render.py - make configuration files from templates and settings."""

import os
import sys
from dataclasses import dataclass, field

BLANKS = " \t"
LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
NAME_START = LETTERS + "_"
NAME_CHARS = NAME_START + "0123456789.-"
FALSE_VALUES = ["", "0", "no", "off", "false"]


class RenderError(Exception):
    """An error that ends the program with status 2."""


# ---------------------------------------------------------------- general helpers


def name_length(text: str) -> int:
    """Length of the longest valid name at the beginning of text (0: none)."""
    if text == "" or text[0] not in NAME_START:
        return 0
    length = 1
    while length < len(text) and text[length] in NAME_CHARS:
        length += 1
    return length


def is_name(text: str) -> bool:
    return text != "" and name_length(text) == len(text)


def split_words(text: str) -> list[str]:
    """The parts of text between blanks."""
    return [word for word in text.replace("\t", " ").split(" ") if word != ""]


def split_list(value: str) -> list[str]:
    """The items of a variable that is used as a list."""
    items: list[str] = []
    for part in value.split(","):
        item = part.strip(BLANKS)
        if item != "":
            items.append(item)
    return items


def fits(pattern: str, text: str) -> bool:
    """True if the pattern with * and ? fits the whole text."""
    p = 0
    t = 0
    star = -1  # place of the last "*" in the pattern
    resume = 0  # where the text after that "*" is tried next
    while t < len(text):
        if p < len(pattern) and pattern[p] == "*":
            star = p
            resume = t
            p += 1
        elif p < len(pattern) and (pattern[p] == "?" or pattern[p] == text[t]):
            p += 1
            t += 1
        elif star >= 0:
            resume += 1
            t = resume
            p = star + 1
        else:
            return False
    while p < len(pattern) and pattern[p] == "*":
        p += 1
    return p == len(pattern)


def file_name(path: str) -> str:
    return path.split("/")[-1]


def fits_any(patterns: list[str], path: str) -> bool:
    """True if a pattern fits the path or its file name."""
    for pattern in patterns:
        if fits(pattern, path) or fits(pattern, file_name(path)):
            return True
    return False


def folders_above(path: str) -> list[str]:
    """The folders in a relative path, outermost first: a/b/c gives a, a/b."""
    parts = path.split("/")
    return ["/".join(parts[:count]) for count in range(1, len(parts))]


def read_file(path: str) -> str:
    with open(path, "r", newline="") as stream:
        return stream.read()


def write_file(path: str, text: str) -> None:
    with open(path, "w", newline="") as stream:
        stream.write(text)


def list_files(folder: str, prefix: str = "") -> list[str]:
    """Paths of all files below the folder, relative to it."""
    paths: list[str] = []
    for name in os.listdir(folder):
        full = os.path.join(folder, name)
        if os.path.isdir(full):
            paths.extend(list_files(full, prefix + name + "/"))
        else:
            paths.append(prefix + name)
    return paths


# ---------------------------------------------------------------- command line


@dataclass
class Options:
    templates: str
    out: str
    settings_files: list[str] = field(default_factory=list)
    has_profile: bool = False
    profile: str = ""
    assignments: list[str] = field(default_factory=list)
    suffix: str = ".tmpl"
    exclude: list[str] = field(default_factory=list)
    prune: bool = False
    keep: list[str] = field(default_factory=list)
    check: bool = False
    quiet: bool = False


def parse_arguments(args: list[str]) -> Options:
    if len(args) < 2 or args[0].startswith("--") or args[1].startswith("--"):
        raise RenderError("usage: render.py TEMPLATES OUT [options]")
    options = Options(args[0], args[1])
    index = 2
    while index < len(args):
        option = args[index]
        index += 1
        if option == "--prune":
            options.prune = True
        elif option == "--check":
            options.check = True
        elif option == "--quiet":
            options.quiet = True
        elif option in ("--vars", "--profile", "--set", "--suffix", "--exclude", "--keep"):
            if index == len(args):
                raise RenderError("missing value after " + option)
            set_option(options, option, args[index])
            index += 1
        else:
            raise RenderError("unknown option: " + option)
    return options


def set_option(options: Options, option: str, value: str) -> None:
    if option == "--vars":
        options.settings_files.append(value)
    elif option == "--profile":
        options.has_profile = True
        options.profile = value
    elif option == "--set":
        options.assignments.append(value)
    elif option == "--suffix":
        options.suffix = value
    elif option == "--exclude":
        options.exclude.append(value)
    else:
        options.keep.append(value)


# ---------------------------------------------------------------- settings


@dataclass
class Setting:
    section: str  # empty for the common settings
    key: str
    value: str


@dataclass
class SettingsFile:
    sections: list[str]
    settings: list[Setting]


def parse_settings(path: str) -> SettingsFile:
    if not os.path.isfile(path):
        raise RenderError("settings file not found: " + path)
    result = SettingsFile([], [])
    section = ""
    number = 0
    for raw in read_file(path).split("\n"):
        number += 1
        line = raw.strip(BLANKS)
        if line == "" or line[0] == "#" or line[0] == ";":
            continue
        place = path + ":" + str(number) + ": "
        if line[0] == "[":
            section = line[1:-1]
            if line[-1] != "]" or not is_name(section):
                raise RenderError(place + "bad section line")
            result.sections.append(section)
            continue
        equals = line.find("=")
        if equals < 0:
            raise RenderError(place + "bad line")
        key = line[:equals].strip(BLANKS)
        if not is_name(key):
            raise RenderError(place + "bad key")
        value = line[equals + 1:].strip(BLANKS)
        if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
            value = value[1:-1]
        result.settings.append(Setting(section, key, value))
    return result


def collect_values(options: Options) -> dict[str, str]:
    """The values of all variables, before references are replaced."""
    files = [parse_settings(path) for path in options.settings_files]
    values: dict[str, str] = {}
    for settings_file in files:
        for setting in settings_file.settings:
            if setting.section == "":
                values[setting.key] = setting.value
    if options.has_profile:
        found = False
        for settings_file in files:
            if options.profile in settings_file.sections:
                found = True
            for setting in settings_file.settings:
                if setting.section != "" and setting.section == options.profile:
                    values[setting.key] = setting.value
        if not found:
            raise RenderError("no section for profile: " + options.profile)
    for assignment in options.assignments:
        equals = assignment.find("=")
        if equals < 0 or not is_name(assignment[:equals]):
            raise RenderError("bad --set: " + assignment)
        values[assignment[:equals]] = assignment[equals + 1:]
    return values


class Resolver:
    """Replaces the references ${KEY} in the values of variables."""

    def __init__(self, values: dict[str, str]) -> None:
        self.values = values
        self.resolved: dict[str, str] = {}
        self.active: list[str] = []

    def resolve_all(self) -> dict[str, str]:
        for key in self.values:
            self.resolve(key)
        return self.resolved

    def resolve(self, key: str) -> str:
        if key in self.resolved:
            return self.resolved[key]
        if key not in self.values:
            raise RenderError("reference to unknown variable: " + key)
        if key in self.active:
            raise RenderError("variable refers to itself: " + key)
        self.active.append(key)
        text = self.expand(self.values[key])
        self.active.pop()
        self.resolved[key] = text
        return text

    def expand(self, value: str) -> str:
        pieces: list[str] = []
        position = 0
        while True:
            start = value.find("${", position)
            if start < 0:
                pieces.append(value[position:])
                return "".join(pieces)
            pieces.append(value[position:start])
            name_start = start + 2
            name_end = name_start + name_length(value[name_start:])
            if name_end > name_start and value[name_end:name_end + 1] == "}":
                pieces.append(self.resolve(value[name_start:name_end]))
                position = name_end + 1
            else:
                pieces.append("$")
                position = start + 1


# ---------------------------------------------------------------- placeholders


def quoted_argument(text: str) -> str:
    """TEXT of a filter argument written as "TEXT"."""
    if len(text) < 2 or text[0] != '"' or text[-1] != '"':
        raise RenderError("bad filter argument: " + text)
    inner = text[1:-1]
    if '"' in inner or "}" in inner:
        raise RenderError("bad filter argument: " + text)
    return inner


def apply_filter(name: str, argument: str, value: str) -> str:
    """Apply one filter; argument is what follows the name, without blanks around it."""
    if name == "join":
        return quoted_argument(argument).join(split_list(value))
    if name == "default":
        replacement = quoted_argument(argument)
        return replacement if value == "" else value
    if argument == "":
        if name == "upper":
            return value.upper()
        if name == "lower":
            return value.lower()
        if name == "quote":
            return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    raise RenderError("bad filter: " + name + " " + argument)


def evaluate_placeholder(content: str, variables: dict[str, str]) -> str:
    """The value for the text between {{ and }}."""
    parts = [part.strip(BLANKS) for part in content.split("|")]
    name = parts[0]
    if not is_name(name):
        raise RenderError("bad placeholder: {{" + content + "}}")
    known = name in variables
    value = variables[name] if known else ""
    for part in parts[1:]:
        length = name_length(part)
        filter_name = part[:length]
        rest = part[length:]
        if rest != "" and rest[0] not in BLANKS:
            raise RenderError("bad filter: " + part)
        if not known and filter_name != "default":
            break
        value = apply_filter(filter_name, rest.strip(BLANKS), value)
        known = True
    if not known:
        raise RenderError("unknown variable: " + name)
    return value


def fill_in(text: str, variables: dict[str, str]) -> str:
    """Replace the placeholders of one line."""
    pieces: list[str] = []
    position = 0
    while True:
        start = text.find("{{", position)
        if start < 0:
            pieces.append(text[position:])
            return "".join(pieces)
        end = text.find("}}", start + 2)
        if end < 0:
            raise RenderError("{{ without }}: " + text)
        pieces.append(text[position:start])
        pieces.append(evaluate_placeholder(text[start + 2:end], variables))
        position = end + 2


# ---------------------------------------------------------------- templates


@dataclass
class Condition:
    name: str
    operator: str  # "true", "false", "==" or "!="
    text: str

    def holds(self, variables: dict[str, str]) -> bool:
        value = variables.get(self.name, "")
        if self.operator == "==":
            return value == self.text
        if self.operator == "!=":
            return value != self.text
        is_true = value.lower() not in FALSE_VALUES
        return is_true == (self.operator == "true")


@dataclass
class Node:
    """A part of a template: a line of text or a directive with its blocks."""

    kind: str  # "text", "if", "for" or "include"
    text: str = ""  # the line, the path to include or the loop variable
    list_name: str = ""
    condition: Condition = field(default_factory=lambda: Condition("", "true", ""))
    body: list["Node"] = field(default_factory=list)
    otherwise: list["Node"] = field(default_factory=list)
    has_else: bool = False


def parse_condition(text: str) -> Condition:
    length = name_length(text)
    name = text[:length]
    rest = text[length:].strip(BLANKS)
    if name == "not":
        if length < len(text) and text[length] in BLANKS and is_name(rest) and rest != "not":
            return Condition(rest, "false", "")
    elif name != "":
        if rest == "":
            return Condition(name, "true", "")
        if rest.startswith("==") or rest.startswith("!="):
            return Condition(name, rest[:2], rest[2:].strip(BLANKS))
    raise RenderError("bad condition: " + text)


def check_include_path(path: str) -> None:
    for part in path.split("/"):
        if part in ("", ".", ".."):
            raise RenderError("bad path to include: " + path)


def parse_directive(text: str) -> Node:
    """The node for an if, for or include; text is what follows the %."""
    words = split_words(text)
    if len(words) >= 2 and words[0] == "if":
        condition = parse_condition(text.strip(BLANKS)[2:].strip(BLANKS))
        return Node("if", condition=condition)
    if len(words) == 4 and words[0] == "for" and words[2] == "in":
        if is_name(words[1]) and is_name(words[3]):
            return Node("for", text=words[1], list_name=words[3])
    if len(words) == 2 and words[0] == "include":
        check_include_path(words[1])
        return Node("include", text=words[1])
    raise RenderError("bad directive: %" + text)


def split_lines(text: str) -> list[str]:
    """The lines of a text, each with its LF."""
    parts = text.split("\n")
    lines = [part + "\n" for part in parts[:-1]]
    if parts[-1] != "":
        lines.append(parts[-1])
    return lines


def parse_template(text: str) -> list[Node]:
    root = Node("root")
    open_blocks = [root]
    for line in split_lines(text):
        block = open_blocks[-1]
        target = block.otherwise if block.has_else else block.body
        stripped = line.lstrip(BLANKS)
        if not stripped.startswith("%"):
            target.append(Node("text", text=line))
            continue
        if stripped.startswith("%%"):
            indent = line[:len(line) - len(stripped)]
            target.append(Node("text", text=indent + stripped[1:]))
            continue
        directive = stripped[1:].rstrip("\n").strip(BLANKS)
        if directive == "end":
            if len(open_blocks) == 1:
                raise RenderError("end without a block")
            open_blocks.pop()
        elif directive == "else":
            if block.kind != "if" or block.has_else:
                raise RenderError("else in the wrong place")
            block.has_else = True
        else:
            node = parse_directive(directive)
            target.append(node)
            if node.kind != "include":
                open_blocks.append(node)
    if len(open_blocks) > 1:
        raise RenderError("missing end")
    return root.body


class Renderer:
    """Fills in the templates of one folder."""

    def __init__(self, folder: str) -> None:
        self.folder = folder
        self.parsed: dict[str, list[Node]] = {}
        self.active: list[str] = []  # the files being processed, outermost first

    def render_file(self, path: str, variables: dict[str, str]) -> str:
        if path in self.active:
            raise RenderError("file includes itself: " + path)
        if path not in self.parsed:
            full = os.path.join(self.folder, path)
            if not os.path.isfile(full):
                raise RenderError("file to include not found: " + path)
            self.parsed[path] = parse_template(read_file(full))
        self.active.append(path)
        text = self.render_nodes(self.parsed[path], variables)
        self.active.pop()
        return text

    def render_nodes(self, nodes: list[Node], variables: dict[str, str]) -> str:
        pieces: list[str] = []
        for node in nodes:
            if node.kind == "text":
                pieces.append(fill_in(node.text, variables))
            elif node.kind == "if":
                chosen = node.body if node.condition.holds(variables) else node.otherwise
                pieces.append(self.render_nodes(chosen, variables))
            elif node.kind == "for":
                pieces.append(self.render_loop(node, variables))
            else:
                text = self.render_file(node.text, variables)
                if text != "" and not text.endswith("\n"):
                    text += "\n"
                pieces.append(text)
        return "".join(pieces)

    def render_loop(self, node: Node, variables: dict[str, str]) -> str:
        if node.list_name not in variables:
            raise RenderError("unknown list: " + node.list_name)
        pieces: list[str] = []
        inner = dict(variables)
        for item in split_list(variables[node.list_name]):
            inner[node.text] = item
            pieces.append(self.render_nodes(node.body, inner))
        return "".join(pieces)


# ---------------------------------------------------------------- result


@dataclass
class Plan:
    """What has to be done; all paths are relative to the folder OUT."""

    contents: dict[str, str]
    actions: dict[str, str]  # path: create, update, same or delete

    def count(self, action: str) -> int:
        return len([path for path in self.actions if self.actions[path] == action])


def check_folders(templates: str, out: str) -> None:
    if not os.path.isdir(templates):
        raise RenderError("not a folder: " + templates)
    if out == "":
        raise RenderError("OUT is empty")
    source = os.path.realpath(templates).rstrip("/") + "/"
    target = os.path.realpath(out).rstrip("/") + "/"
    if source.startswith(target) or target.startswith(source):
        raise RenderError("TEMPLATES and OUT overlap")
    folder = os.path.abspath(out)
    while folder != os.path.dirname(folder):
        if os.path.exists(folder) and not os.path.isdir(folder):
            raise RenderError("not a folder: " + folder)
        folder = os.path.dirname(folder)


def produce_files(options: Options, variables: dict[str, str]) -> dict[str, str]:
    """The contents of all output files by path."""
    renderer = Renderer(options.templates)
    contents: dict[str, str] = {}
    for path in sorted(list_files(options.templates)):
        name = file_name(path)
        if name.startswith("_") or fits_any(options.exclude, path):
            continue
        if name.endswith(options.suffix):
            output_path = path[:len(path) - len(options.suffix)]
            text = renderer.render_file(path, variables)
        else:
            output_path = path
            text = read_file(os.path.join(options.templates, path))
        output_path = fill_in(output_path, variables)
        for part in output_path.split("/"):
            if part in ("", ".", ".."):
                raise RenderError("bad output path: " + output_path)
        if output_path in contents:
            raise RenderError("two files have the output path " + output_path)
        contents[output_path] = text
    for path in contents:
        for folder in folders_above(path):
            if folder in contents:
                raise RenderError("output path is a file and a folder: " + folder)
    return contents


def make_plan(options: Options, out: str, contents: dict[str, str]) -> Plan:
    plan = Plan(contents, {})
    for path in contents:
        full = os.path.join(out, path)
        if os.path.isdir(full):
            raise RenderError("output path is a folder: " + path)
        for folder in folders_above(path):
            above = os.path.join(out, folder)
            if os.path.exists(above) and not os.path.isdir(above):
                raise RenderError("a file is in the way: " + folder)
        if not os.path.exists(full):
            plan.actions[path] = "create"
        elif read_file(full) == contents[path]:
            plan.actions[path] = "same"
        else:
            plan.actions[path] = "update"
    if options.prune and os.path.isdir(out):
        for path in list_files(out):
            if path not in contents and not fits_any(options.keep, path):
                plan.actions[path] = "delete"
    return plan


def remove_empty_folders(folder: str) -> bool:
    """Remove the folders below folder without files; True if folder is empty then."""
    empty = True
    for name in os.listdir(folder):
        full = os.path.join(folder, name)
        if os.path.isdir(full) and not os.path.islink(full) and remove_empty_folders(full):
            os.rmdir(full)
        else:
            empty = False
    return empty


def carry_out(plan: Plan, out: str, prune: bool) -> None:
    for path in plan.actions:
        action = plan.actions[path]
        full = os.path.join(out, path)
        if action == "delete":
            os.remove(full)
        elif action != "same":
            os.makedirs(os.path.dirname(full), exist_ok=True)
            write_file(full, plan.contents[path])
    if prune and os.path.isdir(out):
        remove_empty_folders(out)


def report(plan: Plan, quiet: bool) -> None:
    for path in sorted(plan.actions):
        action = plan.actions[path]
        if action != "same" or not quiet:
            print(action + " " + path)
    print(
        f"created {plan.count('create')}, updated {plan.count('update')}, "
        f"same {plan.count('same')}, deleted {plan.count('delete')}"
    )


def run(args: list[str]) -> int:
    options = parse_arguments(args)
    variables = Resolver(collect_values(options)).resolve_all()
    check_folders(options.templates, options.out)
    out = os.path.normpath(options.out)
    plan = make_plan(options, out, produce_files(options, variables))
    if not options.check:
        carry_out(plan, out, options.prune)
    report(plan, options.quiet)
    if options.check and plan.count("same") < len(plan.actions):
        return 1
    return 0


def main() -> int:
    try:
        return run(sys.argv[1:])
    except RenderError as error:
        print("render.py: " + str(error), file=sys.stderr)
    except OSError as error:
        print("render.py: " + str(error), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
