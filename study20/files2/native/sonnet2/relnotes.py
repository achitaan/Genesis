"""Collect release notes from small files and write the changelog."""
import json
import os
import sys

LOWER = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
ID_CHARACTERS = LOWER + "ABCDEFGHIJKLMNOPQRSTUVWXYZ" + DIGITS + "_-"
BUMPS = ["patch", "minor", "major"]

# For each command: options with a value, and flags.
VALUE_OPTIONS = {
    "add": ["--scope", "--author"],
    "check": ["--require"],
    "preview": ["--version", "--date", "--type", "--output"],
    "release": ["--date", "--bump", "--archive"],
}
FLAG_OPTIONS = {
    "add": [],
    "check": [],
    "preview": [],
    "release": ["--allow-empty", "--keep", "--dry-run"],
}


class Failure(Exception):
    """Wrong usage or another error that ends the program with status 2."""


class Command:
    """The command line, split into arguments and options."""

    def __init__(self, argv):
        if not argv or argv[0] not in VALUE_OPTIONS:
            raise Failure("expected a command: add, check, preview, release")
        self.name = argv[0]
        self.arguments = []
        self.options = {}
        position = 1
        while position < len(argv) and not argv[position].startswith("--"):
            self.arguments.append(argv[position])
            position += 1
        while position < len(argv):
            option = argv[position]
            if option in FLAG_OPTIONS[self.name]:
                value = ""
                position += 1
            elif option == "--config" or option in VALUE_OPTIONS[self.name]:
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


# ---------------------------------------------------------------- files

def read_text(path):
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as handle:
        return handle.read()


def check_writable(path):
    """Fail if a file cannot be created or replaced at this path."""
    if path == "" or os.path.isdir(path):
        raise Failure("cannot write " + path)
    folder = os.path.dirname(path)
    while folder != "" and folder != "/":
        if os.path.exists(folder) and not os.path.isdir(folder):
            raise Failure("not a folder: " + folder)
        folder = os.path.dirname(folder)


def make_parent(path):
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)


def write_text(path, content):
    make_parent(path)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(content)


def split_lines(content):
    lines = content.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def made_of(text, characters):
    """Whether the text is not empty and has only these characters."""
    if text == "":
        return False
    for character in text:
        if character not in characters:
            return False
    return True


# ---------------------------------------------------------------- configuration

class NoteType:
    def __init__(self, name, title, bump):
        self.name = name
        self.title = title
        self.bump = bump


class Config:
    def __init__(self):
        self.folder = "changes"
        self.changelog = "CHANGELOG.md"
        self.version = "VERSION"
        self.link = ""
        self.types = [
            NoteType("breaking", "Breaking changes", "major"),
            NoteType("feature", "New features", "minor"),
            NoteType("fix", "Fixes", "patch"),
            NoteType("docs", "Documentation", "patch"),
        ]

    def type_names(self):
        return [kind.name for kind in self.types]


def read_types(value):
    if not isinstance(value, list) or not value:
        raise Failure("types must be a list that is not empty")
    types = []
    names = set()
    for item in value:
        if not isinstance(item, dict) or sorted(item) != ["bump", "name", "title"]:
            raise Failure("a type needs exactly name, title and bump")
        name = item["name"]
        title = item["title"]
        bump = item["bump"]
        if not isinstance(name, str) or not isinstance(title, str) or not isinstance(bump, str):
            raise Failure("name, title and bump must be texts")
        if not made_of(name, LOWER) or name in names or bump not in BUMPS:
            raise Failure("bad type " + name)
        names.add(name)
        types.append(NoteType(name, title, bump))
    return types


def load_config(command):
    config = Config()
    path = command.value("--config", "relnotes.json")
    if not command.flag("--config") and not os.path.exists(path):
        return config
    if not os.path.isfile(path):
        raise Failure("no configuration file " + path)
    try:
        data = json.loads(read_text(path))
    except ValueError:
        raise Failure("bad configuration " + path)
    if not isinstance(data, dict):
        raise Failure("bad configuration " + path)
    for key in data:
        value = data[key]
        if key == "types":
            config.types = read_types(value)
        elif key not in ["folder", "changelog", "version", "link"] or not isinstance(value, str):
            raise Failure("bad configuration member " + key)
        elif key == "folder":
            config.folder = str(value)
        elif key == "changelog":
            config.changelog = str(value)
        elif key == "version":
            config.version = str(value)
        else:
            config.link = str(value)
    return config


# ---------------------------------------------------------------- notes

class Note:
    def __init__(self, filename):
        self.filename = filename
        self.identifier = ""
        self.kind = ""
        self.number = 1
        self.scope = ""
        self.authors = []
        self.text = ""
        self.problem = ""


def clean_text(lines):
    """Remove spaces at line ends, then blank lines at both ends."""
    cleaned = [line.rstrip(" ") for line in lines]
    start = 0
    end = len(cleaned)
    while start < end and cleaned[start] == "":
        start += 1
    while end > start and cleaned[end - 1] == "":
        end -= 1
    return cleaned[start:end]


def parse_name(note):
    """Fill in ID, type and number from the file name; False if it is bad."""
    parts = note.filename.split(".")
    if len(parts) < 3 or len(parts) > 4 or parts[-1] != "md":
        return False
    if not made_of(parts[0], ID_CHARACTERS) or not made_of(parts[1], LOWER):
        return False
    note.identifier = parts[0]
    note.kind = parts[1]
    if len(parts) == 4:
        number = parts[2]
        if not made_of(number, DIGITS) or number.startswith("0") or int(number) < 2:
            return False
        note.number = int(number)
    return True


def parse_content(note, content):
    """Fill in headers and text, and note the first problem of the content."""
    lines = split_lines(content)
    position = 0
    bad_header = ""
    while position < len(lines) and lines[position].startswith("@"):
        line = lines[position]
        position += 1
        if line.startswith("@scope ") and note.scope == "" and line[7:].strip(" ") != "":
            note.scope = line[7:].strip(" ")
        elif line.startswith("@author ") and line[8:].strip(" ") != "":
            note.authors.append(line[8:].strip(" "))
        elif bad_header == "":
            bad_header = line.rstrip(" ")
    text = clean_text(lines[position:])
    note.text = "\n".join(text)
    if bad_header != "":
        note.problem = "bad header " + bad_header
    elif not text:
        note.problem = "no text"
    else:
        for line in text:
            if line.startswith("#"):
                note.problem = "heading in text"


def read_note(folder, filename, config):
    note = Note(filename)
    if not parse_name(note):
        note.problem = "bad name"
    elif note.kind not in config.type_names():
        note.problem = "unknown type " + note.kind
    else:
        parse_content(note, read_text(os.path.join(folder, filename)))
    return note


def read_notes(config):
    """All notes, sorted by file name."""
    folder = config.folder
    if not os.path.exists(folder):
        return []
    if not os.path.isdir(folder):
        raise Failure("not a folder: " + folder)
    notes = []
    for filename in sorted(os.listdir(folder)):
        if filename == "README.md" or filename.startswith("."):
            continue
        if os.path.isfile(os.path.join(folder, filename)):
            notes.append(read_note(folder, filename, config))
    return notes


def print_problems(notes):
    found = False
    for note in notes:
        if note.problem != "":
            print(note.filename + ": " + note.problem)
            found = True
    return found


def note_order(note):
    if made_of(note.identifier, DIGITS):
        return (0, int(note.identifier), note.identifier, note.number)
    return (1, 0, note.identifier, note.number)


# ---------------------------------------------------------------- the section

class Item:
    """One entry of the section, made of the notes with the same text."""

    def __init__(self, scope, text):
        self.scope = scope
        self.text = text
        self.identifiers = []
        self.authors = []


def collect_items(notes, kind):
    items = []
    by_content = {}
    for note in sorted(notes, key=note_order):
        if note.kind != kind:
            continue
        content = (note.scope, note.text)
        if content not in by_content:
            by_content[content] = Item(note.scope, note.text)
            items.append(by_content[content])
        item = by_content[content]
        if note.identifier not in item.identifiers:
            item.identifiers.append(note.identifier)
        for author in note.authors:
            if author not in item.authors:
                item.authors.append(author)
    return items


def item_scope(item):
    return item.scope


def show_identifier(identifier, link):
    shown = identifier
    if made_of(identifier, DIGITS):
        shown = "#" + identifier
    if link == "":
        return shown
    return "[" + shown + "](" + link.replace("{id}", identifier) + ")"


def reference(item, link):
    result = ", ".join([show_identifier(identifier, link) for identifier in item.identifiers])
    names = item.authors
    if len(names) == 1:
        result += ", by " + names[0]
    elif len(names) > 1:
        result += ", by " + ", ".join(names[:-1]) + " and " + names[-1]
    return "(" + result + ")"


def item_lines(item, link):
    text = item.text.split("\n")
    first = "- "
    if item.scope != "":
        first += "**" + item.scope + ":** "
    lines = [first + text[0]]
    for line in text[1:]:
        if line == "":
            lines.append("")
        else:
            lines.append("  " + line)
    lines[-1] += " " + reference(item, link)
    return lines


def build_section(config, notes, heading):
    """The lines of the section and the number of its entries."""
    lines = [heading]
    count = 0
    for kind in config.types:
        items = collect_items(notes, kind.name)
        if not items:
            continue
        lines.extend(["", "### " + kind.title, ""])
        for item in sorted(items, key=item_scope):
            lines.extend(item_lines(item, config.link))
            count += 1
    return lines, count


# ---------------------------------------------------------------- versions and dates

def parse_version(text):
    """The three numbers of a version, or an empty list if it is bad."""
    parts = text.split(".")
    if len(parts) != 3:
        return []
    for part in parts:
        if not made_of(part, DIGITS) or (len(part) > 1 and part.startswith("0")):
            return []
    return [int(part) for part in parts]


def read_version(path):
    if not os.path.exists(path):
        return "0.0.0"
    if not os.path.isfile(path):
        raise Failure("bad version file " + path)
    text = read_text(path).strip(" \n")
    if not parse_version(text):
        raise Failure("bad version file " + path)
    return text


def valid_date(text):
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return False
    if not made_of(text[0:4], DIGITS) or not made_of(text[5:7], DIGITS) or not made_of(text[8:10], DIGITS):
        return False
    year = int(text[0:4])
    month = int(text[5:7])
    day = int(text[8:10])
    if year < 1 or month < 1 or month > 12 or day < 1:
        return False
    lengths = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    length = lengths[month - 1]
    if month == 2 and year % 4 == 0 and (year % 100 != 0 or year % 400 == 0):
        length = 29
    return day <= length


def raised_version(current, level, config, notes):
    numbers = parse_version(current)
    if level == "auto":
        highest = 0
        for kind in config.types:
            for note in notes:
                if note.kind == kind.name:
                    highest = max(highest, BUMPS.index(kind.bump))
        level = BUMPS[highest]
        if level == "major" and numbers[0] == 0:
            level = "minor"
    if level == "major":
        return str(numbers[0] + 1) + ".0.0"
    if level == "minor":
        return str(numbers[0]) + "." + str(numbers[1] + 1) + ".0"
    return str(numbers[0]) + "." + str(numbers[1]) + "." + str(numbers[2] + 1)


# ---------------------------------------------------------------- commands

def add(command, config):
    if len(command.arguments) < 2 or len(command.arguments) > 3:
        raise Failure("add takes ID TYPE [TEXT]")
    identifier = command.arguments[0]
    kind = command.arguments[1]
    if not made_of(identifier, ID_CHARACTERS):
        raise Failure("bad ID " + identifier)
    if kind not in config.type_names():
        raise Failure("unknown type " + kind)
    headers = []
    if command.flag("--scope"):
        scope = command.value("--scope", "").strip(" ")
        if scope == "":
            raise Failure("empty scope")
        headers.append("@scope " + scope)
    for author in command.values("--author"):
        name = author.strip(" ")
        if name == "":
            raise Failure("empty author")
        headers.append("@author " + name)
    if len(command.arguments) == 3:
        raw = command.arguments[2]
    else:
        raw = sys.stdin.read()
    text = clean_text(raw.split("\n"))
    if not text:
        raise Failure("no text")
    if text[0].startswith("@"):
        raise Failure("the text begins with @")
    for line in text:
        if line.startswith("#"):
            raise Failure("heading in text")

    path = os.path.join(config.folder, identifier + "." + kind + ".md")
    number = 2
    while os.path.exists(path):
        path = os.path.join(config.folder, identifier + "." + kind + "." + str(number) + ".md")
        number += 1
    check_writable(path)
    write_text(path, "\n".join(headers + text) + "\n")
    print("added " + path)
    return 0


def check(command, config):
    if command.arguments:
        raise Failure("check takes no arguments")
    notes = read_notes(config)
    failed = print_problems(notes)
    good = set([note.identifier for note in notes if note.problem == ""])
    for identifier in command.values("--require"):
        if identifier not in good:
            print("missing note for " + identifier)
            failed = True
    if failed:
        return 1
    print(str(len(notes)) + " notes ok")
    return 0


def preview(command, config):
    if command.arguments:
        raise Failure("preview takes no arguments")
    wanted = command.values("--type")
    for kind in wanted:
        if kind not in config.type_names():
            raise Failure("unknown type " + kind)
    output = command.value("--output", "")
    if command.flag("--output"):
        check_writable(output)
    notes = read_notes(config)
    if print_problems(notes):
        return 1
    if wanted:
        notes = [note for note in notes if note.kind in wanted]
    if not notes:
        print("no notes")
        return 1
    heading = "## " + command.value("--version", "Unreleased")
    if command.flag("--date"):
        heading += " (" + command.value("--date", "") + ")"
    lines, count = build_section(config, notes, heading)
    content = "\n".join(lines) + "\n"
    if command.flag("--output"):
        write_text(output, content)
    else:
        sys.stdout.write(content)
    return 0


def changelog_with(path, section, version):
    """The new content of the changelog with the section put in."""
    content = ""
    if os.path.exists(path):
        content = read_text(path)
    lines = split_lines(content)
    heading = "## " + version
    for line in lines:
        if line == heading or line.startswith(heading + " "):
            raise Failure("the changelog already has " + heading)
    if all([line.strip(" ") == "" for line in lines]):
        return "\n".join(["# Changelog", ""] + section) + "\n"
    place = -1
    for index in range(len(lines)):
        if lines[index].startswith("## "):
            place = index
            break
    if place >= 0:
        result = lines[:place]
        if result and result[-1].strip(" ") != "":
            result.append("")
        result.extend(section)
        result.append("")
        result.extend(lines[place:])
    else:
        result = lines
        while result[-1].strip(" ") == "":
            result.pop()
        result.append("")
        result.extend(section)
    return "\n".join(result) + "\n"


def archive_targets(folder, version, notes):
    """The new paths of the note files in the archive, which must be free."""
    target_folder = os.path.join(folder, version)
    targets = []
    for note in notes:
        target = os.path.join(target_folder, note.filename)
        if os.path.exists(target):
            raise Failure("exists already: " + target)
        check_writable(target)
        targets.append(target)
    return targets


def release(command, config):
    if len(command.arguments) > 1:
        raise Failure("release takes at most a VERSION")
    date = command.value("--date", "")
    if not valid_date(date):
        raise Failure("--date needs a day as YYYY-MM-DD")
    level = command.value("--bump", "auto")
    if level != "auto" and level not in BUMPS:
        raise Failure("--bump takes major, minor, patch or auto")
    if command.flag("--keep") and command.flag("--archive"):
        raise Failure("--keep and --archive exclude each other")
    if command.arguments and command.flag("--bump"):
        raise Failure("VERSION and --bump exclude each other")
    current = read_version(config.version)
    version = ""
    if command.arguments:
        version = command.arguments[0]
        if not parse_version(version) or parse_version(version) <= parse_version(current):
            raise Failure("VERSION must be a version higher than " + current)
    check_writable(config.changelog)
    check_writable(config.version)

    notes = read_notes(config)
    if print_problems(notes):
        return 1
    if not notes and not command.flag("--allow-empty"):
        print("no notes")
        return 1
    if version == "":
        version = raised_version(current, level, config, notes)
    section, count = build_section(config, notes, "## " + version + " (" + date + ")")
    if not notes:
        section.extend(["", "No notable changes."])
    changelog = changelog_with(config.changelog, section, version)
    targets = []
    if command.flag("--archive"):
        targets = archive_targets(command.value("--archive", ""), version, notes)

    if command.flag("--dry-run"):
        sys.stdout.write("\n".join(section) + "\n")
        return 0
    write_text(config.changelog, changelog)
    write_text(config.version, version + "\n")
    for index in range(len(notes)):
        source = os.path.join(config.folder, notes[index].filename)
        if command.flag("--archive"):
            make_parent(targets[index])
            os.rename(source, targets[index])
        elif not command.flag("--keep"):
            os.remove(source)
    print(current + " -> " + version)
    print("notes: " + str(len(notes)))
    print("entries: " + str(count))
    return 0


def run(argv):
    command = Command(argv)
    config = load_config(command)
    if command.name == "add":
        return add(command, config)
    if command.name == "check":
        return check(command, config)
    if command.name == "preview":
        return preview(command, config)
    return release(command, config)


def main():
    try:
        status = run(sys.argv[1:])
    except Failure as failure:
        print("relnotes.py: " + str(failure), file=sys.stderr)
        status = 2
    except OSError as error:
        print("relnotes.py: " + str(error), file=sys.stderr)
        status = 2
    sys.exit(status)


if __name__ == "__main__":
    main()
