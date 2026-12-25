"""relnotes.py - collect release notes from small files and write the changelog."""

import json
import os
import sys
from dataclasses import dataclass, field
from typing import Optional

LOWER = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
ID_CHARS = LOWER + LOWER.upper() + DIGITS + "-_"
LEVELS = ["patch", "minor", "major"]  # from low to high
DEFAULT_CONFIG = "relnotes.json"
MONTH_DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


class RelnotesError(Exception):
    """An error that ends the program with status 2."""


# ---------------------------------------------------------------- general helpers


def consists_of(text: str, allowed: str) -> bool:
    """True if text is not empty and has only allowed characters."""
    for char in text:
        if char not in allowed:
            return False
    return text != ""


def is_number(text: str) -> bool:
    """True for a whole number without leading zeros."""
    return consists_of(text, DIGITS) and (text == "0" or text[0] != "0")


def number_key(digits: str) -> tuple[int, str]:
    """A key that sorts texts of digits as numbers, whatever their length."""
    significant = digits.lstrip("0")
    return (len(significant), significant)


def is_date(text: str) -> bool:
    """True for a real day in the form YYYY-MM-DD."""
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return False
    if not consists_of(text[:4] + text[5:7] + text[8:], DIGITS):
        return False
    year = int(text[:4])
    month = int(text[5:7])
    day = int(text[8:])
    if year < 1 or month < 1 or month > 12 or day < 1:
        return False
    leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
    days = 29 if month == 2 and leap else MONTH_DAYS[month - 1]
    return day <= days


def is_blank(line: str) -> bool:
    return line.strip(" ") == ""


def split_lines(text: str) -> list[str]:
    """The lines of a text without their LFs."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def join_lines(lines: list[str]) -> str:
    return "".join([line + "\n" for line in lines])


def clean_text(lines: list[str]) -> list[str]:
    """Remove spaces at line ends, and blank lines at the beginning and at the end."""
    cleaned = [line.rstrip(" ") for line in lines]
    first = 0
    while first < len(cleaned) and cleaned[first] == "":
        first += 1
    last = len(cleaned)
    while last > first and cleaned[last - 1] == "":
        last -= 1
    return cleaned[first:last]


def has_heading(lines: list[str]) -> bool:
    for line in lines:
        if line.startswith("#"):
            return True
    return False


def unique(values: list[str]) -> list[str]:
    """The values in order of first appearance, each once."""
    result: list[str] = []
    for value in values:
        if value not in result:
            result.append(value)
    return result


def read_file(path: str) -> str:
    with open(path, "r", newline="") as stream:
        return stream.read()


def write_file(path: str, text: str) -> None:
    """Write a file and create the folders it needs."""
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", newline="") as stream:
        stream.write(text)


def check_place(path: str) -> None:
    """Make sure that a file can be written at path."""
    if os.path.isdir(path):
        raise RelnotesError("is a folder: " + path)
    folder = os.path.dirname(path)
    while folder != "" and not os.path.exists(folder):
        folder = os.path.dirname(folder)
    if folder != "" and not os.path.isdir(folder):
        raise RelnotesError("not a folder: " + folder)


# ---------------------------------------------------------------- command line


@dataclass
class Options:
    command: str
    arguments: list[str]
    config: Optional[str] = None
    scope: Optional[str] = None
    authors: list[str] = field(default_factory=list)
    require: list[str] = field(default_factory=list)
    version: Optional[str] = None
    date: Optional[str] = None
    types: list[str] = field(default_factory=list)
    output: Optional[str] = None
    bump: Optional[str] = None
    archive: Optional[str] = None
    allow_empty: bool = False
    keep: bool = False
    dry_run: bool = False


@dataclass
class CommandForm:
    """What the command line of a command may contain."""

    min_arguments: int
    max_arguments: int
    value_options: list[str]
    flags: list[str]


COMMANDS = {
    "add": CommandForm(2, 3, ["--scope", "--author"], []),
    "check": CommandForm(0, 0, ["--require"], []),
    "preview": CommandForm(0, 0, ["--version", "--date", "--type", "--output"], []),
    "release": CommandForm(
        0, 1, ["--date", "--bump", "--archive"], ["--allow-empty", "--keep", "--dry-run"]
    ),
}


def parse_arguments(args: list[str]) -> Options:
    if not args or args[0] not in COMMANDS:
        raise RelnotesError("usage: relnotes.py add|check|preview|release ...")
    form = COMMANDS[args[0]]
    index = 1
    while index < len(args) and not args[index].startswith("--"):
        index += 1
    options = Options(args[0], args[1:index])
    if not form.min_arguments <= len(options.arguments) <= form.max_arguments:
        raise RelnotesError("wrong number of arguments for " + options.command)
    while index < len(args):
        option = args[index]
        index += 1
        if option in form.flags:
            set_flag(options, option)
        elif option == "--config" or option in form.value_options:
            if index == len(args):
                raise RelnotesError("missing value after " + option)
            set_value(options, option, args[index])
            index += 1
        else:
            raise RelnotesError("unknown option: " + option)
    return options


def set_flag(options: Options, option: str) -> None:
    if option == "--allow-empty":
        options.allow_empty = True
    elif option == "--keep":
        options.keep = True
    else:
        options.dry_run = True


def set_value(options: Options, option: str, value: str) -> None:
    if option == "--config":
        options.config = value
    elif option == "--scope":
        options.scope = value
    elif option == "--author":
        options.authors.append(value)
    elif option == "--require":
        options.require.append(value)
    elif option == "--version":
        options.version = value
    elif option == "--date":
        options.date = value
    elif option == "--type":
        options.types.append(value)
    elif option == "--output":
        options.output = value
    elif option == "--bump":
        options.bump = value
    else:
        options.archive = value


# ---------------------------------------------------------------- configuration


@dataclass
class NoteType:
    name: str
    title: str
    bump: str


def default_types() -> list[NoteType]:
    return [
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
    link: Optional[str] = None
    types: list[NoteType] = field(default_factory=default_types)

    def type_names(self) -> list[str]:
        return [note_type.name for note_type in self.types]


def config_text(value: object, name: str) -> str:
    if not isinstance(value, str):
        raise RelnotesError("bad configuration: " + name + " is not a text")
    return value


def parse_type(value: object) -> NoteType:
    if not isinstance(value, dict) or sorted(value) != ["bump", "name", "title"]:
        raise RelnotesError("bad configuration: bad member of types")
    name = config_text(value["name"], "name")
    title = config_text(value["title"], "title")
    bump = config_text(value["bump"], "bump")
    if not consists_of(name, LOWER):
        raise RelnotesError("bad configuration: bad type name: " + name)
    if bump not in LEVELS:
        raise RelnotesError("bad configuration: bad bump: " + bump)
    return NoteType(name, title, bump)


def parse_types(value: object) -> list[NoteType]:
    if not isinstance(value, list) or len(value) == 0:
        raise RelnotesError("bad configuration: types is not a list with members")
    types = [parse_type(member) for member in value]
    names = [note_type.name for note_type in types]
    if len(set(names)) < len(names):
        raise RelnotesError("bad configuration: a type occurs twice")
    return types


def load_config(path: Optional[str]) -> Config:
    config = Config()
    if path is None:
        if not os.path.exists(DEFAULT_CONFIG):
            return config
        path = DEFAULT_CONFIG
    try:
        data = json.loads(read_file(path))
    except ValueError:
        raise RelnotesError("bad configuration: no JSON")
    if not isinstance(data, dict):
        raise RelnotesError("bad configuration: no object")
    for name, value in data.items():
        if name == "folder":
            config.folder = config_text(value, name)
        elif name == "changelog":
            config.changelog = config_text(value, name)
        elif name == "version":
            config.version = config_text(value, name)
        elif name == "link":
            config.link = config_text(value, name)
        elif name == "types":
            config.types = parse_types(value)
        else:
            raise RelnotesError("bad configuration: unknown member " + name)
    return config


# ---------------------------------------------------------------- notes


@dataclass
class Note:
    """A note file. If it has a problem, the members after problem may be incomplete."""

    file_name: str
    problem: str = ""
    id: str = ""
    type: str = ""
    number: str = ""  # N of the file name, empty if it has none
    scope: str = ""  # empty if there is none
    authors: list[str] = field(default_factory=list)
    text: list[str] = field(default_factory=list)

    def sort_key(self) -> tuple[bool, tuple[int, str], str, tuple[int, str]]:
        if consists_of(self.id, DIGITS):
            return (False, number_key(self.id), self.id, number_key(self.number))
        return (True, (0, ""), self.id, number_key(self.number))


def parse_file_name(note: Note) -> bool:
    """Set id, type and number of a note; False if its file name is bad."""
    parts = note.file_name.split(".")
    if len(parts) not in (3, 4) or parts[-1] != "md":
        return False
    if not consists_of(parts[0], ID_CHARS) or not consists_of(parts[1], LOWER):
        return False
    if len(parts) == 4:
        if not is_number(parts[2]) or parts[2] in ("0", "1"):
            return False
        note.number = parts[2]
    note.id = parts[0]
    note.type = parts[1]
    return True


def parse_header(note: Note, line: str) -> bool:
    """Take over a header line; False if it is bad."""
    if line.startswith("@scope "):
        value = line[len("@scope "):].strip(" ")
        if value == "" or note.scope != "":
            return False
        note.scope = value
        return True
    if line.startswith("@author "):
        value = line[len("@author "):].strip(" ")
        if value == "":
            return False
        note.authors.append(value)
        return True
    return False


def parse_content(note: Note, content: str) -> str:
    """Set scope, authors and text of a note; the result is the problem, if any."""
    lines = split_lines(content)
    count = 0
    while count < len(lines) and lines[count].startswith("@"):
        if not parse_header(note, lines[count]):
            return "bad header " + lines[count].rstrip(" ")
        count += 1
    note.text = clean_text(lines[count:])
    if not note.text:
        return "no text"
    if has_heading(note.text):
        return "heading in text"
    return ""


def load_note(config: Config, file_name: str) -> Note:
    note = Note(file_name)
    if not parse_file_name(note):
        note.problem = "bad name"
    elif note.type not in config.type_names():
        note.problem = "unknown type " + note.type
    else:
        note.problem = parse_content(note, read_file(os.path.join(config.folder, file_name)))
    return note


def load_notes(config: Config) -> list[Note]:
    """All notes, sorted by file name."""
    if not os.path.exists(config.folder):
        return []
    notes: list[Note] = []
    for name in sorted(os.listdir(config.folder)):
        if name == "README.md" or name.startswith("."):
            continue
        if not os.path.isdir(os.path.join(config.folder, name)):
            notes.append(load_note(config, name))
    return notes


def print_problems(notes: list[Note]) -> bool:
    """Print a line for each note with a problem; True if there was one."""
    found = False
    for note in notes:
        if note.problem != "":
            print(note.file_name + ": " + note.problem)
            found = True
    return found


# ---------------------------------------------------------------- the section


@dataclass
class Entry:
    scope: str
    text: list[str]
    ids: list[str] = field(default_factory=list)
    authors: list[str] = field(default_factory=list)


def collect_entries(notes: list[Note], type_name: str) -> list[Entry]:
    """The entries of one type in the order of the section."""
    entries: list[Entry] = []
    ordered = sorted([note for note in notes if note.type == type_name], key=lambda note: note.sort_key())
    for note in ordered:
        entry = find_entry(entries, note)
        if entry is None:
            entry = Entry(note.scope, note.text)
            entries.append(entry)
        entry.ids.append(note.id)
        entry.authors.extend(note.authors)
    return sorted(entries, key=lambda entry: entry.scope)


def find_entry(entries: list[Entry], note: Note) -> Optional[Entry]:
    for entry in entries:
        if entry.scope == note.scope and entry.text == note.text:
            return entry
    return None


def join_names(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def format_id(note_id: str, link: Optional[str]) -> str:
    shown = "#" + note_id if consists_of(note_id, DIGITS) else note_id
    if link is None:
        return shown
    return "[" + shown + "](" + link.replace("{id}", note_id) + ")"


def format_entry(entry: Entry, link: Optional[str]) -> list[str]:
    reference = ", ".join([format_id(note_id, link) for note_id in unique(entry.ids)])
    if entry.authors:
        reference += ", by " + join_names(unique(entry.authors))
    start = "- " if entry.scope == "" else "- **" + entry.scope + ":** "
    lines = [start + entry.text[0]]
    for line in entry.text[1:]:
        lines.append("" if line == "" else "  " + line)
    lines[-1] += " (" + reference + ")"
    return lines


@dataclass
class Section:
    lines: list[str]
    entry_count: int


def make_section(config: Config, notes: list[Note], version: str, date: Optional[str]) -> Section:
    heading = "## " + version
    if date is not None:
        heading += " (" + date + ")"
    section = Section([heading], 0)
    for note_type in config.types:
        entries = collect_entries(notes, note_type.name)
        if not entries:
            continue
        section.lines.extend(["", "### " + note_type.title, ""])
        for entry in entries:
            section.lines.extend(format_entry(entry, config.link))
        section.entry_count += len(entries)
    if section.entry_count == 0:
        section.lines.extend(["", "No notable changes."])
    return section


# ---------------------------------------------------------------- versions


def parse_version(text: str) -> Optional[list[int]]:
    """The three numbers of a version, None if it is bad."""
    parts = text.split(".")
    if len(parts) != 3:
        return None
    for part in parts:
        if not is_number(part):
            return None
    return [int(part) for part in parts]


def format_version(version: list[int]) -> str:
    return ".".join([str(number) for number in version])


def read_version(path: str) -> list[int]:
    """The current version."""
    if not os.path.exists(path):
        return [0, 0, 0]
    version = parse_version(read_file(path).strip(" \n"))
    if version is None:
        raise RelnotesError("bad version file: " + path)
    return version


def raise_version(version: list[int], level: str) -> list[int]:
    if level == "major":
        return [version[0] + 1, 0, 0]
    if level == "minor":
        return [version[0], version[1] + 1, 0]
    return [version[0], version[1], version[2] + 1]


def automatic_level(config: Config, notes: list[Note], current: list[int]) -> str:
    """The highest bump of the types that have notes."""
    used = [note.type for note in notes]
    highest = 0
    for note_type in config.types:
        if note_type.name in used:
            highest = max(highest, LEVELS.index(note_type.bump))
    if LEVELS[highest] == "major" and current[0] == 0:
        return "minor"
    return LEVELS[highest]


# ---------------------------------------------------------------- changelog


def insert_section(changelog: list[str], section: list[str]) -> list[str]:
    """The lines of the changelog with the new section."""
    for index, line in enumerate(changelog):
        if line.startswith("## "):
            before = changelog[:index]
            if before and not is_blank(before[-1]):
                before.append("")
            return before + section + [""] + changelog[index:]
    end = len(changelog)
    while end > 0 and is_blank(changelog[end - 1]):
        end -= 1
    if end == 0:
        return ["# Changelog", ""] + section
    return changelog[:end] + [""] + section


def has_version(changelog: list[str], version: str) -> bool:
    heading = "## " + version
    for line in changelog:
        if line == heading or line.startswith(heading + " "):
            return True
    return False


# ---------------------------------------------------------------- commands


def free_path(config: Config, note_id: str, type_name: str) -> str:
    """The path for a new note."""
    start = os.path.join(config.folder, note_id + "." + type_name)
    path = start + ".md"
    number = 2
    while os.path.exists(path):
        path = start + "." + str(number) + ".md"
        number += 1
    return path


def run_add(config: Config, options: Options) -> int:
    note_id = options.arguments[0]
    type_name = options.arguments[1]
    if not consists_of(note_id, ID_CHARS):
        raise RelnotesError("bad ID: " + note_id)
    if type_name not in config.type_names():
        raise RelnotesError("unknown type: " + type_name)
    lines: list[str] = []
    if options.scope is not None:
        lines.append("@scope " + options.scope.strip(" "))
    for author in options.authors:
        lines.append("@author " + author.strip(" "))
    for line in lines:
        if line.endswith(" "):
            raise RelnotesError("empty scope or author")
    content = options.arguments[2] if len(options.arguments) == 3 else sys.stdin.read()
    text = clean_text(split_lines(content))
    if not text:
        raise RelnotesError("no text")
    if has_heading(text):
        raise RelnotesError("heading in text")
    if text[0].startswith("@"):
        raise RelnotesError("the text begins with @")
    path = free_path(config, note_id, type_name)
    write_file(path, join_lines(lines + text))
    print("added " + path)
    return 0


def run_check(config: Config, options: Options) -> int:
    notes = load_notes(config)
    failed = print_problems(notes)
    good_ids = [note.id for note in notes if note.problem == ""]
    for required in options.require:
        if required not in good_ids:
            print("missing note for " + required)
            failed = True
    if failed:
        return 1
    print(f"{len(notes)} notes ok")
    return 0


def run_preview(config: Config, options: Options) -> int:
    for type_name in options.types:
        if type_name not in config.type_names():
            raise RelnotesError("unknown type: " + type_name)
    notes = load_notes(config)
    if print_problems(notes):
        return 1
    if options.types:
        notes = [note for note in notes if note.type in options.types]
    if not notes:
        print("no notes")
        return 1
    version = "Unreleased" if options.version is None else options.version
    text = join_lines(make_section(config, notes, version, options.date).lines)
    if options.output is None:
        sys.stdout.write(text)
    else:
        write_file(options.output, text)
    return 0


def check_release_options(options: Options) -> None:
    if options.date is None or not is_date(options.date):
        raise RelnotesError("--date with a day YYYY-MM-DD is needed")
    if options.bump is not None:
        if options.bump != "auto" and options.bump not in LEVELS:
            raise RelnotesError("bad --bump: " + options.bump)
        if options.arguments:
            raise RelnotesError("VERSION and --bump exclude each other")
    if options.keep and options.archive is not None:
        raise RelnotesError("--keep and --archive exclude each other")


def requested_version(options: Options, current: list[int]) -> Optional[list[int]]:
    """The version given on the command line, None if there is none."""
    if not options.arguments:
        return None
    version = parse_version(options.arguments[0])
    if version is None:
        raise RelnotesError("bad version: " + options.arguments[0])
    if version <= current:
        raise RelnotesError("version is not higher than " + format_version(current))
    return version


def check_archive(folder: str, notes: list[Note]) -> None:
    for note in notes:
        path = os.path.join(folder, note.file_name)
        if os.path.exists(path):
            raise RelnotesError("exists already: " + path)
        check_place(path)


def put_away_notes(config: Config, notes: list[Note], archive: Optional[str]) -> None:
    """Move the note files to the folder archive, or delete them if there is none."""
    if archive is not None and notes:
        os.makedirs(archive, exist_ok=True)
    for note in notes:
        path = os.path.join(config.folder, note.file_name)
        if archive is None:
            os.remove(path)
        else:
            os.rename(path, os.path.join(archive, note.file_name))


def run_release(config: Config, options: Options) -> int:
    check_release_options(options)
    current = read_version(config.version)
    new = requested_version(options, current)
    changelog: list[str] = []
    if os.path.exists(config.changelog):
        changelog = split_lines(read_file(config.changelog))
    notes = load_notes(config)
    if print_problems(notes):
        return 1
    if not notes and not options.allow_empty:
        print("no notes")
        return 1

    if new is None:
        level = options.bump
        if level is None or level == "auto":
            level = automatic_level(config, notes, current)
        new = raise_version(current, level)
    version = format_version(new)
    if has_version(changelog, version):
        raise RelnotesError("the changelog has this version already: " + version)
    archive: Optional[str] = None
    if options.archive is not None:
        archive = os.path.join(options.archive, version)
        check_archive(archive, notes)
    check_place(config.changelog)
    check_place(config.version)

    section = make_section(config, notes, version, options.date)
    if options.dry_run:
        sys.stdout.write(join_lines(section.lines))
        return 0
    write_file(config.changelog, join_lines(insert_section(changelog, section.lines)))
    write_file(config.version, version + "\n")
    if not options.keep:
        put_away_notes(config, notes, archive)
    print(format_version(current) + " -> " + version)
    print(f"notes: {len(notes)}")
    print(f"entries: {section.entry_count}")
    return 0


def run(args: list[str]) -> int:
    options = parse_arguments(args)
    config = load_config(options.config)
    if options.command == "add":
        return run_add(config, options)
    if options.command == "check":
        return run_check(config, options)
    if options.command == "preview":
        return run_preview(config, options)
    return run_release(config, options)


def main() -> int:
    try:
        return run(sys.argv[1:])
    except RelnotesError as error:
        print("relnotes.py: " + str(error), file=sys.stderr)
    except OSError as error:
        print("relnotes.py: " + str(error), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
