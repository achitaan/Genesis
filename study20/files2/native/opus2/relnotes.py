"""relnotes.py - collect release notes from small files and write the changelog."""

import datetime
import json
import os
import re
import sys

NOTE_ID = re.compile(r"[A-Za-z0-9_-]+")
NOTE_NAME = re.compile(r"([A-Za-z0-9_-]+)\.([a-z]+)(\.([2-9]|[1-9][0-9]+))?\.md")
TYPE_NAME = re.compile(r"[a-z]+")
DIGITS = re.compile(r"[0-9]+")
DATE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")

DEFAULT_CONFIG_FILE = "relnotes.json"
CHANGELOG_TITLE = "# Changelog"
SECTION_START = "## "
BUMPS = ["patch", "minor", "major"]  # from low to high

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_ERROR = 2


class RelnotesError(Exception):
    """Wrong usage or wrong input; nothing has been written."""


# ---------------------------------------------------------------- command line

FLAG = "flag"
VALUE = "value"
LIST = "list"

COMMON_OPTIONS: dict[str, str] = {"--config": VALUE}

COMMAND_OPTIONS: dict[str, dict[str, str]] = {
    "add": {"--scope": VALUE, "--author": LIST},
    "check": {"--require": LIST},
    "preview": {"--version": VALUE, "--date": VALUE, "--type": LIST, "--output": VALUE},
    "release": {"--date": VALUE, "--bump": VALUE, "--allow-empty": FLAG, "--keep": FLAG,
                "--archive": VALUE, "--dry-run": FLAG},
}


class CommandLine:
    """The arguments of a command and the values given for its options."""

    def __init__(self, command: str) -> None:
        self.command = command
        self.arguments: list[str] = []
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

    def check_argument_count(self, lowest: int, highest: int) -> None:
        if not lowest <= len(self.arguments) <= highest:
            raise RelnotesError("wrong number of arguments for " + self.command)


def parse_command_line(argv: list[str]) -> CommandLine:
    if not argv:
        raise RelnotesError("a command is missing")
    command = argv[0]
    if command not in COMMAND_OPTIONS:
        raise RelnotesError("unknown command " + command)
    line = CommandLine(command)
    position = 1
    while position < len(argv) and not argv[position].startswith("--"):
        line.arguments.append(argv[position])
        position += 1
    while position < len(argv):
        option = argv[position]
        position += 1
        kind = COMMAND_OPTIONS[command].get(option, COMMON_OPTIONS.get(option, ""))
        if kind == "":
            raise RelnotesError("unexpected argument " + option)
        value = ""
        if kind != FLAG:
            if position == len(argv):
                raise RelnotesError("a value is missing after " + option)
            value = argv[position]
            position += 1
        line.values.setdefault(option, []).append(value)
    return line


# ---------------------------------------------------------------- files and lines

def read_file(path: str) -> str:
    try:
        with open(path, encoding="utf-8", newline="") as file:
            return file.read()
    except (OSError, ValueError):
        raise RelnotesError("cannot read " + path)


def write_file(path: str, content: str) -> None:
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as file:
        file.write(content)


def check_can_write(path: str) -> None:
    """Raise an error if no file can be written at the path."""
    if path == "" or os.path.isdir(path):
        raise RelnotesError("cannot write the file " + path)
    folder = os.path.dirname(path)
    while folder != "" and not os.path.exists(folder):
        folder = os.path.dirname(folder)
    if folder != "" and not os.path.isdir(folder):
        raise RelnotesError(folder + " is not a folder")


def split_lines(content: str) -> list[str]:
    """The lines of a file, whose last line may lack its LF."""
    if content == "":
        return []
    return content.removesuffix("\n").split("\n")


def is_blank(line: str) -> bool:
    return line.strip(" ") == ""


def clean_text(lines: list[str]) -> list[str]:
    """The lines without spaces at their ends and without outer blank lines."""
    result = [line.rstrip(" ") for line in lines]
    start = 0
    end = len(result)
    while start < end and result[start] == "":
        start += 1
    while end > start and result[end - 1] == "":
        end -= 1
    return result[start:end]


def has_heading(lines: list[str]) -> bool:
    return any(line.startswith("#") for line in lines)


# ---------------------------------------------------------------- configuration

class NoteType:
    def __init__(self, name: str, title: str, bump: str) -> None:
        self.name = name
        self.title = title
        self.bump = bump


class Config:
    def __init__(self) -> None:
        self.folder = "changes"
        self.changelog = "CHANGELOG.md"
        self.version = "VERSION"
        self.has_link = False
        self.link = ""
        self.types = [
            NoteType("breaking", "Breaking changes", "major"),
            NoteType("feature", "New features", "minor"),
            NoteType("fix", "Fixes", "patch"),
            NoteType("docs", "Documentation", "patch"),
        ]

    def has_type(self, name: str) -> bool:
        return any(note_type.name == name for note_type in self.types)

    def check_type(self, name: str) -> None:
        if not self.has_type(name):
            raise RelnotesError("the type " + name + " is not configured")


def load_config(line: CommandLine) -> Config:
    config = Config()
    path = line.value("--config", DEFAULT_CONFIG_FILE)
    if not line.has("--config") and not os.path.exists(path):
        return config
    try:
        document = json.loads(read_file(path))
    except ValueError:
        raise RelnotesError(path + " is not JSON")
    if not isinstance(document, dict):
        raise RelnotesError(path + " is not a JSON object")
    for name, value in document.items():
        if name == "types":
            config.types = parse_types(value)
            continue
        if not isinstance(value, str):
            raise RelnotesError("bad value for " + name + " in " + path)
        if name == "folder":
            config.folder = value
        elif name == "changelog":
            config.changelog = value
        elif name == "version":
            config.version = value
        elif name == "link":
            config.has_link = True
            config.link = value
        else:
            raise RelnotesError("unknown member " + name + " in " + path)
    return config


def parse_types(value: object) -> list[NoteType]:
    if not isinstance(value, list) or len(value) == 0:
        raise RelnotesError("types must be a list that is not empty")
    types: list[NoteType] = []
    names: set[str] = set()
    for item in value:
        if not isinstance(item, dict) or sorted(item) != ["bump", "name", "title"]:
            raise RelnotesError("a type must have name, title and bump")
        name = item["name"]
        title = item["title"]
        bump = item["bump"]
        if not isinstance(name, str) or not isinstance(title, str) or not isinstance(bump, str):
            raise RelnotesError("name, title and bump of a type must be texts")
        if not TYPE_NAME.fullmatch(name) or name in names or bump not in BUMPS:
            raise RelnotesError("bad type " + name)
        names.add(name)
        types.append(NoteType(name, title, bump))
    return types


# ---------------------------------------------------------------- notes

class Note:
    """A note file; problem is empty if the note can be used."""

    def __init__(self, file_name: str) -> None:
        self.file_name = file_name
        self.problem = ""
        self.id = ""
        self.type = ""
        self.number = 0
        self.scope = ""
        self.authors: list[str] = []
        self.text: list[str] = []

    def sort_key(self) -> tuple[bool, int, str, int]:
        is_word = DIGITS.fullmatch(self.id) is None
        return is_word, 0 if is_word else int(self.id), self.id, self.number

    def parse_name(self, config: Config) -> None:
        match = NOTE_NAME.fullmatch(self.file_name)
        if match is None:
            self.problem = "bad name"
            return
        self.id = match.group(1)
        self.type = match.group(2)
        number = match.group(4)
        if number is not None:
            self.number = int(number)
        if not config.has_type(self.type):
            self.problem = "unknown type " + self.type

    def parse_content(self, content: str) -> None:
        lines = split_lines(content)
        position = 0
        while position < len(lines) and lines[position].startswith("@"):
            if not self._parse_header(lines[position]):
                self.problem = "bad header " + lines[position].rstrip(" ")
                return
            position += 1
        self.text = clean_text(lines[position:])
        if not self.text:
            self.problem = "no text"
        elif has_heading(self.text):
            self.problem = "heading in text"

    def _parse_header(self, line: str) -> bool:
        word, _, rest = line.partition(" ")
        value = rest.strip(" ")
        if value == "":
            return False
        if word == "@scope" and self.scope == "":
            self.scope = value
            return True
        if word == "@author":
            self.authors.append(value)
            return True
        return False


def load_notes(config: Config) -> list[Note]:
    """All notes of the folder, sorted by file name."""
    notes: list[Note] = []
    if not os.path.isdir(config.folder):
        return notes
    for file_name in sorted(os.listdir(config.folder)):
        path = os.path.join(config.folder, file_name)
        if file_name == "README.md" or file_name.startswith(".") or not os.path.isfile(path):
            continue
        note = Note(file_name)
        note.parse_name(config)
        if note.problem == "":
            note.parse_content(read_file(path))
        notes.append(note)
    return notes


def report_problems(notes: list[Note], output: list[str]) -> bool:
    """Print the notes with problems; tell whether there are any."""
    found = False
    for note in notes:
        if note.problem != "":
            output.append(note.file_name + ": " + note.problem)
            found = True
    return found


# ---------------------------------------------------------------- the section

class ChangeEntry:
    """Notes of one type with the same text and scope."""

    def __init__(self, scope: str, text: list[str]) -> None:
        self.scope = scope
        self.text = text
        self.ids: list[str] = []
        self.authors: list[str] = []

    def add(self, note: Note) -> None:
        if note.id not in self.ids:
            self.ids.append(note.id)
        for author in note.authors:
            if author not in self.authors:
                self.authors.append(author)

    def format(self, config: Config) -> list[str]:
        lines: list[str] = []
        for line in self.text:
            if not lines:
                scope = f"**{self.scope}:** " if self.scope != "" else ""
                lines.append("- " + scope + line)
            else:
                lines.append("  " + line if line != "" else "")
        lines[-1] += " (" + self._reference(config) + ")"
        return lines

    def _reference(self, config: Config) -> str:
        parts = [format_id(note_id, config) for note_id in self.ids]
        if self.authors:
            parts.append("by " + join_names(self.authors))
        return ", ".join(parts)


def format_id(note_id: str, config: Config) -> str:
    shown = "#" + note_id if DIGITS.fullmatch(note_id) else note_id
    if config.has_link:
        return "[" + shown + "](" + config.link.replace("{id}", note_id) + ")"
    return shown


def join_names(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def collect_entries(notes: list[Note], type_name: str) -> list[ChangeEntry]:
    """The entries of a type in the order of the section."""
    entries: dict[tuple[str, str], ChangeEntry] = {}
    for note in sorted(notes, key=lambda item: item.sort_key()):
        if note.type != type_name:
            continue
        key = (note.scope, "\n".join(note.text))
        if key not in entries:
            entries[key] = ChangeEntry(note.scope, note.text)
        entries[key].add(note)
    return sorted(entries.values(), key=lambda entry: entry.scope)


class Section:
    """The part of the changelog for one version."""

    def __init__(self, heading: str, notes: list[Note], config: Config) -> None:
        self.lines = [heading]
        self.entry_count = 0
        for note_type in config.types:
            entries = collect_entries(notes, note_type.name)
            if not entries:
                continue
            self.entry_count += len(entries)
            self.lines.extend(["", "### " + note_type.title, ""])
            for entry in entries:
                self.lines.extend(entry.format(config))
        if self.entry_count == 0:
            self.lines.extend(["", "No notable changes."])


# ---------------------------------------------------------------- versions

def parse_version(text: str) -> tuple[int, int, int]:
    match = VERSION.fullmatch(text)
    if match is None:
        raise RelnotesError("bad version " + text)
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def format_version(version: tuple[int, int, int]) -> str:
    return f"{version[0]}.{version[1]}.{version[2]}"


def read_version(path: str) -> tuple[int, int, int]:
    if not os.path.exists(path):
        return 0, 0, 0
    return parse_version(read_file(path).strip(" \n"))


def raise_version(version: tuple[int, int, int], bump: str) -> tuple[int, int, int]:
    major, minor, patch = version
    if bump == "major":
        return major + 1, 0, 0
    if bump == "minor":
        return major, minor + 1, 0
    return major, minor, patch + 1


def automatic_bump(version: tuple[int, int, int], notes: list[Note], config: Config) -> str:
    used = {note.type for note in notes}
    highest = 0
    for note_type in config.types:
        if note_type.name in used:
            highest = max(highest, BUMPS.index(note_type.bump))
    if version[0] == 0 and BUMPS[highest] == "major":
        return "minor"
    return BUMPS[highest]


def check_date(text: str) -> None:
    match = DATE.fullmatch(text)
    if match is None:
        raise RelnotesError("the date must have the form YYYY-MM-DD")
    try:
        datetime.date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        raise RelnotesError("there is no day " + text)


# ---------------------------------------------------------------- changelog

def has_version(changelog: list[str], version: str) -> bool:
    heading = SECTION_START + version
    return any(line == heading or line.startswith(heading + " ") for line in changelog)


def insert_section(changelog: list[str], section: list[str]) -> list[str]:
    """The lines of the changelog with the section before the older ones."""
    for position, line in enumerate(changelog):
        if line.startswith(SECTION_START):
            before = changelog[:position]
            if before and not is_blank(before[-1]):
                before.append("")
            return before + section + [""] + changelog[position:]
    end = len(changelog)
    while end > 0 and is_blank(changelog[end - 1]):
        end -= 1
    before = changelog[:end] if end > 0 else [CHANGELOG_TITLE]
    return before + [""] + section


# ---------------------------------------------------------------- commands

def run_add(line: CommandLine, config: Config, output: list[str]) -> int:
    line.check_argument_count(2, 3)
    note_id = line.arguments[0]
    type_name = line.arguments[1]
    if not NOTE_ID.fullmatch(note_id):
        raise RelnotesError("bad ID " + note_id)
    config.check_type(type_name)

    headers: list[str] = []
    if line.has("--scope"):
        headers.append("@scope " + line.value("--scope", "").strip(" "))
    for author in line.all_values("--author"):
        headers.append("@author " + author.strip(" "))
    if any(header.endswith(" ") for header in headers):
        raise RelnotesError("SCOPE and NAME must not be empty")

    content = line.arguments[2] if len(line.arguments) == 3 else sys.stdin.read()
    text = clean_text(content.split("\n"))
    if not text:
        raise RelnotesError("the text is empty")
    if text[0].startswith("@") or has_heading(text):
        raise RelnotesError("the text must not begin with @ or have a line that begins with #")

    path = os.path.join(config.folder, f"{note_id}.{type_name}.md")
    number = 2
    while os.path.exists(path):
        path = os.path.join(config.folder, f"{note_id}.{type_name}.{number}.md")
        number += 1
    write_file(path, "\n".join(headers + text) + "\n")
    output.append("added " + path)
    return EXIT_OK


def run_check(line: CommandLine, config: Config, output: list[str]) -> int:
    line.check_argument_count(0, 0)
    notes = load_notes(config)
    report_problems(notes, output)
    good_ids = {note.id for note in notes if note.problem == ""}
    for note_id in line.all_values("--require"):
        if note_id not in good_ids:
            output.append("missing note for " + note_id)
    if output:
        return EXIT_FINDINGS
    output.append(f"{len(notes)} notes ok")
    return EXIT_OK


def run_preview(line: CommandLine, config: Config, output: list[str]) -> int:
    line.check_argument_count(0, 0)
    types = line.all_values("--type")
    for name in types:
        config.check_type(name)
    notes = load_notes(config)
    if report_problems(notes, output):
        return EXIT_FINDINGS
    if types:
        notes = [note for note in notes if note.type in types]
    if not notes:
        output.append("no notes")
        return EXIT_FINDINGS
    heading = SECTION_START + line.value("--version", "Unreleased")
    if line.has("--date"):
        heading += " (" + line.value("--date", "") + ")"
    section = Section(heading, notes, config)
    if line.has("--output"):
        write_file(line.value("--output", ""), "\n".join(section.lines) + "\n")
    else:
        output.extend(section.lines)
    return EXIT_OK


class Release:
    """The files that a release changes, checked before anything is written."""

    def __init__(self, config: Config, version: str, section: Section, notes: list[Note]) -> None:
        self.config = config
        self.version = version
        self.note_names = [note.file_name for note in notes]
        self.archive = ""
        changelog: list[str] = []
        if os.path.exists(config.changelog):
            changelog = split_lines(read_file(config.changelog))
        if has_version(changelog, version):
            raise RelnotesError("the changelog has the version " + version + " already")
        self.changelog = insert_section(changelog, section.lines)
        check_can_write(config.changelog)
        check_can_write(config.version)

    def set_archive(self, folder: str) -> None:
        """Move the notes to the folder of the version instead of deleting them."""
        self.archive = os.path.join(folder, self.version)
        for name in self.note_names:
            path = os.path.join(self.archive, name)
            if os.path.exists(path):
                raise RelnotesError(path + " exists already")
            check_can_write(path)

    def write(self, keep_notes: bool) -> None:
        write_file(self.config.changelog, "\n".join(self.changelog) + "\n")
        write_file(self.config.version, self.version + "\n")
        if keep_notes or not self.note_names:
            return
        if self.archive != "":
            os.makedirs(self.archive, exist_ok=True)
        for name in self.note_names:
            path = os.path.join(self.config.folder, name)
            if self.archive != "":
                os.rename(path, os.path.join(self.archive, name))
            else:
                os.remove(path)


def new_version(line: CommandLine, config: Config, current: tuple[int, int, int],
                notes: list[Note]) -> tuple[int, int, int]:
    if line.arguments:
        version = parse_version(line.arguments[0])
        if version <= current:
            raise RelnotesError("the version must be higher than " + format_version(current))
        return version
    bump = line.value("--bump", "auto")
    if bump == "auto":
        bump = automatic_bump(current, notes, config)
    return raise_version(current, bump)


def check_release_options(line: CommandLine) -> None:
    line.check_argument_count(0, 1)
    if not line.has("--date"):
        raise RelnotesError("release needs --date")
    check_date(line.value("--date", ""))
    bump = line.value("--bump", "auto")
    if bump != "auto" and bump not in BUMPS:
        raise RelnotesError("bad value for --bump: " + bump)
    if line.arguments and line.has("--bump"):
        raise RelnotesError("VERSION and --bump exclude each other")
    if line.has("--keep") and line.has("--archive"):
        raise RelnotesError("--keep and --archive exclude each other")


def run_release(line: CommandLine, config: Config, output: list[str]) -> int:
    check_release_options(line)
    current = read_version(config.version)
    notes = load_notes(config)
    version = format_version(new_version(line, config, current, notes))
    if report_problems(notes, output):
        return EXIT_FINDINGS
    if not notes and not line.has("--allow-empty"):
        output.append("no notes")
        return EXIT_FINDINGS

    heading = SECTION_START + version + " (" + line.value("--date", "") + ")"
    section = Section(heading, notes, config)
    release = Release(config, version, section, notes)
    if line.has("--archive"):
        release.set_archive(line.value("--archive", ""))
    if line.has("--dry-run"):
        output.extend(section.lines)
        return EXIT_OK
    release.write(line.has("--keep"))
    output.append(format_version(current) + " -> " + version)
    output.append(f"notes: {len(notes)}")
    output.append(f"entries: {section.entry_count}")
    return EXIT_OK


# ---------------------------------------------------------------- main

def run(argv: list[str], output: list[str]) -> int:
    line = parse_command_line(argv)
    config = load_config(line)
    if line.command == "add":
        return run_add(line, config, output)
    if line.command == "check":
        return run_check(line, config, output)
    if line.command == "preview":
        return run_preview(line, config, output)
    return run_release(line, config, output)


def main() -> int:
    output: list[str] = []
    try:
        status = run(sys.argv[1:], output)
    except (RelnotesError, OSError) as error:
        print("relnotes.py: " + str(error), file=sys.stderr)
        return EXIT_ERROR
    for text in output:
        print(text)
    return status


if __name__ == "__main__":
    sys.exit(main())
