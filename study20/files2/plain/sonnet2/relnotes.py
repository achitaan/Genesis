#!/usr/bin/env python3
"""relnotes.py - collect release notes from small files and write the changelog.

Each command first validates everything it depends on and only then changes
files. The order of the checks in preview and release matters: usage errors
(status 2), then problems of notes and "no notes" (status 1), then conflicts
with what is already there (status 2).
"""

import datetime
import json
import os
import re
import shutil
import sys
from dataclasses import dataclass, field

DEFAULT_CONFIG = "relnotes.json"
BUMPS = ("patch", "minor", "major")  # from low to high
NOTE_ID = re.compile(r"[A-Za-z0-9_-]+")
NOTE_NAME = re.compile(
    r"([A-Za-z0-9_-]+)\.([a-z]+)(?:\.([2-9]|[1-9][0-9]+))?\.md")
HEADER = re.compile(r"@(scope|author) (.*)")
NUMBER = r"(0|[1-9][0-9]*)"
VERSION = re.compile(rf"{NUMBER}\.{NUMBER}\.{NUMBER}")


class Error(Exception):
    """Wrong usage, a bad configuration or another reason to exit with 2."""


class Refusal(Exception):
    """Reason to exit with status 1; carries the lines to print."""

    def __init__(self, lines):
        super().__init__(lines)
        self.lines = lines


# ---------------------------------------------------------------- files

ENCODING = {"encoding": "utf-8", "errors": "surrogateescape"}


def read_text(path):
    try:
        with open(path, newline="", **ENCODING) as handle:
            return handle.read()
    except OSError as error:
        raise Error(f"cannot read {path}: {error.strerror}") from error


def split_lines(content):
    """The lines of a text whose last line may lack its LF."""
    lines = content.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def join_lines(lines):
    return "".join(line + "\n" for line in lines)


def is_blank(line):
    return not line.strip(" ")


def check_folder_place(folder):
    """Fail early if `folder` cannot be created or is not a folder."""
    while folder and not os.path.exists(folder):
        folder = os.path.dirname(folder)
    if folder and not os.path.isdir(folder):
        raise Error(f"{folder} is not a folder")


def check_file_place(path):
    if not path or os.path.isdir(path):
        raise Error(f"cannot write a file at {path!r}")
    check_folder_place(os.path.dirname(path))


def write_text(path, content):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", newline="", **ENCODING) as handle:
        handle.write(content)


# ---------------------------------------------------------------- configuration

@dataclass(frozen=True)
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
    types: tuple = (
        NoteType("breaking", "Breaking changes", "major"),
        NoteType("feature", "New features", "minor"),
        NoteType("fix", "Fixes", "patch"),
        NoteType("docs", "Documentation", "patch"),
    )

    def type_names(self):
        return [note_type.name for note_type in self.types]


def parse_types(value):
    if not isinstance(value, list) or not value:
        raise Error("types must be a list that is not empty")
    types = []
    for item in value:
        if not (isinstance(item, dict)
                and set(item) == {"name", "title", "bump"}
                and all(isinstance(text, str) for text in item.values())
                and re.fullmatch("[a-z]+", item["name"])
                and item["bump"] in BUMPS):
            raise Error(f"bad type in configuration: {item!r}")
        types.append(NoteType(**item))
    if len({note_type.name for note_type in types}) != len(types):
        raise Error("a type name occurs twice")
    return tuple(types)


def load_config(path):
    config = Config()
    if path is None:
        if not os.path.exists(DEFAULT_CONFIG):
            return config
        path = DEFAULT_CONFIG
    try:
        data = json.loads(read_text(path))
    except (ValueError, RecursionError) as error:
        raise Error(f"bad configuration {path}: {error}") from error
    if not isinstance(data, dict):
        raise Error(f"bad configuration {path}: not an object")
    for key, value in data.items():
        if key == "types":
            config.types = parse_types(value)
        elif (key in ("folder", "changelog", "version", "link")
                and isinstance(value, str)):
            setattr(config, key, value)
        else:
            raise Error(f"bad configuration member: {key}")
    return config


# ---------------------------------------------------------------- notes

@dataclass
class Note:
    file: str
    id: str
    type: str
    number: int  # 1 for the file without a number
    scope: str = None
    authors: list = field(default_factory=list)
    text: tuple = ()

    @property
    def order(self):
        if self.id.isdigit():
            return 0, int(self.id), self.id, self.number
        return 1, 0, self.id, self.number


def clean_text(lines):
    """Remove spaces at line ends and blank lines at both ends."""
    lines = [line.rstrip(" ") for line in lines]
    while lines and not lines[0]:
        del lines[0]
    while lines and not lines[-1]:
        del lines[-1]
    return tuple(lines)


def has_heading(text):
    return any(line.startswith("#") for line in text)


def parse_note(path, name, known_types):
    """Return (note, None) for a good note and (None, problem) otherwise."""
    match = NOTE_NAME.fullmatch(name)
    if not match:
        return None, "bad name"
    note_id, type_name, number = match.groups()
    if type_name not in known_types:
        return None, f"unknown type {type_name}"
    note = Note(name, note_id, type_name, int(number or 1))

    lines = split_lines(read_text(path))
    body = 0
    while body < len(lines) and lines[body].startswith("@"):
        line = lines[body].rstrip(" ")
        header = HEADER.fullmatch(line)
        value = header.group(2).strip(" ") if header else ""
        if not value or (header.group(1) == "scope" and note.scope):
            return None, f"bad header {line}"
        if header.group(1) == "scope":
            note.scope = value
        else:
            note.authors.append(value)
        body += 1

    note.text = clean_text(lines[body:])
    if not note.text:
        return None, "no text"
    if has_heading(note.text):
        return None, "heading in text"
    return note, None


def load_notes(config):
    """All good notes in order, and the problem lines sorted by file name."""
    folder = config.folder
    check_folder_place(folder)
    names = os.listdir(folder) if os.path.isdir(folder) else []
    notes, problems = [], []
    for name in sorted(names):
        path = os.path.join(folder, name)
        if name.startswith(".") or name == "README.md" or os.path.isdir(path):
            continue
        note, problem = parse_note(path, name, config.type_names())
        if problem:
            problems.append(f"{name}: {problem}")
        else:
            notes.append(note)
    notes.sort(key=lambda note: note.order)
    return notes, problems


# ---------------------------------------------------------------- the section

def unique(items):
    return list(dict.fromkeys(items))


def names_in_prose(names):
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def reference(notes, link):
    def shown(note_id):
        label = "#" + note_id if note_id.isdigit() else note_id
        if link is None:
            return label
        return f"[{label}]({link.replace('{id}', note_id)})"

    result = ", ".join(shown(i) for i in unique(note.id for note in notes))
    authors = unique(a for note in notes for a in note.authors)
    if authors:
        result += ", by " + names_in_prose(authors)
    return f"({result})"


def group_entries(notes):
    """Lists of notes that become one entry, in the order of the section."""
    entries = {}
    for note in notes:
        entries.setdefault((note.scope, note.text), []).append(note)
    return sorted(entries.values(),
                  key=lambda e: (e[0].scope is not None, e[0].scope or ""))


def entry_lines(notes, link):
    first = notes[0]
    scope = f"**{first.scope}:** " if first.scope else ""
    lines = [f"- {scope}{first.text[0]}"]
    lines += [f"  {line}" if line else "" for line in first.text[1:]]
    lines[-1] += " " + reference(notes, link)
    return lines


def heading(version, date):
    return f"## {version}" + ("" if date is None else f" ({date})")


def build_section(config, notes, version, date):
    """The lines of the section and the number of its entries."""
    lines = [heading(version, date)]
    count = 0
    for note_type in config.types:
        entries = group_entries(
            [note for note in notes if note.type == note_type.name])
        if not entries:
            continue
        count += len(entries)
        lines += ["", f"### {note_type.title}", ""]
        for entry in entries:
            lines += entry_lines(entry, config.link)
    return lines, count


def insert_section(changelog, section):
    """The new changelog; `changelog` is None if there is no file."""
    lines = split_lines(changelog or "")
    if all(map(is_blank, lines)):
        return join_lines(["# Changelog", "", *section])
    place = next(
        (i for i, line in enumerate(lines) if line.startswith("## ")), None)
    if place is None:
        while is_blank(lines[-1]):
            lines.pop()
        return join_lines([*lines, "", *section])
    gap = [""] if place and not is_blank(lines[place - 1]) else []
    return join_lines(
        [*lines[:place], *gap, *section, "", *lines[place:]])


# ---------------------------------------------------------------- versions

def parse_version(text):
    match = VERSION.fullmatch(text)
    return tuple(map(int, match.groups())) if match else None


def format_version(version):
    return ".".join(map(str, version))


def current_version(path):
    if not os.path.exists(path):
        return (0, 0, 0)
    version = parse_version(read_text(path).strip(" \n"))
    if version is None:
        raise Error(f"bad version file {path}")
    return version


def automatic_bump(config, notes, current):
    used = {note.type for note in notes}
    bump = max((t.bump for t in config.types if t.name in used),
               key=BUMPS.index, default="patch")
    return "minor" if bump == "major" and current[0] == 0 else bump


def raise_version(version, bump):
    major, minor, patch = version
    return {"major": (major + 1, 0, 0),
            "minor": (major, minor + 1, 0),
            "patch": (major, minor, patch + 1)}[bump]


def is_date(text):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        return False
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        return False
    return True


# ---------------------------------------------------------------- commands

def command_add(config, args):
    note_id, type_name, *rest = args.positional
    if not NOTE_ID.fullmatch(note_id):
        raise Error(f"bad ID: {note_id}")
    if type_name not in config.type_names():
        raise Error(f"unknown type: {type_name}")

    headers = []
    values = [("scope", args.scope)] if args.scope is not None else []
    values += [("author", name) for name in args.author]
    for word, value in values:
        value = value.strip(" ")
        if not value or "\n" in value:
            raise Error(f"bad {word}: {value!r}")
        headers.append(f"@{word} {value}")

    if rest:
        source = rest[0]
    else:
        source = sys.stdin.buffer.read().decode(**ENCODING)
    text = clean_text(source.split("\n"))
    if not text:
        raise Error("the text is empty")
    if has_heading(text) or text[0].startswith("@"):
        raise Error("the text must not have headings or begin with @")

    name = f"{note_id}.{type_name}.md"
    number = 1
    while os.path.lexists(os.path.join(config.folder, name)):
        number += 1
        name = f"{note_id}.{type_name}.{number}.md"
    path = os.path.join(config.folder, name)
    check_file_place(path)
    write_text(path, join_lines([*headers, *text]))
    return [f"added {path}"]


def command_check(config, args):
    notes, lines = load_notes(config)
    ids = {note.id for note in notes}
    lines += [f"missing note for {i}" for i in args.require if i not in ids]
    if lines:
        raise Refusal(lines)
    return [f"{len(notes)} notes ok"]


def command_preview(config, args):
    for type_name in args.type:
        if type_name not in config.type_names():
            raise Error(f"unknown type: {type_name}")
    notes, problems = load_notes(config)
    if problems:
        raise Refusal(problems)
    if args.type:
        notes = [note for note in notes if note.type in args.type]
    if not notes:
        raise Refusal(["no notes"])
    version = "Unreleased" if args.version is None else args.version
    section, _ = build_section(config, notes, version, args.date)
    if args.output is None:
        return section
    check_file_place(args.output)
    write_text(args.output, join_lines(section))
    return []


def command_release(config, args):
    # Usage errors come first.
    if args.date is None or not is_date(args.date):
        raise Error("release needs --date YYYY-MM-DD")
    if args.positional and args.bump is not None:
        raise Error("VERSION cannot be used with --bump")
    if args.keep and args.archive is not None:
        raise Error("--keep cannot be used with --archive")
    old = current_version(config.version)
    new = None
    if args.positional:
        new = parse_version(args.positional[0])
        if new is None or new <= old:
            raise Error(f"not a higher version: {args.positional[0]}")

    # Then problems of notes.
    notes, problems = load_notes(config)
    if problems:
        raise Refusal(problems)
    if not notes and not args.allow_empty:
        raise Refusal(["no notes"])

    # Then conflicts with what exists.
    if new is None:
        bump = args.bump
        if bump in (None, "auto"):
            bump = automatic_bump(config, notes, old)
        new = raise_version(old, bump)
    version = format_version(new)
    changelog = None
    if os.path.exists(config.changelog):
        changelog = read_text(config.changelog)
    title = f"## {version}"
    if any(line == title or line.startswith(title + " ")
           for line in split_lines(changelog or "")):
        raise Error(f"the changelog has version {version} already")
    archive = None
    if args.archive is not None:
        archive = os.path.join(args.archive, version)
        check_folder_place(archive)
        for note in notes:
            if os.path.lexists(os.path.join(archive, note.file)):
                raise Error(f"{note.file} exists already in {archive}")

    section, entry_count = build_section(config, notes, version, args.date)
    if not notes:
        section += ["", "No notable changes."]
    check_file_place(config.changelog)
    check_file_place(config.version)
    if args.dry_run:
        return section

    write_text(config.changelog, insert_section(changelog, section))
    write_text(config.version, version + "\n")
    if archive is not None and notes:
        os.makedirs(archive, exist_ok=True)
    for note in notes:
        path = os.path.join(config.folder, note.file)
        if archive is not None:
            shutil.move(path, os.path.join(archive, note.file))
        elif not args.keep:
            os.remove(path)
    return [f"{format_version(old)} -> {version}",
            f"notes: {len(notes)}",
            f"entries: {entry_count}"]


# ---------------------------------------------------------------- command line

@dataclass
class Arguments:
    positional: list = field(default_factory=list)
    config: str = None
    scope: str = None
    author: list = field(default_factory=list)
    require: list = field(default_factory=list)
    version: str = None
    date: str = None
    type: list = field(default_factory=list)
    output: str = None
    bump: str = None
    allow_empty: bool = False
    keep: bool = False
    archive: str = None
    dry_run: bool = False


FLAGS = {"--allow-empty", "--keep", "--dry-run"}
REPEATABLE = {"--author", "--require", "--type"}

# command: (function, least and most arguments, own options)
COMMANDS = {
    "add": (command_add, 2, 3, {"--scope", "--author"}),
    "check": (command_check, 0, 0, {"--require"}),
    "preview": (command_preview, 0, 0,
                {"--version", "--date", "--type", "--output"}),
    "release": (command_release, 0, 1,
                {"--date", "--bump", "--allow-empty", "--keep", "--archive",
                 "--dry-run"}),
}


def parse_command_line(argv):
    if not argv or argv[0] not in COMMANDS:
        raise Error("usage: relnotes.py add|check|preview|release ...")
    function, least, most, options = COMMANDS[argv[0]]
    options = options | {"--config"}
    args = Arguments()
    words = argv[1:]
    # A TEXT may start with "--", so only real option names end the arguments.
    while words and len(args.positional) < most and words[0] not in options:
        args.positional.append(words.pop(0))
    if len(args.positional) < least:
        raise Error("too few arguments")
    while words:
        option = words.pop(0)
        if option not in options:
            raise Error(f"unexpected argument: {option}")
        name = option[2:].replace("-", "_")
        if option in FLAGS:
            setattr(args, name, True)
            continue
        if not words:
            raise Error(f"{option} needs a value")
        value = words.pop(0)
        if option == "--bump" and value not in (*BUMPS, "auto"):
            raise Error(f"bad bump: {value}")
        if option in REPEATABLE:
            getattr(args, name).append(value)
        else:
            setattr(args, name, value)
    return function, args


def main(argv):
    sys.stdout.reconfigure(errors="surrogateescape")
    try:
        function, args = parse_command_line(argv)
        lines, status = function(load_config(args.config), args), 0
    except Refusal as refusal:
        lines, status = refusal.lines, 1
    except (Error, OSError) as error:
        print(f"relnotes.py: {error}", file=sys.stderr)
        return 2
    for line in lines:
        print(line)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
