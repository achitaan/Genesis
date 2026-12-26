"""Collect release notes from small files and write the changelog."""
import argparse
import datetime
import json
import os
import re
import sys

DEFAULT_CONFIG = "relnotes.json"
DEFAULTS = {
    "folder": "changes",
    "changelog": "CHANGELOG.md",
    "version": "VERSION",
    "link": None,
    "types": [
        {"name": "breaking", "title": "Breaking changes", "bump": "major"},
        {"name": "feature", "title": "New features", "bump": "minor"},
        {"name": "fix", "title": "Fixes", "bump": "patch"},
        {"name": "docs", "title": "Documentation", "bump": "patch"},
    ],
}
LEVELS = ["patch", "minor", "major"]
ID_RE = re.compile(r"[A-Za-z0-9_-]+")
FILE_RE = re.compile(r"([A-Za-z0-9_-]+)\.([a-z]+)(?:\.([1-9][0-9]*))?\.md")
HEADER_RE = re.compile(r"@(scope|author) (.*)")
VERSION_RE = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")


class Failure(Exception):
    """An error with exit status 2."""


class Stop(Exception):
    """A regular end with exit status 1; the lines are printed."""

    def __init__(self, lines):
        super().__init__()
        self.lines = lines


class Problem(Exception):
    """Something wrong in one note."""


class Note:
    def __init__(self, filename, note_id, kind, number, scope, authors, text):
        self.filename = filename
        self.id = note_id
        self.type = kind
        self.number = number
        self.scope = scope
        self.authors = authors
        self.text = text

    def order(self):
        numeric = self.id.isdigit()
        return (not numeric, int(self.id) if numeric else 0, self.id,
                self.number)


# ---------------------------------------------------------------- files

def read_text(path):
    try:
        with open(path, encoding="ascii", newline="") as handle:
            return handle.read()
    except (OSError, UnicodeError) as error:
        raise Failure("cannot read %s: %s" % (path, error))


def write_text(path, text):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="ascii", newline="") as handle:
        handle.write(text)


# -------------------------------------------------------- configuration

def load_config(path):
    config = dict(DEFAULTS)
    if path is None:
        if not os.path.exists(DEFAULT_CONFIG):
            return config
        path = DEFAULT_CONFIG
    try:
        data = json.loads(read_text(path))
    except ValueError as error:
        raise Failure("%s: %s" % (path, error))
    if not isinstance(data, dict):
        raise Failure("%s: not an object" % path)
    for key, value in data.items():
        if key not in DEFAULTS:
            raise Failure("%s: unknown member %s" % (path, key))
        if key == "types":
            check_types(value)
        elif not isinstance(value, str):
            raise Failure("%s: %s must be a text" % (path, key))
        config[key] = value
    return config


def check_types(types):
    if not isinstance(types, list) or not types:
        raise Failure("types must be a list that is not empty")
    names = set()
    for entry in types:
        if not isinstance(entry, dict) or set(entry) != {"name", "title", "bump"}:
            raise Failure("a type needs name, title and bump")
        if not all(isinstance(value, str) for value in entry.values()):
            raise Failure("name, title and bump must be texts")
        if not re.fullmatch("[a-z]+", entry["name"]) or entry["name"] in names:
            raise Failure("bad or repeated type name")
        if entry["bump"] not in LEVELS:
            raise Failure("bad bump %s" % entry["bump"])
        names.add(entry["name"])


def type_names(config):
    return [entry["name"] for entry in config["types"]]


# ---------------------------------------------------------------- notes

def clean_text(text):
    lines = [line.rstrip(" ") for line in text.split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def has_heading(text):
    return any(line.startswith("#") for line in text.split("\n"))


def parse_note(filename, content, types):
    match = FILE_RE.fullmatch(filename)
    if not match or match.group(3) == "1":
        raise Problem("bad name")
    note_id, kind, number = match.groups()
    if kind not in types:
        raise Problem("unknown type %s" % kind)
    lines = content.split("\n")
    scope, authors = None, []
    while lines and lines[0].startswith("@"):
        line = lines.pop(0)
        header = HEADER_RE.fullmatch(line)
        value = header.group(2).strip(" ") if header else ""
        if not value or (header.group(1) == "scope" and scope is not None):
            raise Problem("bad header %s" % line.rstrip(" "))
        if header.group(1) == "scope":
            scope = value
        else:
            authors.append(value)
    text = clean_text("\n".join(lines))
    if not text:
        raise Problem("no text")
    if has_heading(text):
        raise Problem("heading in text")
    return Note(filename, note_id, kind, int(number or 1), scope, authors, text)


def scan_notes(config):
    """Return (notes in order, problem lines)."""
    folder = config["folder"]
    notes, problems = [], []
    names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
    for name in names:
        path = os.path.join(folder, name)
        if name == "README.md" or name.startswith(".") or os.path.isdir(path):
            continue
        try:
            notes.append(parse_note(name, read_text(path), type_names(config)))
        except Problem as problem:
            problems.append("%s: %s" % (name, problem))
    notes.sort(key=Note.order)
    return notes, problems


def load_notes(config):
    notes, problems = scan_notes(config)
    if problems:
        raise Stop(problems)
    return notes


# -------------------------------------------------------------- section

def group_entries(notes):
    """Return lists of notes that have the same type, scope and text."""
    entries = {}
    for note in notes:
        key = (note.type, note.scope, note.text)
        entries.setdefault(key, []).append(note)
    return list(entries.values())


def unique(values):
    return list(dict.fromkeys(values))


def format_reference(note_id, link):
    shown = "#" + note_id if note_id.isdigit() else note_id
    if link is None:
        return shown
    return "[%s](%s)" % (shown, link.replace("{id}", note_id))


def format_entry(entry, link):
    references = [format_reference(note_id, link)
                  for note_id in unique(note.id for note in entry)]
    authors = unique(name for note in entry for name in note.authors)
    credit = ""
    if authors:
        credit = authors[-1]
        if len(authors) > 1:
            credit = ", ".join(authors[:-1]) + " and " + credit
        credit = ", by " + credit
    first = entry[0]
    prefix = "**%s:** " % first.scope if first.scope is not None else ""
    text = "- %s%s (%s%s)" % (prefix, first.text, ", ".join(references), credit)
    lines = text.split("\n")
    return [lines[0]] + ["  " + line if line else "" for line in lines[1:]]


def format_section(config, notes, version, date):
    heading = "## " + version
    if date is not None:
        heading += " (%s)" % date
    lines = [heading]
    entries = group_entries(notes)
    for kind in config["types"]:
        chosen = [entry for entry in entries if entry[0].type == kind["name"]]
        if not chosen:
            continue
        chosen.sort(key=lambda entry: (entry[0].scope is not None,
                                       entry[0].scope or ""))
        lines += ["", "### " + kind["title"], ""]
        for entry in chosen:
            lines += format_entry(entry, config["link"])
    if not notes:
        lines += ["", "No notable changes."]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------- commands

def stripped_value(value, what):
    value = value.strip(" ")
    if not value:
        raise Failure("empty %s" % what)
    return value


def command_add(options, config):
    if not ID_RE.fullmatch(options.id):
        raise Failure("bad ID %s" % options.id)
    if options.type not in type_names(config):
        raise Failure("unknown type %s" % options.type)
    headers = []
    if options.scope is not None:
        headers.append("@scope " + stripped_value(options.scope, "scope"))
    for author in options.author:
        headers.append("@author " + stripped_value(author, "author"))
    text = clean_text(sys.stdin.read() if options.text is None else options.text)
    if not text or text.startswith("@") or has_heading(text):
        raise Failure("the text cannot be used")
    stem = os.path.join(config["folder"], "%s.%s" % (options.id, options.type))
    path, number = stem + ".md", 1
    while os.path.exists(path):
        number += 1
        path = "%s.%d.md" % (stem, number)
    write_text(path, "\n".join(headers + [text]) + "\n")
    print("added " + path)


def command_check(options, config):
    notes, problems = scan_notes(config)
    present = {note.id for note in notes}
    problems += ["missing note for " + note_id
                 for note_id in options.require if note_id not in present]
    if problems:
        raise Stop(problems)
    print("%d notes ok" % len(notes))


def command_preview(options, config):
    for name in options.type:
        if name not in type_names(config):
            raise Failure("unknown type %s" % name)
    notes = load_notes(config)
    if options.type:
        notes = [note for note in notes if note.type in options.type]
    if not notes:
        raise Stop(["no notes"])
    section = format_section(config, notes, options.version, options.date)
    if options.output is None:
        sys.stdout.write(section)
    else:
        write_text(options.output, section)


def parse_version(text):
    match = VERSION_RE.fullmatch(text)
    if not match:
        raise Failure("bad version %s" % text)
    return tuple(int(part) for part in match.groups())


def current_version(path):
    if not os.path.exists(path):
        return (0, 0, 0)
    return parse_version(read_text(path).strip(" \n"))


def raise_version(current, level, config, notes):
    major, minor, patch = current
    if level == "auto":
        used = {note.type for note in notes}
        bumps = [LEVELS.index(entry["bump"]) for entry in config["types"]
                 if entry["name"] in used]
        level = LEVELS[max(bumps, default=0)]
        if level == "major" and major == 0:
            level = "minor"
    if level == "major":
        return (major + 1, 0, 0)
    if level == "minor":
        return (major, minor + 1, 0)
    return (major, minor, patch + 1)


def check_date(text):
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
            raise ValueError
        datetime.date(int(text[:4]), int(text[5:7]), int(text[8:]))
    except ValueError:
        raise Failure("bad date %s" % text)


def insert_section(old, section, version):
    """Return the text of the changelog with the new section."""
    lines = old.split("\n")
    if lines[-1] == "":
        lines.pop()
    heading = "## " + version
    if any(line == heading or line.startswith(heading + " ") for line in lines):
        raise Failure("the changelog already has %s" % version)
    place = next((number for number, line in enumerate(lines)
                  if line.startswith("## ")), None)
    if place is None:
        while lines and not lines[-1].strip(" "):
            lines.pop()
        before, after = lines or ["# Changelog"], []
    else:
        before, after = lines[:place], lines[place:]
    if before and before[-1].strip(" "):
        before = before + [""]
    if after:
        after = [""] + after
    new = section.rstrip("\n").split("\n")
    return "\n".join(before + new + after) + "\n"


def command_release(options, config):
    if options.version is not None and options.bump is not None:
        raise Failure("VERSION and --bump exclude each other")
    if options.keep and options.archive is not None:
        raise Failure("--keep and --archive exclude each other")
    check_date(options.date)
    current = current_version(config["version"])
    if options.version is not None and parse_version(options.version) <= current:
        raise Failure("the version must be higher")
    notes = load_notes(config)
    if not notes and not options.allow_empty:
        raise Stop(["no notes"])
    if options.version is not None:
        version = options.version
    else:
        version = "%d.%d.%d" % raise_version(
            current, options.bump or "auto", config, notes)
    section = format_section(config, notes, version, options.date)
    old = ""
    if os.path.exists(config["changelog"]):
        old = read_text(config["changelog"])
    changelog = insert_section(old, section, version)
    moves = []
    if options.archive is not None:
        for note in notes:
            target = os.path.join(options.archive, version, note.filename)
            if os.path.lexists(target):
                raise Failure("%s exists" % target)
            moves.append((os.path.join(config["folder"], note.filename), target))
    if options.dry_run:
        sys.stdout.write(section)
        return
    write_text(config["changelog"], changelog)
    write_text(config["version"], version + "\n")
    for source, target in moves:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        os.replace(source, target)
    if options.archive is None and not options.keep:
        for note in notes:
            os.remove(os.path.join(config["folder"], note.filename))
    print("%d.%d.%d -> %s" % (current + (version,)))
    print("notes: %d" % len(notes))
    print("entries: %d" % len(group_entries(notes)))


# --------------------------------------------------------- command line

def parse_arguments():
    parser = argparse.ArgumentParser(prog="relnotes.py", allow_abbrev=False)
    commands = parser.add_subparsers(required=True)

    def command(name, function):
        sub = commands.add_parser(name, allow_abbrev=False)
        sub.add_argument("--config")
        sub.set_defaults(function=function)
        return sub

    sub = command("add", command_add)
    sub.add_argument("id")
    sub.add_argument("type")
    sub.add_argument("text", nargs="?")
    sub.add_argument("--scope")
    sub.add_argument("--author", action="append", default=[])

    sub = command("check", command_check)
    sub.add_argument("--require", action="append", default=[])

    sub = command("preview", command_preview)
    sub.add_argument("--version", default="Unreleased")
    sub.add_argument("--date")
    sub.add_argument("--type", action="append", default=[])
    sub.add_argument("--output")

    sub = command("release", command_release)
    sub.add_argument("version", nargs="?")
    sub.add_argument("--date", required=True)
    sub.add_argument("--bump", choices=LEVELS + ["auto"])
    sub.add_argument("--allow-empty", action="store_true")
    sub.add_argument("--keep", action="store_true")
    sub.add_argument("--archive")
    sub.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def main():
    options = parse_arguments()
    try:
        options.function(options, load_config(options.config))
    except Failure as failure:
        print("relnotes.py: %s" % failure, file=sys.stderr)
        return 2
    except Stop as stop:
        print("\n".join(stop.lines))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
