"""render.py - make configuration files from templates and settings."""

import os
import re
import sys

BLANKS = " \t"

NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]*")
SECTION_LINE = re.compile(r"\[([A-Za-z_][A-Za-z0-9_.-]*)\]")
REFERENCE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_.-]*)\}")
TEXT_FILTER = re.compile(r'(join|default)[ \t]+"([^"|}]*)"')
IF_COMPARE = re.compile(r"if[ \t]+([A-Za-z_][A-Za-z0-9_.-]*)[ \t]*(==|!=)[ \t]*(.*)", re.DOTALL)
IF_NOT = re.compile(r"if[ \t]+not[ \t]+([A-Za-z_][A-Za-z0-9_.-]*)")
IF_SET = re.compile(r"if[ \t]+([A-Za-z_][A-Za-z0-9_.-]*)")
FOR_IN = re.compile(r"for[ \t]+([A-Za-z_][A-Za-z0-9_.-]*)[ \t]+in[ \t]+([A-Za-z_][A-Za-z0-9_.-]*)")
INCLUDE = re.compile(r"include[ \t]+(.+)", re.DOTALL)

FALSE_VALUES = ["", "0", "no", "off", "false"]

EXIT_OK = 0
EXIT_CHANGES = 1
EXIT_ERROR = 2


class RenderError(Exception):
    """Wrong usage or wrong input; nothing has been written."""


# ---------------------------------------------------------------- command line

FLAG = "flag"
VALUE = "value"
LIST = "list"

OPTIONS: dict[str, str] = {
    "--vars": LIST, "--profile": VALUE, "--set": LIST, "--suffix": VALUE, "--exclude": LIST,
    "--prune": FLAG, "--keep": LIST, "--check": FLAG, "--quiet": FLAG,
}


class CommandLine:
    """The two folders and the values given for the options."""

    def __init__(self, templates: str, out: str) -> None:
        self.templates = templates
        self.out = out
        self.values: dict[str, list[str]] = {}

    def has(self, option: str) -> bool:
        return option in self.values

    def value(self, option: str, default: str) -> str:
        if option in self.values:
            return self.values[option][-1]
        return default

    def all_values(self, option: str) -> list[str]:
        if option in self.values:
            return self.values[option]
        return []


def parse_command_line(argv: list[str]) -> CommandLine:
    if len(argv) < 2 or argv[0].startswith("--") or argv[1].startswith("--"):
        raise RenderError("usage: render.py TEMPLATES OUT [options]")
    line = CommandLine(os.path.normpath(argv[0]), os.path.normpath(argv[1]))
    position = 2
    while position < len(argv):
        option = argv[position]
        position += 1
        kind = OPTIONS.get(option, "")
        if kind == "":
            raise RenderError("unexpected argument " + option)
        value = ""
        if kind != FLAG:
            if position == len(argv):
                raise RenderError("a value is missing after " + option)
            value = argv[position]
            position += 1
        line.values.setdefault(option, []).append(value)
    return line


# ---------------------------------------------------------------- files

def read_file(path: str) -> str:
    try:
        with open(path, encoding="latin-1", newline="") as file:
            return file.read()
    except OSError:
        raise RenderError("cannot read " + path)


def write_file(path: str, content: str) -> None:
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="latin-1", newline="") as file:
        file.write(content)


def list_files(folder: str) -> list[str]:
    """The paths of all files below the folder, relative to it."""
    paths: list[str] = []
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if os.path.isdir(path):
            paths.extend([name + "/" + below for below in list_files(path)])
        else:
            paths.append(name)
    return paths


def remove_empty_folders(folder: str) -> bool:
    """Remove the folders below that contain no files; tell whether nothing is left."""
    is_empty = True
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if os.path.isdir(path) and remove_empty_folders(path):
            os.rmdir(path)
        else:
            is_empty = False
    return is_empty


def folders_above(path: str) -> list[str]:
    """The folders of a relative path: a and a/b for a/b/c."""
    parts = path.split("/")
    return ["/".join(parts[:count]) for count in range(1, len(parts))]


def matches(pattern: str, text: str) -> bool:
    """Whether the whole text fits the pattern with "*" and "?"."""
    pattern_at = 0
    text_at = 0
    star_at = -1
    star_end = 0
    while text_at < len(text):
        if pattern_at < len(pattern) and pattern[pattern_at] == "*":
            star_at = pattern_at
            star_end = text_at
            pattern_at += 1
        elif pattern_at < len(pattern) and pattern[pattern_at] in ("?", text[text_at]):
            pattern_at += 1
            text_at += 1
        elif star_at >= 0:
            star_end += 1
            pattern_at = star_at + 1
            text_at = star_end
        else:
            return False
    return pattern[pattern_at:].strip("*") == ""


def matches_file(patterns: list[str], path: str) -> bool:
    """Whether a pattern fits the whole path or the file name."""
    name = file_name(path)
    return any(matches(pattern, path) or matches(pattern, name) for pattern in patterns)


def file_name(path: str) -> str:
    return path.split("/")[-1]


# ---------------------------------------------------------------- settings

class Settings:
    """The settings of all files: common ones and those of the chosen profile."""

    def __init__(self, profile: str) -> None:
        self.profile = profile
        self.found_profile = False
        self.common: dict[str, str] = {}
        self.special: dict[str, str] = {}

    def load(self, path: str) -> None:
        section = ""
        for raw_line in read_file(path).split("\n"):
            line = raw_line.strip(BLANKS)
            if line == "" or line[0] in "#;":
                continue
            match = SECTION_LINE.fullmatch(line)
            if match is not None:
                section = match.group(1)
                if section == self.profile:
                    self.found_profile = True
                continue
            key, equals, value = line.partition("=")
            key = key.strip(BLANKS)
            if equals == "" or not NAME.fullmatch(key):
                raise RenderError("bad line in " + path + ": " + line)
            value = unquote(value.strip(BLANKS))
            if section == "":
                self.common[key] = value
            elif section == self.profile:
                self.special[key] = value


def unquote(value: str) -> str:
    if len(value) >= 2 and value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    return value


def load_variables(line: CommandLine) -> dict[str, str]:
    """The final values of all variables, references replaced."""
    settings = Settings(line.value("--profile", ""))
    for path in line.all_values("--vars"):
        settings.load(path)
    if line.has("--profile") and not settings.found_profile:
        raise RenderError("no settings file has the section " + settings.profile)
    values = dict(settings.common)
    values.update(settings.special)
    for option in line.all_values("--set"):
        key, equals, value = option.partition("=")
        if equals == "" or not NAME.fullmatch(key):
            raise RenderError("bad value for --set: " + option)
        values[key] = value
    return ReferenceResolver(values).resolve_all()


class ReferenceResolver:
    """Replaces the references ${KEY} in the values of variables."""

    def __init__(self, values: dict[str, str]) -> None:
        self.values = values
        self.resolved: dict[str, str] = {}
        self.active: list[str] = []

    def resolve_all(self) -> dict[str, str]:
        for key in self.values:
            self._resolve(key)
        return self.resolved

    def _resolve(self, key: str) -> str:
        if key in self.resolved:
            return self.resolved[key]
        if key not in self.values:
            raise RenderError("reference to the unknown variable " + key)
        if key in self.active:
            raise RenderError("the variable " + key + " refers to itself")
        self.active.append(key)
        value = self.values[key]
        parts: list[str] = []
        position = 0
        for match in REFERENCE.finditer(value):
            parts.append(value[position:match.start()])
            parts.append(self._resolve(match.group(1)))
            position = match.end()
        parts.append(value[position:])
        self.active.pop()
        self.resolved[key] = "".join(parts)
        return self.resolved[key]


# ---------------------------------------------------------------- placeholders

def list_items(value: str) -> list[str]:
    """The items of a value that is used as a list."""
    items = [item.strip(BLANKS) for item in value.split(",")]
    return [item for item in items if item != ""]


def is_true(value: str) -> bool:
    return value.lower() not in FALSE_VALUES


def fill_placeholders(text: str, variables: dict[str, str]) -> str:
    """The text of a line or path with the values of its placeholders."""
    parts: list[str] = []
    position = 0
    while True:
        start = text.find("{{", position)
        if start < 0:
            parts.append(text[position:])
            return "".join(parts)
        end = text.find("}}", start + 2)
        if end < 0:
            raise RenderError("{{ without }}: " + text)
        parts.append(text[position:start])
        parts.append(evaluate_placeholder(text[start + 2:end], variables))
        position = end + 2


def evaluate_placeholder(inner: str, variables: dict[str, str]) -> str:
    parts = [part.strip(BLANKS) for part in inner.split("|")]
    name = parts[0]
    filters = parts[1:]
    if not NAME.fullmatch(name):
        raise RenderError("bad placeholder {{" + inner + "}}")
    if name not in variables and not (filters and filters[0].startswith("default")):
        raise RenderError("unknown variable " + name)
    value = variables.get(name, "")
    for filter_text in filters:
        value = apply_filter(filter_text, value)
    return value


def apply_filter(filter_text: str, value: str) -> str:
    if filter_text == "upper":
        return value.upper()
    if filter_text == "lower":
        return value.lower()
    if filter_text == "quote":
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    match = TEXT_FILTER.fullmatch(filter_text)
    if match is None:
        raise RenderError("bad filter " + filter_text)
    text = match.group(2)
    if match.group(1) == "join":
        return text.join(list_items(value))
    return text if value == "" else value


# ---------------------------------------------------------------- templates

TEXT_NODE = "text"
IF_NODE = "if"
FOR_NODE = "for"
INCLUDE_NODE = "include"


class Node:
    """A text line, an include line or a block of a template.

    text:    text is the line
    include: text is the path
    if:      name is compared with text by operator ("==", "!=", "true" or "false")
    for:     name is the loop variable, text the name of the list
    """

    def __init__(self, kind: str, name: str, operator: str, text: str) -> None:
        self.kind = kind
        self.name = name
        self.operator = operator
        self.text = text
        self.body: list[Node] = []
        self.has_else = False
        self.else_body: list[Node] = []

    def add(self, node: "Node") -> None:
        if self.has_else:
            self.else_body.append(node)
        else:
            self.body.append(node)


def parse_template(content: str, path: str) -> list[Node]:
    """The nodes of a template; its directives are checked as a whole."""
    root = Node("file", "", "", "")
    blocks = [root]
    for line in split_lines(content):
        stripped = line.lstrip(BLANKS)
        if not stripped.startswith("%"):
            blocks[-1].add(Node(TEXT_NODE, "", "", line))
            continue
        if stripped.startswith("%%"):
            indent = line[:len(line) - len(stripped)]
            blocks[-1].add(Node(TEXT_NODE, "", "", indent + stripped[1:]))
            continue
        directive = stripped[1:].removesuffix("\n").strip(BLANKS)
        if directive == "end":
            if len(blocks) == 1:
                raise RenderError(path + ": surplus end")
            blocks.pop()
        elif directive == "else":
            block = blocks[-1]
            if block.kind != IF_NODE or block.has_else:
                raise RenderError(path + ": else in the wrong place")
            block.has_else = True
        else:
            node = parse_directive(directive, path)
            blocks[-1].add(node)
            if node.kind != INCLUDE_NODE:
                blocks.append(node)
    if len(blocks) > 1:
        raise RenderError(path + ": missing end")
    return root.body


def split_lines(content: str) -> list[str]:
    """The lines with their LF, which the last one may lack."""
    lines = [line + "\n" for line in content.split("\n")]
    last = lines.pop().removesuffix("\n")
    if last != "":
        lines.append(last)
    return lines


def parse_directive(directive: str, path: str) -> Node:
    """The node of an if, for or include line."""
    match = FOR_IN.fullmatch(directive)
    if match is not None:
        return Node(FOR_NODE, match.group(1), "", match.group(2))
    match = INCLUDE.fullmatch(directive)
    if match is not None:
        included = match.group(1)
        if has_bad_part(included):
            raise RenderError(path + ": bad path " + included)
        return Node(INCLUDE_NODE, "", "", included)
    node = parse_condition(directive)
    if node is None or node.name == "not":
        raise RenderError(path + ": bad directive " + directive)
    return node


def parse_condition(directive: str) -> Node | None:
    match = IF_COMPARE.fullmatch(directive)
    if match is not None:
        return Node(IF_NODE, match.group(1), match.group(2), match.group(3))
    match = IF_NOT.fullmatch(directive)
    if match is not None:
        return Node(IF_NODE, match.group(1), "false", "")
    match = IF_SET.fullmatch(directive)
    if match is not None:
        return Node(IF_NODE, match.group(1), "true", "")
    return None


def has_bad_part(path: str) -> bool:
    return any(part in ("", ".", "..") for part in path.split("/"))


class Renderer:
    """Produces the text of templates."""

    def __init__(self, folder: str, variables: dict[str, str]) -> None:
        self.folder = folder
        self.variables = variables
        self.active: list[str] = []
        self.parsed: dict[str, list[Node]] = {}

    def render_file(self, path: str) -> str:
        """The text of the template with this path below the folder."""
        if path in self.active:
            raise RenderError(path + " includes itself")
        if path not in self.parsed:
            self.parsed[path] = parse_template(read_file(os.path.join(self.folder, path)), path)
        self.active.append(path)
        parts: list[str] = []
        self._render(self.parsed[path], parts)
        self.active.pop()
        return "".join(parts)

    def _render(self, nodes: list[Node], parts: list[str]) -> None:
        for node in nodes:
            if node.kind == TEXT_NODE:
                parts.append(fill_placeholders(node.text, self.variables))
            elif node.kind == INCLUDE_NODE:
                text = self.render_file(node.text)
                parts.append(text)
                if text != "" and not text.endswith("\n"):
                    parts.append("\n")
            elif node.kind == IF_NODE:
                self._render(node.body if self._holds(node) else node.else_body, parts)
            else:
                self._render_loop(node, parts)

    def _holds(self, node: Node) -> bool:
        value = self.variables.get(node.name, "")
        if node.operator == "==":
            return value == node.text
        if node.operator == "!=":
            return value != node.text
        return is_true(value) == (node.operator == "true")

    def _render_loop(self, node: Node, parts: list[str]) -> None:
        if node.text not in self.variables:
            raise RenderError("unknown list " + node.text)
        outer_variables = self.variables
        for item in list_items(outer_variables[node.text]):
            self.variables = dict(outer_variables)
            self.variables[node.name] = item
            self._render(node.body, parts)
        self.variables = outer_variables


# ---------------------------------------------------------------- output files

def produce_files(line: CommandLine, variables: dict[str, str]) -> dict[str, str]:
    """The contents of all output files by their path below OUT."""
    suffix = line.value("--suffix", ".tmpl")
    excluded = line.all_values("--exclude")
    renderer = Renderer(line.templates, variables)
    outputs: dict[str, str] = {}
    for path in sorted(list_files(line.templates)):
        name = file_name(path)
        if name.startswith("_") or matches_file(excluded, path):
            continue
        out_path = path
        if name.endswith(suffix):
            out_path = path[:len(path) - len(suffix)]
            content = renderer.render_file(path)
        else:
            content = read_file(os.path.join(line.templates, path))
        out_path = fill_placeholders(out_path, variables)
        if has_bad_part(out_path):
            raise RenderError("bad output path " + out_path)
        if out_path in outputs:
            raise RenderError("two files have the output path " + out_path)
        outputs[out_path] = content
    for out_path in outputs:
        for folder in folders_above(out_path):
            if folder in outputs:
                raise RenderError("the output path " + folder + " would be a file and a folder")
    return outputs


def is_same_or_below(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def check_folders(templates: str, out: str) -> None:
    if not os.path.isdir(templates):
        raise RenderError(templates + " is not a folder")
    real_templates = os.path.realpath(templates)
    real_out = os.path.realpath(out)
    if is_same_or_below(real_templates, real_out) or is_same_or_below(real_out, real_templates):
        raise RenderError("one of TEMPLATES and OUT contains the other")
    folder = out
    while folder != "" and not os.path.exists(folder):
        folder = os.path.dirname(folder)
    if folder != "" and not os.path.isdir(folder):
        raise RenderError(folder + " is not a folder")


def check_out_path(out: str, path: str) -> None:
    """Raise an error if something is in the way of the output file."""
    if os.path.isdir(os.path.join(out, path)):
        raise RenderError("the output path " + path + " is a folder")
    for folder in folders_above(path):
        full_path = os.path.join(out, folder)
        if os.path.exists(full_path) and not os.path.isdir(full_path):
            raise RenderError("the output path " + path + " needs a folder instead of the file " + folder)


CREATE = "create"
UPDATE = "update"
SAME = "same"
DELETE = "delete"


def plan_actions(line: CommandLine, outputs: dict[str, str]) -> dict[str, str]:
    """What has to be done with each file below OUT."""
    actions: dict[str, str] = {}
    for path, content in outputs.items():
        check_out_path(line.out, path)
        full_path = os.path.join(line.out, path)
        if not os.path.exists(full_path):
            actions[path] = CREATE
        elif read_file(full_path) == content:
            actions[path] = SAME
        else:
            actions[path] = UPDATE
    if line.has("--prune") and os.path.isdir(line.out):
        kept = line.all_values("--keep")
        for path in list_files(line.out):
            if path not in outputs and not matches_file(kept, path):
                actions[path] = DELETE
    return actions


def carry_out(line: CommandLine, outputs: dict[str, str], actions: dict[str, str]) -> None:
    for path, action in actions.items():
        full_path = os.path.join(line.out, path)
        if action == DELETE:
            os.remove(full_path)
        elif action != SAME:
            write_file(full_path, outputs[path])
    if line.has("--prune") and os.path.isdir(line.out):
        remove_empty_folders(line.out)


def report_actions(actions: dict[str, str], quiet: bool, output: list[str]) -> bool:
    """Print the actions and their numbers; tell whether anything changes."""
    counts: dict[str, int] = {CREATE: 0, UPDATE: 0, SAME: 0, DELETE: 0}
    for path in sorted(actions):
        action = actions[path]
        counts[action] += 1
        if action != SAME or not quiet:
            output.append(action + " " + path)
    output.append(f"created {counts[CREATE]}, updated {counts[UPDATE]}, "
                  f"same {counts[SAME]}, deleted {counts[DELETE]}")
    return counts[SAME] < len(actions)


# ---------------------------------------------------------------- main

def run(argv: list[str], output: list[str]) -> int:
    line = parse_command_line(argv)
    check_folders(line.templates, line.out)
    variables = load_variables(line)
    outputs = produce_files(line, variables)
    actions = plan_actions(line, outputs)
    changes = report_actions(actions, line.has("--quiet"), output)
    if line.has("--check"):
        return EXIT_CHANGES if changes else EXIT_OK
    carry_out(line, outputs, actions)
    return EXIT_OK


def main() -> int:
    output: list[str] = []
    try:
        status = run(sys.argv[1:], output)
    except (RenderError, OSError) as error:
        print("render.py: " + str(error), file=sys.stderr)
        return EXIT_ERROR
    for text in output:
        print(text)
    return status


if __name__ == "__main__":
    sys.exit(main())
