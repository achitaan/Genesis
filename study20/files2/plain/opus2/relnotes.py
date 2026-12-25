#!/usr/bin/env python3
"""relnotes.py - collect release notes from small files and write the changelog."""

import json
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from datetime import date

USAGE = """usage: relnotes.py COMMAND ARGUMENTS [options]
  add ID TYPE [TEXT] [--scope SCOPE] [--author NAME]...
  check [--require ID]...
  preview [--version V] [--date DATE] [--type TYPE]... [--output FILE]
  release [VERSION] --date DATE [--bump LEVEL] [--allow-empty] [--keep | --archive DIR] [--dry-run]
all commands: [--config FILE]"""

# Bytes that are not valid text survive reading and writing unchanged.
TEXT_FORMAT = {"encoding": "utf-8", "errors": "surrogateescape"}


class Error(Exception):
    """A problem that ends the program with exit status 2."""


class Stop(Exception):
    """Ends the program with exit status 1; has the lines for standard output."""

    def __init__(self, lines):
        super().__init__()
        self.lines = lines


# ---------------------------------------------------------------- command line

FLAG, VALUE, LIST = "flag", "value", "list"

COMMON_OPTIONS = {"--config": VALUE}


def parse_arguments(args, kinds):
    """Split args into the leading arguments and a dictionary of all options.

    kinds maps each option to FLAG, VALUE or LIST. Options that are not given
    are False, None or [] in the result.
    """
    count = 0
    while count < len(args) and not args[count].startswith("--"):
        count += 1
    defaults = {FLAG: False, VALUE: None}
    options = {name: [] if kind == LIST else defaults[kind]
               for name, kind in kinds.items()}
    rest = iter(args[count:])
    for name in rest:
        if name not in kinds:
            raise Error(f"unexpected argument: {name}\n{USAGE}")
        if kinds[name] == FLAG:
            options[name] = True
            continue
        value = next(rest, None)
        if value is None:
            raise Error(f"{name} needs a value")
        if kinds[name] == LIST:
            options[name].append(value)
        else:
            options[name] = value
    return args[:count], options


# ---------------------------------------------------------------- files

def read_text(path):
    with open(path, newline="", **TEXT_FORMAT) as file:
        return file.read()


def split_lines(content):
    """The lines without LF; the last line may lack its LF."""
    lines = content.split("\n")
    if not lines[-1]:
        lines.pop()
    return lines


def is_blank(line):
    return not line.strip(" ")


def strip_blank_lines(lines, at_start=True):
    """The lines without the blank ones at the end and, if wanted, at the beginning."""
    start, end = 0, len(lines)
    while end > 0 and is_blank(lines[end - 1]):
        end -= 1
    while at_start and start < end and is_blank(lines[start]):
        start += 1
    return lines[start:end]


class Changes:
    """File changes that are collected first and carried out together."""

    def __init__(self):
        self.contents = {}
        self.moves = {}
        self.deleted = []

    def write(self, path, lines):
        self.contents[path] = "".join(line + "\n" for line in lines)

    def move(self, path, target):
        self.moves[path] = target

    def delete(self, path):
        self.deleted.append(path)

    def check(self):
        """Raise an error if a file cannot be written where it should be."""
        for path in [*self.contents, *self.moves.values()]:
            check_writable(path)

    def apply(self):
        for path, content in self.contents.items():
            make_folder_for(path)
            with open(path, "w", newline="", **TEXT_FORMAT) as file:
                file.write(content)
        for path, target in self.moves.items():
            make_folder_for(target)
            shutil.move(path, target)
        for path in self.deleted:
            os.remove(path)


def make_folder_for(path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)


def check_writable(path):
    """Raise an error if path is a folder or would need a folder where a file is."""
    if os.path.isdir(path):
        raise Error(f"{path} is a folder")
    folder = os.path.dirname(path)
    while folder and not os.path.lexists(folder):
        folder = os.path.dirname(folder)
    if folder and not os.path.isdir(folder):
        raise Error(f"{folder} is not a folder")


# ---------------------------------------------------------------- configuration

BUMP_LEVELS = ["patch", "minor", "major"]  # from low to high


@dataclass
class NoteType:
    name: str
    title: str
    bump: str


@dataclass
class Config:
    folder: str = "changes"
    changelog: str = "CHANGELOG.md"
    version: str = "VERSION"
    link: str | None = None
    types: list = field(default_factory=lambda: [
        NoteType("breaking", "Breaking changes", "major"),
        NoteType("feature", "New features", "minor"),
        NoteType("fix", "Fixes", "patch"),
        NoteType("docs", "Documentation", "patch"),
    ])

    def has_type(self, name):
        return any(note_type.name == name for note_type in self.types)

    def require_type(self, name):
        if not self.has_type(name):
            raise Error(f"type {name} is not configured")


def read_config(path):
    """Read the configuration; path is None if it was not given."""
    if path is None:
        path = "relnotes.json"
        if not os.path.lexists(path):
            return Config()
    try:
        members = json.loads(read_text(path))
    except ValueError as error:
        raise Error(f"{path}: not valid JSON: {error}") from error
    if not isinstance(members, dict):
        raise Error(f"{path}: not a JSON object")
    for name, value in members.items():
        if name == "types":
            members[name] = parse_types(value, path)
        elif name not in ("folder", "changelog", "version", "link"):
            raise Error(f"{path}: unknown member {name}")
        elif not isinstance(value, str):
            raise Error(f"{path}: {name} must be a text")
    return Config(**members)


def parse_types(items, path):
    """The note types of the member "types"."""
    if not isinstance(items, list) or not items:
        raise Error(f"{path}: types must be a list that is not empty")
    types = []
    for item in items:
        if not isinstance(item, dict) or item.keys() != {"name", "title", "bump"}:
            raise Error(f"{path}: a type must have name, title and bump")
        if not all(isinstance(value, str) for value in item.values()):
            raise Error(f"{path}: name, title and bump must be texts")
        note_type = NoteType(**item)
        if not re.fullmatch("[a-z]+", note_type.name):
            raise Error(f"{path}: bad type name {note_type.name}")
        if note_type.bump not in BUMP_LEVELS:
            raise Error(f"{path}: bad bump {note_type.bump}")
        if any(other.name == note_type.name for other in types):
            raise Error(f"{path}: type {note_type.name} occurs twice")
        types.append(note_type)
    return types


# ---------------------------------------------------------------- notes

ID = "[A-Za-z0-9_-]+"
NOTE_NAME = re.compile(rf"({ID})\.([a-z]+)(?:\.([2-9]|[1-9][0-9]+))?\.md")
HEADER = re.compile(r"@(scope|author) (.*)", re.DOTALL)


class NoteProblem(Exception):
    """What is wrong with a note file."""


@dataclass
class Note:
    id: str
    type: str
    number: int     # 0 if the file name has none
    scope: str | None
    authors: list
    text: list      # lines

    @property
    def order(self):
        if self.id.isdigit():
            return 0, int(self.id), self.id, self.number
        return 1, 0, self.id, self.number


def clean_text(lines):
    return strip_blank_lines([line.rstrip(" ") for line in lines])


def has_heading(text):
    return any(line.startswith("#") for line in text)


def note_filename(note_id, type_name, number):
    return f"{note_id}.{type_name}.{number}.md" if number else f"{note_id}.{type_name}.md"


def parse_headers(lines):
    """The scope, the authors and the number of the header lines at the top."""
    scope = None
    authors = []
    for count, line in enumerate(lines):
        if not line.startswith("@"):
            return scope, authors, count
        match = HEADER.fullmatch(line)
        value = match[2].strip(" ") if match else ""
        if not value or (match[1] == "scope" and scope is not None):
            raise NoteProblem("bad header " + line.rstrip(" "))
        if match[1] == "scope":
            scope = value
        else:
            authors.append(value)
    return scope, authors, len(lines)


def read_note(folder, filename, config):
    """Read a note file; raises NoteProblem with its first problem."""
    match = NOTE_NAME.fullmatch(filename)
    if not match:
        raise NoteProblem("bad name")
    note_id, type_name, number = match.groups()
    if not config.has_type(type_name):
        raise NoteProblem(f"unknown type {type_name}")
    lines = split_lines(read_text(os.path.join(folder, filename)))
    scope, authors, header_count = parse_headers(lines)
    text = clean_text(lines[header_count:])
    if not text:
        raise NoteProblem("no text")
    if has_heading(text):
        raise NoteProblem("heading in text")
    return Note(note_id, type_name, int(number or 0), scope, authors, text)


class NoteFolder:
    """The notes in the folder of the note files.

    notes has the notes without problems by file name, problems the lines that
    report the others.
    """

    def __init__(self, config):
        self.notes = {}
        self.problems = []
        for filename in list_note_files(config.folder):
            try:
                self.notes[filename] = read_note(config.folder, filename, config)
            except NoteProblem as problem:
                self.problems.append(f"{filename}: {problem}")

    def require_no_problems(self):
        if self.problems:
            raise Stop(self.problems)


def list_note_files(folder):
    """The names of all files that should be notes, sorted."""
    if not os.path.lexists(folder):
        return []
    return sorted(name for name in os.listdir(folder)
                  if name != "README.md" and not name.startswith(".")
                  and not os.path.isdir(os.path.join(folder, name)))


# ---------------------------------------------------------------- the section

@dataclass
class ChangeEntry:
    """One entry of a section, made of all notes that say the same."""
    notes: list

    @property
    def scope(self):
        return self.notes[0].scope

    def lines(self, link):
        first, *others = self.notes[0].text
        scope = f"**{self.scope}:** " if self.scope is not None else ""
        lines = [f"- {scope}{first}"] + ["  " + line if line else "" for line in others]
        lines[-1] += f" ({self._reference(link)})"
        return lines

    def _reference(self, link):
        ids = unique(note.id for note in self.notes)
        authors = unique(name for note in self.notes for name in note.authors)
        reference = ", ".join(show_id(note_id, link) for note_id in ids)
        if authors:
            reference += ", by " + join_names(authors)
        return reference


def unique(items):
    return list(dict.fromkeys(items))


def join_names(names):
    """A; A and B; A, B and C."""
    *others, last = names
    return f"{', '.join(others)} and {last}" if others else last


def show_id(note_id, link):
    shown = "#" + note_id if note_id.isdigit() else note_id
    return shown if link is None else f"[{shown}]({link.replace('{id}', note_id)})"


def collect_entries(notes):
    """The entries for notes of one type, in the order of the section."""
    entries = {}
    for note in sorted(notes, key=lambda note: note.order):
        entries.setdefault((note.scope, tuple(note.text)), ChangeEntry([])).notes.append(note)
    return sorted(entries.values(),
                  key=lambda entry: (entry.scope is not None, entry.scope or ""))


def make_section(version, day, notes, config):
    """The lines of the section for the notes and the number of its entries."""
    lines = [f"## {version}" if day is None else f"## {version} ({day})"]
    entry_count = 0
    for note_type in config.types:
        entries = collect_entries(note for note in notes if note.type == note_type.name)
        if entries:
            lines += ["", f"### {note_type.title}", ""]
        for entry in entries:
            lines += entry.lines(config.link)
        entry_count += len(entries)
    if not notes:
        lines += ["", "No notable changes."]
    return lines, entry_count


# ---------------------------------------------------------------- versions

VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")


def parse_version(text):
    """The three numbers of a version."""
    match = VERSION.fullmatch(text)
    if not match:
        raise Error(f"not a version: {text}")
    return tuple(map(int, match.groups()))


def format_version(version):
    return ".".join(map(str, version))


def read_version(path):
    """The current version from the version file."""
    if not os.path.lexists(path):
        return 0, 0, 0
    return parse_version(read_text(path).strip(" \n"))


def automatic_bump(current, notes, config):
    """The highest bump of the types that have notes."""
    used = {note.type for note in notes}
    bumps = [note_type.bump for note_type in config.types if note_type.name in used]
    level = max(bumps, key=BUMP_LEVELS.index, default="patch")
    return "minor" if level == "major" and current[0] == 0 else level


def raise_version(version, level):
    major, minor, patch = version
    if level == "major":
        return major + 1, 0, 0
    if level == "minor":
        return major, minor + 1, 0
    return major, minor, patch + 1


# ---------------------------------------------------------------- changelog

def read_changelog(path):
    return split_lines(read_text(path)) if os.path.lexists(path) else []


def has_section(changelog, version):
    heading = f"## {version}"
    return any(line == heading or line.startswith(heading + " ") for line in changelog)


def add_section(changelog, section):
    """The lines of the changelog with the new section."""
    for place, line in enumerate(changelog):
        if line.startswith("## "):
            before, after = changelog[:place], changelog[place:]
            gap = [""] if before and not is_blank(before[-1]) else []
            return before + gap + section + [""] + after
    before = strip_blank_lines(changelog, at_start=False) or ["# Changelog"]
    return before + [""] + section


# ---------------------------------------------------------------- commands

# Each command is a function (arguments, options, config) that returns its
# output lines and does its file changes itself.

def require_no_arguments(arguments):
    if arguments:
        raise Error(f"unexpected argument: {arguments[0]}\n{USAGE}")


def header_value(value, option):
    """The value of a header line from the command line."""
    value = value.strip(" ")
    if not value or "\n" in value:
        raise Error(f"bad value for {option}")
    return value


def command_add(arguments, options, config):
    if len(arguments) not in (2, 3):
        raise Error("add needs ID, TYPE and perhaps TEXT")
    note_id, type_name, *texts = arguments
    if not re.fullmatch(ID, note_id):
        raise Error(f"bad ID: {note_id}")
    config.require_type(type_name)
    headers = []
    if options["--scope"] is not None:
        headers.append("@scope " + header_value(options["--scope"], "--scope"))
    headers += ["@author " + header_value(name, "--author") for name in options["--author"]]

    content = texts[0] if texts else sys.stdin.read()
    text = clean_text(split_lines(content))
    if not text or has_heading(text) or text[0].startswith("@"):
        raise Error("the text is empty, has a heading or begins with @")

    number = 0
    path = os.path.join(config.folder, note_filename(note_id, type_name, number))
    while os.path.lexists(path):
        number = max(number + 1, 2)
        path = os.path.join(config.folder, note_filename(note_id, type_name, number))
    changes = Changes()
    changes.write(path, headers + text)
    changes.check()
    changes.apply()
    return [f"added {path}"]


def command_check(arguments, options, config):
    require_no_arguments(arguments)
    folder = NoteFolder(config)
    present = {note.id for note in folder.notes.values()}
    lines = folder.problems + [f"missing note for {note_id}" for note_id in options["--require"]
                               if note_id not in present]
    if lines:
        raise Stop(lines)
    return [f"{len(folder.notes)} notes ok"]


def command_preview(arguments, options, config):
    require_no_arguments(arguments)
    for name in options["--type"]:
        config.require_type(name)
    folder = NoteFolder(config)
    folder.require_no_problems()
    notes = [note for note in folder.notes.values()
             if not options["--type"] or note.type in options["--type"]]
    if not notes:
        raise Stop(["no notes"])
    version = "Unreleased" if options["--version"] is None else options["--version"]
    section, _ = make_section(version, options["--date"], notes, config)
    if options["--output"] is None:
        return section
    changes = Changes()
    changes.write(options["--output"], section)
    changes.check()
    changes.apply()
    return []


def check_date(text):
    """Raise an error if text is not a real day in the form YYYY-MM-DD."""
    match = re.fullmatch("([0-9]{4})-([0-9]{2})-([0-9]{2})", text or "")
    try:
        if match:
            date(*map(int, match.groups()))
            return
    except ValueError:
        pass
    raise Error("--date must be a day, YYYY-MM-DD")


def command_release(arguments, options, config):
    if len(arguments) > 1:
        raise Error(f"unexpected argument: {arguments[1]}\n{USAGE}")
    day, bump, archive = options["--date"], options["--bump"], options["--archive"]
    check_date(day)
    if bump not in (None, "auto", *BUMP_LEVELS):
        raise Error("--bump must be major, minor, patch or auto")
    if arguments and bump is not None:
        raise Error("VERSION and --bump cannot be used together")
    if options["--keep"] and archive is not None:
        raise Error("--keep and --archive cannot be used together")
    current = read_version(config.version)
    wanted = parse_version(arguments[0]) if arguments else None
    if wanted is not None and wanted <= current:
        raise Error(f"{arguments[0]} is not higher than {format_version(current)}")

    folder = NoteFolder(config)
    folder.require_no_problems()
    notes = list(folder.notes.values())
    if not notes and not options["--allow-empty"]:
        raise Stop(["no notes"])

    if wanted is None:
        level = automatic_bump(current, notes, config) if bump in (None, "auto") else bump
        wanted = raise_version(current, level)
    version = format_version(wanted)
    section, entry_count = make_section(version, day, notes, config)
    changelog = read_changelog(config.changelog)
    if has_section(changelog, version):
        raise Error(f"{config.changelog} has a section for {version} already")

    changes = Changes()
    changes.write(config.changelog, add_section(changelog, section))
    changes.write(config.version, [version])
    if not options["--keep"]:
        plan_note_removal(changes, config.folder, folder.notes,
                          None if archive is None else os.path.join(archive, version))
    changes.check()
    if options["--dry-run"]:
        return section
    changes.apply()
    return [f"{format_version(current)} -> {version}",
            f"notes: {len(notes)}", f"entries: {entry_count}"]


def plan_note_removal(changes, folder, filenames, archive):
    """Plan to move the note files to the folder archive, or to delete them if it is None."""
    for filename in filenames:
        path = os.path.join(folder, filename)
        if archive is None:
            changes.delete(path)
            continue
        target = os.path.join(archive, filename)
        if os.path.lexists(target):
            raise Error(f"{target} exists already")
        changes.move(path, target)


# ---------------------------------------------------------------- main program

COMMANDS = {
    "add": (command_add, {"--scope": VALUE, "--author": LIST}),
    "check": (command_check, {"--require": LIST}),
    "preview": (command_preview, {"--version": VALUE, "--date": VALUE, "--type": LIST,
                                  "--output": VALUE}),
    "release": (command_release, {"--date": VALUE, "--bump": VALUE, "--allow-empty": FLAG,
                                  "--keep": FLAG, "--archive": VALUE, "--dry-run": FLAG}),
}


def run(args):
    if not args or args[0] not in COMMANDS:
        raise Error(USAGE)
    command, kinds = COMMANDS[args[0]]
    arguments, options = parse_arguments(args[1:], {**COMMON_OPTIONS, **kinds})
    return command(arguments, options, read_config(options["--config"]))


def main():
    sys.stdin.reconfigure(newline="", **TEXT_FORMAT)
    sys.stdout.reconfigure(errors="surrogateescape")
    try:
        lines = run(sys.argv[1:])
        status = 0
    except Stop as stop:
        lines = stop.lines
        status = 1
    except (Error, OSError) as error:
        print(f"relnotes.py: {error}", file=sys.stderr)
        return 2
    sys.stdout.write("".join(line + "\n" for line in lines))
    return status


if __name__ == "__main__":
    sys.exit(main())
