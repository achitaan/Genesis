#!/usr/bin/env python3
"""relnotes.py - collect release notes from small files and write the changelog.

Every command first reads and checks everything it needs. Files are changed only
when nothing can be wrong any more, and output is printed last.
"""

import datetime
import json
import os
import re
import sys
from dataclasses import dataclass, field
from types import SimpleNamespace

DEFAULT_CONFIG_FILE = "relnotes.json"
LEVELS = ("patch", "minor", "major")        # from low to high
ID = r"[A-Za-z0-9_-]+"
NOTE_NAME = re.compile(rf"({ID})\.([a-z]+)(?:\.([2-9]|[1-9][0-9]+))?\.md")


class RelnotesError(Exception):
    """An error with exit status 2 and nothing on standard output."""


class Refused(Exception):
    """The command stops with exit status 1; the text goes to standard output."""


# ---------------------------------------------------------------- command line

@dataclass
class CommandSpec:
    """The arguments and options of one command."""
    arguments: tuple = ()
    optional: tuple = ()
    single: tuple = ()
    repeatable: tuple = ()
    flags: tuple = ()


COMMANDS = {
    "add": CommandSpec(arguments=("id", "type"), optional=("text",),
                       single=("scope",), repeatable=("author",)),
    "check": CommandSpec(repeatable=("require",)),
    "preview": CommandSpec(single=("version", "date", "output"), repeatable=("type",)),
    "release": CommandSpec(optional=("version",), single=("date", "bump", "archive"),
                           flags=("allow_empty", "keep", "dry_run")),
}


def parse_command_line(args):
    """Return (command, namespace with all its arguments and options)."""
    if not args or args[0] not in COMMANDS:
        raise RelnotesError("usage: relnotes.py add|check|preview|release ...")
    command, spec = args[0], COMMANDS[args[0]]
    first_option = next((i for i, arg in enumerate(args) if arg.startswith("--")),
                        len(args))
    given = args[1:first_option]
    names = spec.arguments + spec.optional
    if not len(spec.arguments) <= len(given) <= len(names):
        raise RelnotesError(f"wrong number of arguments for {command}")
    single = spec.single + ("config",)
    values = {name: None for name in names + single}
    values.update({name: [] for name in spec.repeatable})
    values.update({name: False for name in spec.flags})
    values.update(zip(names, given))
    parse_options(args[first_option:], spec, single, values)
    return command, SimpleNamespace(**values)


def parse_options(args, spec, single, values):
    rest = iter(args)
    for option in rest:
        name = option[2:].replace("-", "_")
        if option != "--" + name.replace("_", "-"):
            raise RelnotesError(f"unexpected argument {option!r}")
        if name in spec.flags:
            values[name] = True
        elif name in single or name in spec.repeatable:
            value = next(rest, None)
            if value is None:
                raise RelnotesError(f"{option} needs a value")
            if name in single:
                values[name] = value
            else:
                values[name].append(value)
        else:
            raise RelnotesError(f"unknown option {option}")


# ----------------------------------------------------------------------- files

def read_text(path):
    with open(path, "rb") as file:
        return os.fsdecode(file.read())


def read_optional(path):
    """Return the text of a file, or None if there is no such file."""
    try:
        return read_text(path)
    except FileNotFoundError:
        return None


def write_text(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as file:
        file.write(os.fsencode(text))


def split_lines(text):
    """Return the lines of text without LF; a last LF does not begin a line."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def join_lines(lines):
    return "".join(line + "\n" for line in lines)


def is_blank(line):
    return not line.strip(" ")


# --------------------------------------------------------------- configuration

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
    link: str = None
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
            raise RelnotesError(f"type {name!r} is not configured")


def load_config(path):
    text = read_optional(DEFAULT_CONFIG_FILE) if path is None else read_text(path)
    if text is None:
        return Config()
    try:
        members = json.loads(text)
    except ValueError as error:
        raise RelnotesError(f"bad configuration: {error}")
    if not isinstance(members, dict):
        raise RelnotesError("bad configuration: not an object")
    for name, value in members.items():
        if name == "types":
            members[name] = parse_types(value)
        elif name not in ("folder", "changelog", "version", "link"):
            raise RelnotesError(f"bad configuration: unknown member {name!r}")
        elif not isinstance(value, str):
            raise RelnotesError(f"bad configuration: {name} is not a text")
    return Config(**members)


def parse_types(value):
    if not isinstance(value, list) or not value:
        raise RelnotesError("bad configuration: types is not a list with items")
    types = [parse_type(item) for item in value]
    if len({note_type.name for note_type in types}) < len(types):
        raise RelnotesError("bad configuration: a type occurs twice")
    return types


def parse_type(item):
    if (not isinstance(item, dict) or item.keys() != {"name", "title", "bump"}
            or not all(isinstance(text, str) for text in item.values())
            or not re.fullmatch("[a-z]+", item["name"])
            or item["bump"] not in LEVELS):
        raise RelnotesError(f"bad configuration: bad type {item!r}")
    return NoteType(**item)


# ----------------------------------------------------------------------- notes

class NoteProblem(Exception):
    """What check reports about a note file."""


@dataclass
class Note:
    filename: str
    id: str
    type: str
    number: int         # 1 for a file name without N
    scope: str
    authors: list
    text: list          # the cleaned lines

    def sort_key(self):
        if re.fullmatch("[0-9]+", self.id):
            return 0, int(self.id), self.id, self.number
        return 1, 0, self.id, self.number


def note_filename(note_id, note_type, number):
    suffix = "" if number == 1 else f".{number}"
    return f"{note_id}.{note_type}{suffix}.md"


def clean_text(lines):
    """Remove spaces at line ends and blank lines at the beginning and end."""
    lines = [line.rstrip(" ") for line in lines]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return lines


def text_problem(text):
    if not text:
        return "no text"
    if any(line.startswith("#") for line in text):
        return "heading in text"
    return None


def parse_headers(lines):
    """Return (scope, authors, the lines after the headers)."""
    scope, authors = None, []
    for position, line in enumerate(lines):
        if not line.startswith("@"):
            return scope, authors, lines[position:]
        word, _, value = line.partition(" ")
        value = value.strip(" ")
        if value and word == "@author":
            authors.append(value)
        elif value and word == "@scope" and scope is None:
            scope = value
        else:
            raise NoteProblem("bad header " + line.rstrip(" "))
    return scope, authors, []


def read_note(config, filename):
    match = NOTE_NAME.fullmatch(filename)
    if not match:
        raise NoteProblem("bad name")
    note_id, note_type, number = match.groups()
    if not config.has_type(note_type):
        raise NoteProblem(f"unknown type {note_type}")
    content = split_lines(read_text(os.path.join(config.folder, filename)))
    scope, authors, rest = parse_headers(content)
    text = clean_text(rest)
    if problem := text_problem(text):
        raise NoteProblem(problem)
    return Note(filename, note_id, note_type, int(number or 1), scope, authors, text)


def list_note_files(folder):
    try:
        names = os.listdir(folder)
    except FileNotFoundError:
        return []
    return sorted(name for name in names
                  if name != "README.md" and not name.startswith(".")
                  and not os.path.isdir(os.path.join(folder, name)))


def read_notes(config):
    """Return (the notes without problems in their order, the problem lines)."""
    notes, problems = [], []
    for filename in list_note_files(config.folder):
        try:
            notes.append(read_note(config, filename))
        except NoteProblem as problem:
            problems.append(f"{filename}: {problem}")
    return sorted(notes, key=Note.sort_key), problems


def read_good_notes(config):
    notes, problems = read_notes(config)
    if problems:
        raise Refused(join_lines(problems))
    return notes


# ----------------------------------------------------------------- the section

@dataclass
class Entry:
    """One item of the changelog: all notes of a type with equal contents."""
    scope: str
    text: list
    ids: list = field(default_factory=list)
    authors: list = field(default_factory=list)

    def add(self, note):
        self.ids = unique(self.ids + [note.id])
        self.authors = unique(self.authors + note.authors)

    def sort_key(self):
        return self.scope is not None, self.scope or ""

    def lines(self, link):
        first, *others = self.text
        scope = "" if self.scope is None else f"**{self.scope}:** "
        lines = [f"- {scope}{first}"]
        lines += ["  " + line if line else "" for line in others]
        lines[-1] += f" ({self._reference(link)})"
        return lines

    def _reference(self, link):
        reference = ", ".join(format_id(note_id, link) for note_id in self.ids)
        if self.authors:
            reference += ", by " + format_names(self.authors)
        return reference


def unique(items):
    return list(dict.fromkeys(items))


def format_id(note_id, link):
    label = "#" + note_id if note_id.isdigit() else note_id
    if link is None:
        return label
    return f"[{label}]({link.replace('{id}', note_id)})"


def format_names(names):
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def collect_entries(notes):
    entries = {}
    for note in notes:
        key = (note.scope, *note.text)
        entries.setdefault(key, Entry(note.scope, note.text)).add(note)
    return sorted(entries.values(), key=Entry.sort_key)


@dataclass
class Section:
    lines: list
    entry_count: int


def make_section(config, notes, version, date):
    """Make the section for notes, which are in order."""
    lines = [f"## {version}" + ("" if date is None else f" ({date})")]
    entry_count = 0
    for note_type in config.types:
        entries = collect_entries(n for n in notes if n.type == note_type.name)
        if entries:
            lines += ["", f"### {note_type.title}", ""]
        for entry in entries:
            lines += entry.lines(config.link)
        entry_count += len(entries)
    if not notes:
        lines += ["", "No notable changes."]
    return Section(lines, entry_count)


# -------------------------------------------------------------------- versions

def parse_version(text):
    """Return the version as a tuple of three numbers."""
    number = "(0|[1-9][0-9]*)"
    match = re.fullmatch(rf"{number}\.{number}\.{number}", text)
    if not match:
        raise RelnotesError(f"bad version {text!r}")
    return tuple(int(part) for part in match.groups())


def format_version(version):
    return ".".join(str(part) for part in version)


def read_current_version(path):
    text = read_optional(path)
    return (0, 0, 0) if text is None else parse_version(text.strip(" \n"))


def raise_version(version, level):
    major, minor, patch = version
    if level == "major":
        return major + 1, 0, 0
    if level == "minor":
        return major, minor + 1, 0
    return major, minor, patch + 1


def automatic_level(config, notes, current):
    used = {note.type for note in notes}
    levels = [note_type.bump for note_type in config.types if note_type.name in used]
    level = max(levels, key=LEVELS.index, default="patch")
    return "minor" if level == "major" and current[0] == 0 else level


# ------------------------------------------------------------------- changelog

def insert_section(changelog, section):
    """Return the lines of the changelog with the lines of the section added."""
    place = next((i for i, line in enumerate(changelog) if line.startswith("## ")), None)
    if place is not None:
        before, after = changelog[:place], changelog[place:]
        gap = [""] if before and not is_blank(before[-1]) else []
        return before + gap + section + [""] + after
    end = len(changelog)
    while end and is_blank(changelog[end - 1]):
        end -= 1
    return (changelog[:end] or ["# Changelog"]) + [""] + section


def has_version(changelog, version):
    heading = f"## {version}"
    return any(line == heading or line.startswith(heading + " ") for line in changelog)


# -------------------------------------------------------------------- commands

def command_add(options, config):
    if not re.fullmatch(ID, options.id):
        raise RelnotesError(f"bad ID {options.id!r}")
    config.require_type(options.type)
    headers = []
    if options.scope is not None:
        headers.append("@scope " + header_value(options.scope))
    headers += ["@author " + header_value(author) for author in options.author]
    source = options.text
    if source is None:
        source = os.fsdecode(sys.stdin.buffer.read())
    text = clean_text(source.split("\n"))
    if problem := text_problem(text):
        raise RelnotesError(problem)
    if text[0].startswith("@"):
        raise RelnotesError('the text begins with "@"')
    path = free_note_path(config.folder, options.id, options.type)
    write_text(path, join_lines(headers + text))
    return 0, f"added {path}\n"


def header_value(text):
    value = text.strip(" ")
    if not value or "\n" in value:
        raise RelnotesError(f"bad scope or author {text!r}")
    return value


def free_note_path(folder, note_id, note_type):
    number = 1
    while True:
        path = os.path.join(folder, note_filename(note_id, note_type, number))
        if not os.path.lexists(path):
            return path
        number += 1


def command_check(options, config):
    notes, lines = read_notes(config)
    good_ids = {note.id for note in notes}
    lines += [f"missing note for {note_id}" for note_id in options.require
              if note_id not in good_ids]
    if lines:
        raise Refused(join_lines(lines))
    return 0, f"{len(notes)} notes ok\n"


def command_preview(options, config):
    for name in options.type:
        config.require_type(name)
    notes = read_good_notes(config)
    if options.type:
        notes = [note for note in notes if note.type in options.type]
    if not notes:
        raise Refused("no notes\n")
    version = "Unreleased" if options.version is None else options.version
    text = join_lines(make_section(config, notes, version, options.date).lines)
    if options.output is None:
        return 0, text
    write_text(options.output, text)
    return 0, ""


def command_release(options, config):
    check_release_options(options)
    current = read_current_version(config.version)
    if options.version is not None and parse_version(options.version) <= current:
        raise RelnotesError(f"{options.version} is not higher than "
                            f"{format_version(current)}")
    changelog = split_lines(read_optional(config.changelog) or "")
    notes = read_good_notes(config)
    if not notes and not options.allow_empty:
        raise Refused("no notes\n")

    version = format_version(choose_version(options, config, notes, current))
    if has_version(changelog, version):
        raise RelnotesError(f"the changelog has version {version} already")
    archive = None
    if options.archive is not None:
        archive = os.path.join(options.archive, version)
        check_archive(archive, notes)

    section = make_section(config, notes, version, options.date)
    if options.dry_run:
        return 0, join_lines(section.lines)
    write_text(config.changelog, join_lines(insert_section(changelog, section.lines)))
    write_text(config.version, version + "\n")
    if not options.keep:
        clear_notes(config.folder, notes, archive)
    return 0, (f"{format_version(current)} -> {version}\n"
               f"notes: {len(notes)}\nentries: {section.entry_count}\n")


def check_release_options(options):
    if options.date is None or not is_date(options.date):
        raise RelnotesError("--date needs a day in the form YYYY-MM-DD")
    if options.version is not None and options.bump is not None:
        raise RelnotesError("VERSION and --bump cannot be used together")
    if options.bump not in (None, "auto", *LEVELS):
        raise RelnotesError(f"bad level {options.bump!r}")
    if options.keep and options.archive is not None:
        raise RelnotesError("--keep and --archive cannot be used together")


def is_date(text):
    if not re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        return False
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def choose_version(options, config, notes, current):
    if options.version is not None:
        return parse_version(options.version)
    level = options.bump
    if level in (None, "auto"):
        level = automatic_level(config, notes, current)
    return raise_version(current, level)


def check_archive(archive, notes):
    """Make sure that the notes can be moved to the folder archive."""
    for note in notes:
        path = os.path.join(archive, note.filename)
        if os.path.lexists(path):
            raise RelnotesError(f"{path} exists already")
    folder = archive
    while folder and not os.path.lexists(folder):
        folder = os.path.dirname(folder)
    if folder and not os.path.isdir(folder):
        raise RelnotesError(f"{folder} is not a folder")


def clear_notes(folder, notes, archive):
    """Move the note files to the folder archive, or delete them if it is None."""
    for note in notes:
        path = os.path.join(folder, note.filename)
        if archive is None:
            os.remove(path)
        else:
            target = os.path.join(archive, note.filename)
            write_text(target, read_text(path))
            os.remove(path)


# ---------------------------------------------------------------- main program

COMMAND_FUNCTIONS = {
    "add": command_add,
    "check": command_check,
    "preview": command_preview,
    "release": command_release,
}


def main():
    try:
        command, options = parse_command_line(sys.argv[1:])
        config = load_config(options.config)
        status, output = COMMAND_FUNCTIONS[command](options, config)
    except Refused as refusal:
        status, output = 1, str(refusal)
    except (RelnotesError, OSError) as error:
        print(f"relnotes.py: {error}", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(os.fsencode(output))
    return status


if __name__ == "__main__":
    sys.exit(main())
