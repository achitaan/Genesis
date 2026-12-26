#!/usr/bin/env python3
"""Collect release notes from small files and write the changelog.

Usage: relnotes.py {add|check|preview|release} ARGUMENTS [options]

Exit status: 0 success, 1 notes with problems (or nothing to release),
2 wrong usage, bad configuration or other errors.
"""

import datetime
import json
import os
import posixpath
import re
import shutil
import sys
from dataclasses import dataclass, field

LEVELS = ("patch", "minor", "major")  # lowest first
CONFIG_NAME = "relnotes.json"

ID_PATTERN = r"[A-Za-z0-9_-]+"
FILE_NAME_RE = re.compile(
    r"(%s)\.([a-z]+)(?:\.([2-9]|[1-9][0-9]+))?\.md" % ID_PATTERN)
VERSION_RE = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
DATE_RE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")


class UsageError(Exception):
    """Ends the run with exit status 2 and no changes."""


class Refusal(Exception):
    """Ends the run with exit status 1; the message lines go to stdout."""

    def __init__(self, lines):
        super().__init__("\n".join(lines))
        self.lines = lines


# ----------------------------------------------------------------------- files

def read_text(path):
    with open(path, "rb") as handle:
        return handle.read().decode("utf-8", "surrogateescape")


def split_lines(text):
    """Lines without LF; a final LF does not start another line."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def join_lines(lines):
    return "".join(line + "\n" for line in lines)


def make_parent(path):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)


def write_text(path, text, mode="wb"):
    make_parent(path)
    with open(path, mode) as handle:
        handle.write(text.encode("utf-8", "surrogateescape"))


def check_writable(path):
    """Fail early if a file cannot be put at this path."""
    if os.path.isdir(path):
        raise UsageError("%s is a folder" % path)
    parent = os.path.dirname(path)
    while parent and parent != os.path.dirname(parent):
        if os.path.lexists(parent) and not os.path.isdir(parent):
            raise UsageError("%s is not a folder" % parent)
        parent = os.path.dirname(parent)


# --------------------------------------------------------------- configuration

@dataclass
class NoteType:
    name: str
    title: str
    bump: str


DEFAULT_TYPES = [
    NoteType("breaking", "Breaking changes", "major"),
    NoteType("feature", "New features", "minor"),
    NoteType("fix", "Fixes", "patch"),
    NoteType("docs", "Documentation", "patch"),
]


@dataclass
class Config:
    folder: str = "changes"
    changelog: str = "CHANGELOG.md"
    version: str = "VERSION"
    link: str = None
    types: list = field(default_factory=lambda: list(DEFAULT_TYPES))

    def type_names(self):
        return [t.name for t in self.types]


def parse_types(value):
    if not isinstance(value, list) or not value:
        raise UsageError("types must be a list that is not empty")
    types = []
    for item in value:
        if (not isinstance(item, dict)
                or set(item) != {"name", "title", "bump"}
                or not all(isinstance(v, str) for v in item.values())
                or not re.fullmatch("[a-z]+", item["name"])
                or item["bump"] not in LEVELS
                or item["name"] in (t.name for t in types)):
            raise UsageError("bad entry in types")
        types.append(NoteType(**item))
    return types


def load_config(path):
    if path is None:
        if not os.path.exists(CONFIG_NAME):
            return Config()
        path = CONFIG_NAME
    try:
        data = json.loads(read_text(path))
    except ValueError as error:
        raise UsageError("%s: %s" % (path, error))
    if not isinstance(data, dict):
        raise UsageError("%s: not a JSON object" % path)
    config = Config()
    for key, value in data.items():
        if key == "types":
            config.types = parse_types(value)
        elif (key in ("folder", "changelog", "version", "link")
                and isinstance(value, str)):
            setattr(config, key, value)
        else:
            raise UsageError("%s: bad member %s" % (path, key))
    return config


# ----------------------------------------------------------------------- notes

@dataclass
class Note:
    filename: str
    ident: str = None
    type_name: str = None
    number: int = 1  # 1 stands for "no N in the name"
    scope: str = None
    authors: list = field(default_factory=list)
    text: str = ""
    problem: str = None

    def sort_key(self):
        if self.ident.isdigit():
            return (0, int(self.ident), self.ident, self.number)
        return (1, 0, self.ident, self.number)


def clean_text(lines):
    """Remove spaces at line ends, then blank lines at both ends."""
    lines = [line.rstrip(" ") for line in lines]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return lines


def parse_headers(note, lines):
    """Fill in scope and authors; return the number of header lines.

    Sets note.problem for the first bad header line.
    """
    count = 0
    for line in lines:
        if not line.startswith("@"):
            break
        count += 1
        word, _, value = line.partition(" ")
        value = value.strip(" ")
        if word == "@scope" and value and note.scope is None:
            note.scope = value
        elif word == "@author" and value:
            note.authors.append(value)
        else:
            note.problem = "bad header %s" % line.rstrip(" ")
            break
    return count


def read_note(folder, filename, config):
    note = Note(filename)
    match = FILE_NAME_RE.fullmatch(filename)
    if not match:
        note.problem = "bad name"
        return note
    note.ident, note.type_name = match.group(1), match.group(2)
    note.number = int(match.group(3) or 1)
    if note.type_name not in config.type_names():
        note.problem = "unknown type %s" % note.type_name
        return note
    lines = split_lines(read_text(os.path.join(folder, filename)))
    header_count = parse_headers(note, lines)
    if note.problem:
        return note
    text = clean_text(lines[header_count:])
    if not text:
        note.problem = "no text"
    elif any(line.startswith("#") for line in text):
        note.problem = "heading in text"
    note.text = "\n".join(text)
    return note


def read_notes(config):
    """All notes of the folder, sorted by file name."""
    try:
        names = os.listdir(config.folder)
    except FileNotFoundError:
        return []
    return [
        read_note(config.folder, name, config)
        for name in sorted(names)
        if name != "README.md" and not name.startswith(".")
        and not os.path.isdir(os.path.join(config.folder, name))
    ]


def problem_lines(notes):
    return ["%s: %s" % (n.filename, n.problem) for n in notes if n.problem]


def require_clean(notes):
    lines = problem_lines(notes)
    if lines:
        raise Refusal(lines)


# ----------------------------------------------------------------- the section

@dataclass
class Entry:
    scope: str
    text: str
    notes: list


def group_entries(notes):
    """Merge notes of one type into entries, in the order to print them."""
    entries = {}
    for note in sorted(notes, key=Note.sort_key):
        key = (note.text, note.scope)
        if key not in entries:
            entries[key] = Entry(note.scope, note.text, [])
        entries[key].notes.append(note)
    return sorted(entries.values(),
                  key=lambda e: (e.scope is not None, e.scope or ""))


def format_names(names):
    if len(names) == 1:
        return names[0]
    return "%s and %s" % (", ".join(names[:-1]), names[-1])


def format_id(ident, link):
    label = "#" + ident if ident.isdigit() else ident
    if link is None:
        return label
    return "[%s](%s)" % (label, link.replace("{id}", ident))


def format_entry(entry, link):
    idents = dict.fromkeys(note.ident for note in entry.notes)
    reference = ", ".join(format_id(i, link) for i in idents)
    authors = list(dict.fromkeys(
        author for note in entry.notes for author in note.authors))
    if authors:
        reference += ", by " + format_names(authors)

    first, *rest = entry.text.split("\n")
    scope = "" if entry.scope is None else "**%s:** " % entry.scope
    lines = ["- " + scope + first]
    lines += ["  " + line if line else "" for line in rest]
    lines[-1] += " (%s)" % reference
    return lines


def build_section(notes, config, version, date):
    """Return the lines of the section and the number of entries."""
    heading = "## " + version
    if date is not None:
        heading += " (%s)" % date
    lines, count = [heading], 0
    for note_type in config.types:
        entries = group_entries(
            [n for n in notes if n.type_name == note_type.name])
        if not entries:
            continue
        lines += ["", "### " + note_type.title, ""]
        for entry in entries:
            lines += format_entry(entry, config.link)
        count += len(entries)
    if not count:
        lines += ["", "No notable changes."]
    return lines, count


def insert_section(old, section):
    """Return the new changelog; old is its lines, without LF."""
    if all(not line.strip(" ") for line in old):
        return ["# Changelog", ""] + section
    for index, line in enumerate(old):
        if line.startswith("## "):
            before = old[:index]
            if before and before[-1].strip(" "):
                before.append("")
            return before + section + [""] + old[index:]
    kept = list(old)
    while not kept[-1].strip(" "):
        kept.pop()
    return kept + [""] + section


# -------------------------------------------------------------------- versions

def parse_version(text):
    match = VERSION_RE.fullmatch(text)
    return tuple(int(part) for part in match.groups()) if match else None


def read_current_version(path):
    if not os.path.exists(path):
        return (0, 0, 0)
    version = parse_version(read_text(path).strip(" \n"))
    if version is None:
        raise UsageError("bad version file %s" % path)
    return version


def raise_version(current, level):
    major, minor, patch = current
    if level == "major":
        return (major + 1, 0, 0)
    if level == "minor":
        return (major, minor + 1, 0)
    return (major, minor, patch + 1)


def auto_level(current, notes, config):
    used = {note.type_name for note in notes}
    level = max((t.bump for t in config.types if t.name in used),
                key=LEVELS.index, default="patch")
    if level == "major" and current[0] == 0:
        return "minor"
    return level


def format_version(version):
    return "%d.%d.%d" % version


def is_real_date(text):
    match = DATE_RE.fullmatch(text)
    if not match:
        return False
    try:
        datetime.date(*map(int, match.groups()))
    except ValueError:
        return False
    return True


# -------------------------------------------------------------------- commands

def command_add(config, args):
    ident, type_name = args.positionals[:2]
    if not re.fullmatch(ID_PATTERN, ident):
        raise UsageError("bad ID %r" % ident)
    if type_name not in config.type_names():
        raise UsageError("unknown type %s" % type_name)

    def header(word, value):
        value = value.strip(" ")
        if not value or "\n" in value:
            raise UsageError("bad %s value %r" % (word, value))
        return "@%s %s" % (word, value)

    lines = []
    if args.get("--scope") is not None:
        lines.append(header("scope", args.get("--scope")))
    lines += [header("author", name) for name in args.all("--author")]

    if len(args.positionals) > 2:
        raw = args.positionals[2]
    else:
        raw = sys.stdin.buffer.read().decode("utf-8", "surrogateescape")
    text = clean_text(raw.split("\n"))
    if (not text or text[0].startswith("@")
            or any(line.startswith("#") for line in text)):
        raise UsageError("unusable text")

    stem = "%s.%s" % (ident, type_name)
    name, number = stem + ".md", 2
    while os.path.lexists(os.path.join(config.folder, name)):
        name = "%s.%d.md" % (stem, number)
        number += 1
    path = posixpath.join(config.folder, name)
    write_text(path, join_lines(lines + text), mode="xb")
    print("added " + path)


def command_check(config, args):
    notes = read_notes(config)
    good = {note.ident for note in notes if not note.problem}
    lines = problem_lines(notes)
    lines += ["missing note for " + ident
              for ident in args.all("--require") if ident not in good]
    if lines:
        raise Refusal(lines)
    print("%d notes ok" % len(notes))


def command_preview(config, args):
    wanted = args.all("--type")
    for name in wanted:
        if name not in config.type_names():
            raise UsageError("unknown type %s" % name)
    notes = read_notes(config)
    require_clean(notes)
    if wanted:
        notes = [n for n in notes if n.type_name in wanted]
    if not notes:
        raise Refusal(["no notes"])
    version = args.get("--version", "Unreleased")
    section, _ = build_section(notes, config, version, args.get("--date"))
    output = args.get("--output")
    if output is None:
        sys.stdout.write(join_lines(section))
    else:
        write_text(output, join_lines(section))


def command_release(config, args):
    date = args.get("--date")
    if date is None or not is_real_date(date):
        raise UsageError("--date YYYY-MM-DD is needed")
    level = args.get("--bump")
    archive = args.get("--archive")
    keep = "--keep" in args.flags
    if level is not None and level not in LEVELS + ("auto",):
        raise UsageError("bad bump level %s" % level)
    if args.positionals and level is not None:
        raise UsageError("VERSION and --bump exclude each other")
    if keep and archive is not None:
        raise UsageError("--keep and --archive exclude each other")
    current = read_current_version(config.version)
    version = None
    if args.positionals:
        version = parse_version(args.positionals[0])
        if version is None or version <= current:
            raise UsageError("bad or not higher version")

    notes = read_notes(config)
    require_clean(notes)
    if not notes and "--allow-empty" not in args.flags:
        raise Refusal(["no notes"])

    if version is None:
        if level in (None, "auto"):
            level = auto_level(current, notes, config)
        version = raise_version(current, level)
    new = format_version(version)
    section, entry_count = build_section(notes, config, new, date)

    old = []
    if os.path.exists(config.changelog):
        old = split_lines(read_text(config.changelog))
    title = "## " + new
    if any(line == title or line.startswith(title + " ") for line in old):
        raise UsageError("the changelog already has " + title)
    moves = []
    if archive is not None:
        for note in notes:
            target = os.path.join(archive, new, note.filename)
            if os.path.lexists(target):
                raise UsageError("%s exists already" % target)
            check_writable(target)
            moves.append((os.path.join(config.folder, note.filename), target))
    check_writable(config.changelog)
    check_writable(config.version)

    if "--dry-run" in args.flags:
        sys.stdout.write(join_lines(section))
        return

    write_text(config.changelog, join_lines(insert_section(old, section)))
    write_text(config.version, new + "\n")
    if archive is not None:
        for source, target in moves:
            make_parent(target)
            shutil.move(source, target)
    elif not keep:
        for note in notes:
            os.remove(os.path.join(config.folder, note.filename))
    print("%s -> %s" % (format_version(current), new))
    print("notes: %d" % len(notes))
    print("entries: %d" % entry_count)


# ---------------------------------------------------------------- command line

@dataclass
class Command:
    run: object
    required: int          # number of positional arguments needed
    optional: int = 0      # number of further ones allowed
    options: tuple = ()    # options that take a value
    flags: tuple = ()


COMMANDS = {
    "add": Command(command_add, 2, 1, ("--scope", "--author")),
    "check": Command(command_check, 0, 0, ("--require",)),
    "preview": Command(command_preview, 0, 0,
                       ("--version", "--date", "--type", "--output")),
    "release": Command(command_release, 0, 1,
                       ("--date", "--bump", "--archive"),
                       ("--allow-empty", "--keep", "--dry-run")),
}


@dataclass
class Arguments:
    positionals: list = field(default_factory=list)
    values: dict = field(default_factory=dict)  # option -> list of values
    flags: set = field(default_factory=set)

    def all(self, option):
        return self.values.get(option, [])

    def get(self, option, default=None):
        return self.values[option][-1] if option in self.values else default


def looks_like_option(arg):
    # A text such as "--json is new." has blanks and so is not an option.
    return arg.startswith("--") and not any(c.isspace() for c in arg)


def parse_args(command, argv):
    args = Arguments()
    limit = command.required + command.optional
    index = 0
    while (index < len(argv) and index < limit
           and not looks_like_option(argv[index])):
        args.positionals.append(argv[index])
        index += 1
    if len(args.positionals) < command.required:
        raise UsageError("missing arguments")
    rest = iter(argv[index:])
    for arg in rest:
        if arg in command.flags:
            args.flags.add(arg)
        elif arg in command.options or arg == "--config":
            value = next(rest, None)
            if value is None:
                raise UsageError("%s needs a value" % arg)
            args.values.setdefault(arg, []).append(value)
        else:
            raise UsageError("unknown argument %s" % arg)
    return args


def run(argv):
    if not argv or argv[0] not in COMMANDS:
        raise UsageError("usage: relnotes.py add|check|preview|release ...")
    command = COMMANDS[argv[0]]
    args = parse_args(command, argv[1:])
    command.run(load_config(args.get("--config")), args)


def main():
    sys.stdout.reconfigure(errors="surrogateescape")
    sys.stderr.reconfigure(errors="backslashreplace")
    try:
        run(sys.argv[1:])
    except Refusal as refusal:
        for line in refusal.lines:
            print(line)
        return 1
    except (UsageError, OSError, RecursionError) as error:
        print("relnotes.py: %s" % error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
