"""Make configuration files from templates and settings."""
import os
import sys

BLANKS = " \t"
NAME_START = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_"
NAME_CHARACTERS = NAME_START + "0123456789.-"
FALSE_WORDS = ["", "0", "no", "off", "false"]

VALUE_OPTIONS = ["--vars", "--profile", "--set", "--suffix", "--exclude", "--keep"]
FLAG_OPTIONS = ["--prune", "--check", "--quiet"]


class Failure(Exception):
    """Wrong usage or another error that ends the program with status 2."""


class Command:
    """The command line: TEMPLATES, OUT and the options."""

    def __init__(self, argv):
        if len(argv) < 2 or argv[0].startswith("--") or argv[1].startswith("--"):
            raise Failure("usage: render.py TEMPLATES OUT [options]")
        self.templates = argv[0]
        self.out = argv[1]
        self.options = {}
        position = 2
        while position < len(argv):
            option = argv[position]
            if option in FLAG_OPTIONS:
                value = ""
                position += 1
            elif option in VALUE_OPTIONS:
                if position + 1 >= len(argv):
                    raise Failure("missing value of " + option)
                value = argv[position + 1]
                position += 2
            else:
                raise Failure("unexpected argument " + option)
            if option not in self.options:
                self.options[option] = []
            self.options[option].append(value)

    def flag(self, option):
        return option in self.options

    def values(self, option):
        if option in self.options:
            return self.options[option]
        return []

    def value(self, option, default):
        if option in self.options:
            return self.options[option][-1]
        return default


# ---------------------------------------------------------------- small helpers

def read_text(path):
    with open(path, "r", encoding="utf-8", errors="surrogateescape", newline="") as handle:
        return handle.read()


def write_text(path, content):
    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as handle:
        handle.write(content)


def valid_name(name):
    if name == "" or name[0] not in NAME_START:
        return False
    for character in name:
        if character not in NAME_CHARACTERS:
            return False
    return True


def matches(pattern, text):
    """Whether a pattern with "*" and "?" fits the whole text."""
    p = 0
    t = 0
    star = -1
    resume = 0
    while t < len(text):
        if p < len(pattern) and pattern[p] == "*":
            star = p
            resume = t
            p += 1
        elif p < len(pattern) and (pattern[p] == "?" or pattern[p] == text[t]):
            p += 1
            t += 1
        elif star >= 0:
            p = star + 1
            resume += 1
            t = resume
        else:
            return False
    while p < len(pattern) and pattern[p] == "*":
        p += 1
    return p == len(pattern)


def file_matches(patterns, path):
    """Whether a pattern fits the whole path or the file name."""
    name = path.split("/")[-1]
    for pattern in patterns:
        if matches(pattern, path) or matches(pattern, name):
            return True
    return False


def split_list(value):
    items = []
    for item in value.split(","):
        item = item.strip(BLANKS)
        if item != "":
            items.append(item)
    return items


def split_words(text):
    return [word for word in text.replace("\t", " ").split(" ") if word != ""]


# ---------------------------------------------------------------- settings

class Settings:
    """The variables of all settings files, before references are replaced."""

    def __init__(self, profile, has_profile):
        self.profile = profile
        self.has_profile = has_profile
        self.profile_found = False
        self.common = {}
        self.chosen = {}

    def read(self, path):
        if not os.path.isfile(path):
            raise Failure("no settings file " + path)
        section = ""
        in_section = False
        for raw in read_text(path).split("\n"):
            line = raw.strip(BLANKS)
            if line == "" or line.startswith("#") or line.startswith(";"):
                continue
            if line.startswith("[") and line.endswith("]") and valid_name(line[1:-1]):
                section = line[1:-1]
                in_section = True
                if self.has_profile and section == self.profile:
                    self.profile_found = True
                continue
            divider = line.find("=")
            key = line[:divider].strip(BLANKS)
            if divider < 0 or not valid_name(key):
                raise Failure("bad line in " + path + ": " + line)
            value = line[divider + 1:].strip(BLANKS)
            if len(value) >= 2 and value.startswith("\"") and value.endswith("\""):
                value = value[1:-1]
            if not in_section:
                self.common[key] = value
            elif self.has_profile and section == self.profile:
                self.chosen[key] = value


def resolve(key, raw, done, active):
    """The final value of a variable, with its references replaced."""
    if key in done:
        return done[key]
    if key not in raw:
        raise Failure("unknown variable " + key)
    if key in active:
        raise Failure("variable refers to itself: " + key)
    active.add(key)
    value = raw[key]
    result = ""
    position = 0
    start = value.find("${")
    while start >= 0:
        end = value.find("}", start + 2)
        if end >= 0 and valid_name(value[start + 2:end]):
            result += value[position:start] + resolve(value[start + 2:end], raw, done, active)
            position = end + 1
            start = value.find("${", position)
        else:
            start = value.find("${", start + 1)
    result += value[position:]
    active.remove(key)
    done[key] = result
    return result


def load_variables(command):
    settings = Settings(command.value("--profile", ""), command.flag("--profile"))
    for path in command.values("--vars"):
        settings.read(path)
    if settings.has_profile and not settings.profile_found:
        raise Failure("no section " + settings.profile)
    raw = dict(settings.common)
    raw.update(settings.chosen)
    for assignment in command.values("--set"):
        divider = assignment.find("=")
        if divider < 0 or not valid_name(assignment[:divider]):
            raise Failure("bad --set " + assignment)
        raw[assignment[:divider]] = assignment[divider + 1:]
    done = {}
    for key in raw:
        resolve(key, raw, done, set())
    return done


# ---------------------------------------------------------------- placeholders

def filter_text(argument):
    """The TEXT of join or default, without its quotes."""
    if len(argument) < 2 or not argument.startswith("\"") or not argument.endswith("\""):
        raise Failure("a filter needs a text in quotes")
    text = argument[1:-1]
    if "\"" in text or "}" in text:
        raise Failure("bad filter text " + argument)
    return text


def split_filter(item):
    """A filter as its name and its argument ("" if it has none)."""
    end = 0
    while end < len(item) and item[end] not in BLANKS:
        end += 1
    name = item[:end]
    argument = item[end:].strip(BLANKS)
    if name in ["upper", "lower", "quote"] and argument == "":
        return name, ""
    if name in ["join", "default"]:
        return name, filter_text(argument)
    raise Failure("bad filter " + item)


def placeholder_value(content, variables):
    parts = [part.strip(BLANKS) for part in content.split("|")]
    name = parts[0]
    if not valid_name(name):
        raise Failure("bad placeholder " + content)
    filters = [split_filter(part) for part in parts[1:]]
    if name in variables:
        value = variables[name]
    elif filters and filters[0][0] == "default":
        value = ""
    else:
        raise Failure("unknown variable " + name)
    for kind, text in filters:
        if kind == "upper":
            value = value.upper()
        elif kind == "lower":
            value = value.lower()
        elif kind == "quote":
            value = "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"") + "\""
        elif kind == "join":
            value = text.join(split_list(value))
        elif value == "":
            value = text
    return value


def substitute(line, variables):
    """Replace the placeholders of one line."""
    result = ""
    position = 0
    start = line.find("{{")
    while start >= 0:
        end = line.find("}}", start + 2)
        if end < 0:
            raise Failure("placeholder without end: " + line)
        result += line[position:start] + placeholder_value(line[start + 2:end], variables)
        position = end + 2
        start = line.find("{{", position)
    return result + line[position:]


# ---------------------------------------------------------------- parsing templates

class Node:
    """A part of a template: "text", "if", "for" or "include".

    For text, value is the line. For if, name is the variable, operator is
    "set", "not", "==" or "!=" and value the text compared with. For for,
    name is the loop variable and value the list. For include, value is the path.
    """

    def __init__(self, kind, name, operator, value):
        self.kind = kind
        self.name = name
        self.operator = operator
        self.value = value
        self.body = []
        self.other = []
        self.has_else = False


def parse_condition(rest):
    end = 0
    while end < len(rest) and rest[end] in NAME_CHARACTERS:
        end += 1
    name = rest[:end]
    after = rest[end:]
    if name == "not":
        other = after.strip(BLANKS)
        if after[:1] in [" ", "\t"] and valid_name(other) and other != "not":
            return Node("if", other, "not", "")
    elif valid_name(name):
        after = after.strip(BLANKS)
        if after == "":
            return Node("if", name, "set", "")
        if after.startswith("==") or after.startswith("!="):
            return Node("if", name, after[:2], after[2:].strip(BLANKS))
    raise Failure("bad if line: " + rest)


def valid_include(path):
    for part in path.split("/"):
        if part in ["", ".", ".."]:
            return False
    return True


def parse_opening(line):
    """The node of an if, for or include directive (without its "%")."""
    words = split_words(line)
    if not words:
        raise Failure("empty directive")
    keyword = words[0]
    rest = line[len(keyword):].strip(BLANKS)
    if keyword == "if":
        return parse_condition(rest)
    if keyword == "for" and len(words) == 4 and words[2] == "in":
        if valid_name(words[1]) and valid_name(words[3]):
            return Node("for", words[1], "", words[3])
    if keyword == "include" and valid_include(rest):
        return Node("include", "", "", rest)
    raise Failure("bad directive: " + line)


def parse_template(content):
    """The nodes of a template; all directives are checked."""
    pieces = content.split("\n")
    lines = [piece + "\n" for piece in pieces[:-1]]
    if pieces[-1] != "":
        lines.append(pieces[-1])

    top = []
    current = top
    open_blocks = []
    outer = []
    for line in lines:
        stripped = line.lstrip(BLANKS)
        if not stripped.startswith("%"):
            current.append(Node("text", "", "", line))
            continue
        if stripped.startswith("%%"):
            indent = line[:len(line) - len(stripped)]
            current.append(Node("text", "", "", indent + stripped[1:]))
            continue
        directive = stripped[1:].rstrip("\n").strip(BLANKS)
        if directive == "end":
            if not open_blocks:
                raise Failure("surplus end")
            open_blocks.pop()
            current = outer.pop()
        elif directive == "else":
            if not open_blocks or open_blocks[-1].kind != "if" or open_blocks[-1].has_else:
                raise Failure("else in the wrong place")
            open_blocks[-1].has_else = True
            current = open_blocks[-1].other
        else:
            node = parse_opening(directive)
            current.append(node)
            if node.kind != "include":
                open_blocks.append(node)
                outer.append(current)
                current = node.body
    if open_blocks:
        raise Failure("missing end")
    return top


# ---------------------------------------------------------------- rendering

def condition_holds(node, variables):
    value = variables.get(node.name, "")
    if node.operator == "==":
        return value == node.value
    if node.operator == "!=":
        return value != node.value
    is_true = value.lower() not in FALSE_WORDS
    if node.operator == "not":
        return not is_true
    return is_true


class Renderer:
    """Fills in templates of one folder, following includes."""

    def __init__(self, folder):
        self.folder = folder
        self.active = []

    def render_file(self, path, variables):
        """The text that the file at path (below the folder) produces."""
        full_path = os.path.join(self.folder, path)
        if path in self.active:
            raise Failure("file includes itself: " + path)
        if not os.path.isfile(full_path):
            raise Failure("no file " + path)
        self.active.append(path)
        output = []
        self.render_nodes(parse_template(read_text(full_path)), variables, output)
        self.active.pop()
        return "".join(output)

    def render_nodes(self, nodes, variables, output):
        for node in nodes:
            if node.kind == "text":
                output.append(substitute(node.value, variables))
            elif node.kind == "if":
                if condition_holds(node, variables):
                    self.render_nodes(node.body, variables, output)
                else:
                    self.render_nodes(node.other, variables, output)
            elif node.kind == "for":
                if node.value not in variables:
                    raise Failure("unknown list " + node.value)
                for item in split_list(variables[node.value]):
                    inner = dict(variables)
                    inner[node.name] = item
                    self.render_nodes(node.body, inner, output)
            else:
                text = self.render_file(node.value, variables)
                if text != "" and not text.endswith("\n"):
                    text += "\n"
                output.append(text)


# ---------------------------------------------------------------- planning the output

def files_below(folder):
    """The paths of all files below a folder, relative to it."""
    found = []
    for parent, subfolders, names in os.walk(folder):
        for name in names:
            path = os.path.join(parent, name)
            found.append(os.path.relpath(path, folder).replace(os.sep, "/"))
    return sorted(found)


def produce(command, variables):
    """The wanted content of each output path."""
    suffix = command.value("--suffix", ".tmpl")
    excluded = command.values("--exclude")
    renderer = Renderer(command.templates)
    outputs = {}
    for path in files_below(command.templates):
        if path.split("/")[-1].startswith("_") or file_matches(excluded, path):
            continue
        is_template = path.endswith(suffix)
        target = path
        if is_template:
            target = path[:len(path) - len(suffix)]
        target = substitute(target, variables)
        for part in target.split("/"):
            if part in ["", ".", ".."]:
                raise Failure("bad output path " + target)
        if target in outputs:
            raise Failure("two files make " + target)
        if is_template:
            outputs[target] = renderer.render_file(path, variables)
        else:
            outputs[target] = read_text(os.path.join(command.templates, path))
    return outputs


def parent_paths(path):
    parts = path.split("/")
    return ["/".join(parts[:length]) for length in range(1, len(parts))]


def check_folders(command):
    """Check TEMPLATES and OUT before anything else is done with them."""
    if not os.path.isdir(command.templates):
        raise Failure("not a folder: " + command.templates)
    if command.out == "":
        raise Failure("empty output folder")
    folder = os.path.normpath(command.out)
    while folder != "" and folder != "/":
        if os.path.exists(folder) and not os.path.isdir(folder):
            raise Failure("not a folder: " + folder)
        folder = os.path.dirname(folder)
    source = os.path.realpath(command.templates).rstrip("/") + "/"
    target = os.path.realpath(command.out).rstrip("/") + "/"
    if source.startswith(target) or target.startswith(source):
        raise Failure("OUT and TEMPLATES overlap")


def check_targets(out, outputs):
    for path in outputs:
        for parent in parent_paths(path):
            if parent in outputs:
                raise Failure(parent + " would be a file and a folder")
            if os.path.isfile(os.path.join(out, parent)):
                raise Failure("a file is in the way: " + parent)
        if os.path.isdir(os.path.join(out, path)):
            raise Failure("a folder is in the way: " + path)


def plan_actions(command, outputs):
    """What happens to each path below OUT."""
    actions = {}
    for path in outputs:
        target = os.path.join(command.out, path)
        if not os.path.exists(target):
            actions[path] = "create"
        elif read_text(target) == outputs[path]:
            actions[path] = "same"
        else:
            actions[path] = "update"
    if command.flag("--prune") and os.path.isdir(command.out):
        keep = command.values("--keep")
        for path in files_below(command.out):
            if path not in outputs and not file_matches(keep, path):
                actions[path] = "delete"
    return actions


def remove_empty_folders(folder):
    """Remove the folders below folder that contain no files."""
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if os.path.isdir(path) and not os.path.islink(path):
            remove_empty_folders(path)
            if not os.listdir(path):
                os.rmdir(path)


def apply_actions(command, outputs, actions):
    for path in actions:
        if actions[path] == "delete":
            os.remove(os.path.join(command.out, path))
    for path in actions:
        if actions[path] == "create" or actions[path] == "update":
            target = os.path.join(command.out, path)
            parent = os.path.dirname(target)
            os.makedirs(parent, exist_ok=True)
            write_text(target, outputs[path])
    if command.flag("--prune") and os.path.isdir(command.out):
        remove_empty_folders(command.out)


def report(actions, quiet):
    counts = {"create": 0, "update": 0, "same": 0, "delete": 0}
    for path in sorted(actions):
        action = actions[path]
        counts[action] += 1
        if not (quiet and action == "same"):
            print(action + " " + path)
    print("created " + str(counts["create"]) + ", updated " + str(counts["update"])
          + ", same " + str(counts["same"]) + ", deleted " + str(counts["delete"]))
    return counts["create"] + counts["update"] + counts["delete"]


def run(argv):
    command = Command(argv)
    check_folders(command)
    variables = load_variables(command)
    outputs = produce(command, variables)
    check_targets(command.out, outputs)
    actions = plan_actions(command, outputs)
    checking = command.flag("--check")
    if not checking:
        apply_actions(command, outputs, actions)
    changes = report(actions, command.flag("--quiet"))
    return 1 if checking and changes else 0


def main():
    try:
        status = run(sys.argv[1:])
    except Failure as failure:
        print("render.py: " + str(failure), file=sys.stderr)
        status = 2
    except OSError as error:
        print("render.py: " + str(error), file=sys.stderr)
        status = 2
    sys.exit(status)


if __name__ == "__main__":
    main()
