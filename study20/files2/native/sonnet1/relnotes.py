#!/usr/bin/env python3
"""relnotes.py - collect release notes from small files and write the changelog.

Commands: add, check, preview, release. Exit status 0 is success, 1 means
problems in the notes or nothing to release, 2 means a usage or other error.
"""

import json
import os
import re
import sys

ID_RE = re.compile(r"[A-Za-z0-9_\-]+")
TYPE_NAME_RE = re.compile(r"[a-z]+")
NOTE_NAME_RE = re.compile(r"([A-Za-z0-9_\-]+)\.([a-z]+)(\.([2-9]|[1-9][0-9]+))?\.md")
VERSION_RE = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
DATE_RE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
DIGITS_RE = re.compile(r"[0-9]+")
BUMPS = ["patch", "minor", "major"]

# Options of each command: those with a value and those without.
VALUE_OPTIONS = {
    "add": ["--scope", "--author", "--config"],
    "check": ["--require", "--config"],
    "preview": ["--version", "--date", "--type", "--output", "--config"],
    "release": ["--date", "--bump", "--archive", "--config"],
}
FLAG_OPTIONS = {
    "add": [],
    "check": [],
    "preview": [],
    "release": ["--allow-empty", "--keep", "--dry-run"],
}


class UsageError(Exception):
    """Any error that ends the program with status 2."""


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
        self.has_link = False
        self.types = [
            NoteType("breaking", "Breaking changes", "major"),
            NoteType("feature", "New features", "minor"),
            NoteType("fix", "Fixes", "patch"),
            NoteType("docs", "Documentation", "patch"),
        ]

    def type_names(self):
        return [note_type.name for note_type in self.types]


class Note:
    def __init__(self, filename):
        self.filename = filename
        self.identifier = ""
        self.type_name = ""
        self.number = 0
        self.scope = ""
        self.authors = []
        self.text = []
        self.problem = ""


class Entry:
    def __init__(self, type_name, scope, text):
        self.type_name = type_name
        self.scope = scope
        self.text = text
        self.identifiers = []
        self.authors = []


class Arguments:
    def __init__(self, command):
        self.command = command
        self.positionals = []
        self.values = {}
        self.flags = []

    def has(self, option):
        return option in self.values

    def last(self, option, default):
        if option in self.values:
            return self.values[option][-1]
        return default

    def every(self, option):
        return self.values.get(option, [])


# -------------------------------------------------------------------- files

def read_file(path):
    with open(path, "rb") as handle:
        return handle.read().decode("latin-1")


def make_parent(path):
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)


def write_lines(path, lines):
    make_parent(path)
    text = "".join([line + "\n" for line in lines])
    with open(path, "wb") as handle:
        handle.write(text.encode("latin-1", "replace"))


def split_lines(text):
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def is_blank(line):
    return line.strip(" ") == ""


def check_writable(path):
    """Fail early if `path` cannot become a file."""
    if os.path.isdir(path):
        raise UsageError(path + " is a folder")
    above = os.path.dirname(path)
    while above != "" and above != "/":
        if os.path.exists(above) and not os.path.isdir(above):
            raise UsageError(above + " is not a folder")
        above = os.path.dirname(above)


# ----------------------------------------------- arguments and configuration

def parse_arguments(argv):
    if len(argv) == 0 or argv[0] not in VALUE_OPTIONS:
        raise UsageError("usage: relnotes.py add|check|preview|release ...")
    arguments = Arguments(argv[0])
    index = 1
    while index < len(argv) and not argv[index].startswith("--"):
        arguments.positionals.append(argv[index])
        index += 1
    while index < len(argv):
        option = argv[index]
        index += 1
        if option in FLAG_OPTIONS[arguments.command]:
            arguments.flags.append(option)
        elif option in VALUE_OPTIONS[arguments.command]:
            if index >= len(argv):
                raise UsageError("missing value for " + option)
            if option not in arguments.values:
                arguments.values[option] = []
            arguments.values[option].append(argv[index])
            index += 1
        else:
            raise UsageError("unexpected argument " + option)
    limits = {"add": (2, 3), "check": (0, 0), "preview": (0, 0), "release": (0, 1)}
    low, high = limits[arguments.command]
    if len(arguments.positionals) < low or len(arguments.positionals) > high:
        raise UsageError("wrong number of arguments")
    return arguments


def parse_types(value):
    if not isinstance(value, list) or len(value) == 0:
        raise UsageError("types must be a list that is not empty")
    types = []
    names = []
    for item in value:
        if not isinstance(item, dict) or sorted(item.keys()) != ["bump", "name", "title"]:
            raise UsageError("a type needs exactly name, title and bump")
        name = item["name"]
        title = item["title"]
        bump = item["bump"]
        if not (isinstance(name, str) and isinstance(title, str) and isinstance(bump, str)):
            raise UsageError("the members of a type must be texts")
        if TYPE_NAME_RE.fullmatch(name) is None or name in names or bump not in BUMPS:
            raise UsageError("bad type " + name)
        names.append(name)
        types.append(NoteType(name, title, bump))
    return types


def load_config(arguments):
    config = Config()
    path = arguments.last("--config", "relnotes.json")
    if not arguments.has("--config") and not os.path.exists(path):
        return config
    try:
        data = json.loads(read_file(path))
    except ValueError:
        raise UsageError("bad JSON in " + path)
    if not isinstance(data, dict):
        raise UsageError("the configuration must be an object")
    for key in data:
        value = data[key]
        if key == "types":
            config.types = parse_types(value)
        elif not isinstance(value, str):
            raise UsageError("bad value of " + key)
        elif key == "folder":
            config.folder = value
        elif key == "changelog":
            config.changelog = value
        elif key == "version":
            config.version = value
        elif key == "link":
            config.link = value
            config.has_link = True
        else:
            raise UsageError("unknown member " + key)
    return config


# -------------------------------------------------------------------- notes

def clean_text(lines):
    """Remove spaces at line ends and blank lines around the text."""
    cleaned = [line.rstrip(" ") for line in lines]
    start = 0
    end = len(cleaned)
    while start < end and cleaned[start] == "":
        start += 1
    while end > start and cleaned[end - 1] == "":
        end -= 1
    return cleaned[start:end]


def has_heading(lines):
    for line in lines:
        if line.startswith("#"):
            return True
    return False


def parse_content(note, lines):
    """Fill headers and text of `note`; set its problem if there is one."""
    position = 0
    bad_line = ""
    while position < len(lines) and lines[position].startswith("@"):
        line = lines[position]
        position += 1
        word, space, rest = line.partition(" ")
        value = rest.strip(" ")
        if space != "" and value != "" and word == "@scope" and note.scope == "":
            note.scope = value
        elif space != "" and value != "" and word == "@author":
            note.authors.append(value)
        elif bad_line == "":
            bad_line = line.rstrip(" ")
    note.text = clean_text(lines[position:])
    if bad_line != "":
        note.problem = "bad header " + bad_line
    elif len(note.text) == 0:
        note.problem = "no text"
    elif has_heading(note.text):
        note.problem = "heading in text"


def read_note(config, filename):
    note = Note(filename)
    match = NOTE_NAME_RE.fullmatch(filename)
    if match is None:
        note.problem = "bad name"
        return note
    note.identifier = match.group(1)
    note.type_name = match.group(2)
    if match.group(3) is not None:
        note.number = int(match.group(4))
    if note.type_name not in config.type_names():
        note.problem = "unknown type " + note.type_name
        return note
    parse_content(note, split_lines(read_file(os.path.join(config.folder, filename))))
    return note


def note_order(note):
    if DIGITS_RE.fullmatch(note.identifier) is not None:
        return (0, int(note.identifier), note.identifier, note.number)
    return (1, 0, note.identifier, note.number)


def read_notes(config):
    """All notes, sorted by file name."""
    if not os.path.exists(config.folder):
        return []
    notes = []
    for filename in sorted(os.listdir(config.folder)):
        if filename == "README.md" or filename.startswith("."):
            continue
        if os.path.isdir(os.path.join(config.folder, filename)):
            continue
        notes.append(read_note(config, filename))
    return notes


def problem_lines(notes):
    return [note.filename + ": " + note.problem for note in notes if note.problem != ""]


# ------------------------------------------------------------------ section

def make_entries(notes):
    """Merge equal notes; `notes` must be in note order."""
    entries = []
    by_key = {}
    for note in notes:
        key = (note.type_name, note.scope, "\n".join(note.text))
        if key not in by_key:
            by_key[key] = Entry(note.type_name, note.scope, note.text)
            entries.append(by_key[key])
        entry = by_key[key]
        if note.identifier not in entry.identifiers:
            entry.identifiers.append(note.identifier)
        for author in note.authors:
            if author not in entry.authors:
                entry.authors.append(author)
    return entries


def show_identifier(config, identifier):
    shown = identifier
    if DIGITS_RE.fullmatch(identifier) is not None:
        shown = "#" + identifier
    if config.has_link:
        return "[" + shown + "](" + config.link.replace("{id}", identifier) + ")"
    return shown


def join_names(names):
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def entry_lines(config, entry):
    lines = ["- "]
    if entry.scope != "":
        lines[0] += "**" + entry.scope + ":** "
    lines[0] += entry.text[0]
    for line in entry.text[1:]:
        if line == "":
            lines.append("")
        else:
            lines.append("  " + line)
    reference = ", ".join([show_identifier(config, item) for item in entry.identifiers])
    if len(entry.authors) > 0:
        reference += ", by " + join_names(entry.authors)
    lines[-1] += " (" + reference + ")"
    return lines


def entry_scope(entry):
    return entry.scope


def make_section(config, heading, entries):
    lines = [heading]
    for note_type in config.types:
        chosen = [entry for entry in entries if entry.type_name == note_type.name]
        if len(chosen) == 0:
            continue
        chosen.sort(key=entry_scope)
        lines.extend(["", "### " + note_type.title, ""])
        for entry in chosen:
            lines.extend(entry_lines(config, entry))
    return lines


# ----------------------------------------------------------------- commands

def command_add(arguments, config):
    identifier = arguments.positionals[0]
    type_name = arguments.positionals[1]
    if ID_RE.fullmatch(identifier) is None:
        raise UsageError("bad ID " + identifier)
    if type_name not in config.type_names():
        raise UsageError("unknown type " + type_name)
    header = []
    if arguments.has("--scope"):
        scope = arguments.last("--scope", "").strip(" ")
        if scope == "":
            raise UsageError("empty scope")
        header.append("@scope " + scope)
    for author in arguments.every("--author"):
        name = author.strip(" ")
        if name == "":
            raise UsageError("empty author")
        header.append("@author " + name)
    if len(arguments.positionals) == 3:
        raw = arguments.positionals[2]
    else:
        raw = sys.stdin.read()
    text = clean_text(raw.split("\n"))
    if len(text) == 0 or has_heading(text) or text[0].startswith("@"):
        raise UsageError("bad text")

    stem = identifier + "." + type_name
    path = config.folder + "/" + stem + ".md"
    number = 2
    while os.path.exists(path):
        path = config.folder + "/" + stem + "." + str(number) + ".md"
        number += 1
    check_writable(path)
    write_lines(path, header + text)
    print("added " + path)
    return 0


def command_check(arguments, config):
    notes = read_notes(config)
    lines = problem_lines(notes)
    good = [note.identifier for note in notes if note.problem == ""]
    for required in arguments.every("--require"):
        if required not in good:
            lines.append("missing note for " + required)
    if len(lines) == 0:
        print(str(len(notes)) + " notes ok")
        return 0
    for line in lines:
        print(line)
    return 1


def command_preview(arguments, config):
    wanted = arguments.every("--type")
    for type_name in wanted:
        if type_name not in config.type_names():
            raise UsageError("unknown type " + type_name)
    notes = read_notes(config)
    problems = problem_lines(notes)
    if len(problems) > 0:
        for line in problems:
            print(line)
        return 1
    if len(wanted) > 0:
        notes = [note for note in notes if note.type_name in wanted]
    if len(notes) == 0:
        print("no notes")
        return 1
    notes.sort(key=note_order)
    heading = "## " + arguments.last("--version", "Unreleased")
    if arguments.has("--date"):
        heading += " (" + arguments.last("--date", "") + ")"
    section = make_section(config, heading, make_entries(notes))
    if arguments.has("--output"):
        path = arguments.last("--output", "")
        check_writable(path)
        write_lines(path, section)
    else:
        for line in section:
            print(line)
    return 0


def is_real_date(text):
    match = DATE_RE.fullmatch(text)
    if match is None:
        return False
    year = int(match.group(1))
    month = int(match.group(2))
    day = int(match.group(3))
    if year < 1 or month < 1 or month > 12:
        return False
    days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0):
        days[1] = 29
    return day >= 1 and day <= days[month - 1]


def parse_version(text):
    """The three numbers of a version, or an empty list if it is bad."""
    match = VERSION_RE.fullmatch(text)
    if match is None:
        return []
    return [int(match.group(1)), int(match.group(2)), int(match.group(3))]


def raise_version(current, level):
    if level == "major":
        return [current[0] + 1, 0, 0]
    if level == "minor":
        return [current[0], current[1] + 1, 0]
    return [current[0], current[1], current[2] + 1]


def automatic_level(config, notes, major_number):
    present = [note.type_name for note in notes]
    highest = 0
    for note_type in config.types:
        if note_type.name in present:
            highest = max(highest, BUMPS.index(note_type.bump))
    level = BUMPS[highest]
    if level == "major" and major_number == 0:
        return "minor"
    return level


def version_text(numbers):
    return ".".join([str(number) for number in numbers])


def new_changelog(path, section):
    """The lines of the changelog with `section` put in."""
    lines = []
    if os.path.exists(path):
        lines = split_lines(read_file(path))
    if all([is_blank(line) for line in lines]):
        return ["# Changelog", ""] + section
    for index, line in enumerate(lines):
        if line.startswith("## "):
            before = lines[:index]
            if len(before) > 0 and not is_blank(before[-1]):
                before.append("")
            return before + section + [""] + lines[index:]
    while is_blank(lines[-1]):
        lines.pop()
    return lines + [""] + section


def check_release_arguments(arguments):
    """Check the options of release that do not depend on any file."""
    if not arguments.has("--date") or not is_real_date(arguments.last("--date", "")):
        raise UsageError("a real --date YYYY-MM-DD is needed")
    if arguments.has("--bump"):
        if arguments.last("--bump", "") not in ["major", "minor", "patch", "auto"]:
            raise UsageError("bad --bump")
        if len(arguments.positionals) > 0:
            raise UsageError("VERSION and --bump exclude each other")
    if "--keep" in arguments.flags and arguments.has("--archive"):
        raise UsageError("--keep and --archive exclude each other")


def command_release(arguments, config):
    check_release_arguments(arguments)
    current = [0, 0, 0]
    if os.path.exists(config.version):
        current = parse_version(read_file(config.version).strip(" \n"))
        if len(current) == 0:
            raise UsageError("bad version file")
    wanted = []
    if len(arguments.positionals) > 0:
        wanted = parse_version(arguments.positionals[0])
        if len(wanted) == 0 or wanted <= current:
            raise UsageError("VERSION is bad or not higher")

    notes = read_notes(config)
    problems = problem_lines(notes)
    if len(problems) > 0:
        for line in problems:
            print(line)
        return 1
    if len(notes) == 0 and "--allow-empty" not in arguments.flags:
        print("no notes")
        return 1
    notes.sort(key=note_order)

    if len(wanted) == 0:
        level = arguments.last("--bump", "auto")
        if level == "auto":
            level = automatic_level(config, notes, current[0])
        wanted = raise_version(current, level)
    old = version_text(current)
    new = version_text(wanted)

    entries = make_entries(notes)
    heading = "## " + new + " (" + arguments.last("--date", "") + ")"
    section = make_section(config, heading, entries)
    if len(notes) == 0:
        section.extend(["", "No notable changes."])

    title = "## " + new
    if os.path.exists(config.changelog):
        for line in split_lines(read_file(config.changelog)):
            if line == title or line.startswith(title + " "):
                raise UsageError("the changelog already has " + new)
    moves = []
    if arguments.has("--archive"):
        target_folder = os.path.join(arguments.last("--archive", ""), new)
        for note in notes:
            target = os.path.join(target_folder, note.filename)
            if os.path.exists(target):
                raise UsageError(target + " exists already")
            check_writable(target)
            moves.append((os.path.join(config.folder, note.filename), target))
    check_writable(config.changelog)
    check_writable(config.version)

    if "--dry-run" in arguments.flags:
        for line in section:
            print(line)
        return 0
    write_lines(config.changelog, new_changelog(config.changelog, section))
    write_lines(config.version, [new])
    if arguments.has("--archive"):
        for source, target in moves:
            make_parent(target)
            os.rename(source, target)
    elif "--keep" not in arguments.flags:
        for note in notes:
            os.remove(os.path.join(config.folder, note.filename))
    print(old + " -> " + new)
    print("notes: " + str(len(notes)))
    print("entries: " + str(len(entries)))
    return 0


def run(argv):
    arguments = parse_arguments(argv)
    config = load_config(arguments)
    if arguments.command == "add":
        return command_add(arguments, config)
    if arguments.command == "check":
        return command_check(arguments, config)
    if arguments.command == "preview":
        return command_preview(arguments, config)
    return command_release(arguments, config)


def main():
    try:
        status = run(sys.argv[1:])
    except (UsageError, OSError, RecursionError) as error:
        sys.stderr.write("relnotes.py: " + str(error) + "\n")
        status = 2
    sys.exit(status)


if __name__ == "__main__":
    main()
