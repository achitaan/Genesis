#!/usr/bin/env python3
"""filer - sort files into folders by rules, with a journal and undo."""

import filecmp
import os
import re
import shutil
import sys
from dataclasses import dataclass

CLASH_MODES = ("number", "skip", "replace")
ACTIONS = ("move", "copy", "delete", "keep")
PLACEHOLDER = re.compile(r"\{(name|stem|ext|type|parent|rule|count)\}")
ENCODING = {"encoding": "utf-8", "errors": "surrogateescape"}


class UsageError(Exception):
    """The command line is wrong (exit status 2)."""


class FilerError(Exception):
    """Something else is wrong (exit status 1)."""


# ---------------------------------------------------------------- command line

GLOBAL_OPTIONS = {"--rules": "value", "--journal": "value"}
RUN_OPTIONS = {
    "--into": "value", "--recursive": "flag", "--only": "list",
    "--skip": "list", "--on-clash": "value", "--drop-duplicates": "flag",
    "--quiet": "flag",
}
UNDO_OPTIONS = {"--steps": "value", "--all": "flag"}


def take_option(argv, index, kinds, options):
    """Store the option at argv[index]; return the index after it."""
    name = argv[index]
    kind = kinds.get(name)
    if kind is None:
        raise UsageError(f"unknown option {name}")
    if kind == "flag":
        options[name] = True
        return index + 1
    if index + 1 >= len(argv) or argv[index + 1].startswith("-"):
        raise UsageError(f"{name} needs a value")
    value = argv[index + 1]
    if name == "--on-clash" and value not in CLASH_MODES:
        raise UsageError(f"bad mode {value}")
    if name == "--steps" and not (re.fullmatch("[0-9]+", value) and int(value) >= 1):
        raise UsageError(f"bad number {value}")
    if kind == "list":
        options.setdefault(name, []).append(value)
    else:
        options[name] = value
    return index + 2


def parse_command_line(argv):
    """Return (command, options, sources)."""
    options = {}
    index = 0
    while index < len(argv) and argv[index].startswith("-"):
        index = take_option(argv, index, GLOBAL_OPTIONS, options)
    if index == len(argv):
        raise UsageError("no command")
    command = argv[index]
    if command not in ("run", "plan", "undo"):
        raise UsageError(f"unknown command {command}")
    kinds = UNDO_OPTIONS if command == "undo" else RUN_OPTIONS
    sources = []
    index += 1
    while index < len(argv):
        if argv[index].startswith("-"):
            index = take_option(argv, index, kinds, options)
        else:
            sources.append(argv[index])
            index += 1
    if command == "undo":
        if sources:
            raise UsageError("superfluous argument")
        if "--steps" in options and "--all" in options:
            raise UsageError("--steps and --all exclude each other")
    elif not sources or "--into" not in options:
        raise UsageError("SOURCE and --into are needed")
    return command, options, sources


# ---------------------------------------------------------------- rules file

@dataclass
class Rule:
    name: str
    match: list
    action: str = "move"
    folder: str = ""
    rename: str = "{name}"
    min_size: int = None
    max_size: int = None


@dataclass
class Rules:
    rules: list
    clash: str = "number"
    ignore_case: bool = False
    default: str = None


def check_braces(text):
    rest = PLACEHOLDER.sub("", text)
    if "{" in rest or "}" in rest:
        raise FilerError(f"bad placeholder in {text!r}")


def check_folder(text):
    check_braces(text)
    if text.startswith("/") or any(part in (".", "..") for part in text.split("/")):
        raise FilerError(f"bad folder {text!r}")
    return text


def check_choice(value, choices):
    if value not in choices:
        raise FilerError(f"bad value {value!r}")
    return value


def check_size(value):
    if not re.fullmatch("[0-9]+", value):
        raise FilerError(f"bad size {value!r}")
    return int(value)


def check_match(value):
    globs = [glob.strip(" ") for glob in value.split(",")]
    if not all(globs):
        raise FilerError("empty pattern in match")
    return globs


def check_rename(value):
    check_braces(value)
    if "/" in value or not any(p in value for p in ("{name}", "{stem}", "{count}")):
        raise FilerError(f"bad rename {value!r}")
    return value


SETTING_KEYS = {
    "clash": lambda v: check_choice(v, CLASH_MODES),
    "ignore-case": lambda v: check_choice(v, ("yes", "no")) == "yes",
    "default": check_folder,
}
RULE_KEYS = {
    "match": check_match,
    "action": lambda v: check_choice(v, ACTIONS),
    "folder": check_folder,
    "rename": check_rename,
    "min-size": check_size,
    "max-size": check_size,
}


def read_sections(text):
    """Return {header: {key: value}} in file order."""
    sections = {}
    current = None
    for number, line in enumerate(text.split("\n"), 1):
        line = line.strip(" ")
        if not line or line[0] in "#;":
            continue
        if line == "[settings]" or re.fullmatch(r"\[rule [A-Za-z0-9_-]+\]", line):
            if line in sections:
                raise FilerError(f"line {number}: section given twice")
            current = sections[line] = {}
            continue
        key, equals, value = line.partition("=")
        if not equals or current is None:
            raise FilerError(f"line {number}: not understood")
        key = key.strip(" ")
        if key in current:
            raise FilerError(f"line {number}: key given twice")
        current[key] = value.strip(" ")
    return sections


def load_rules(path):
    try:
        with open(path, **ENCODING) as file:
            text = file.read()
    except OSError as error:
        raise FilerError(f"cannot read rules file: {error}")
    result = Rules(rules=[])
    for header, entries in read_sections(text).items():
        checks = SETTING_KEYS if header == "[settings]" else RULE_KEYS
        values = {}
        for key, value in entries.items():
            if key not in checks:
                raise FilerError(f"{header}: unknown key {key!r}")
            values[key.replace("-", "_")] = checks[key](value)
        if header == "[settings]":
            for key, value in values.items():
                setattr(result, key, value)
        elif "match" not in values:
            raise FilerError(f"{header}: no match")
        else:
            result.rules.append(Rule(name=header[len("[rule "):-1], **values))
    return result


def glob_regex(glob, ignore_case):
    parts = {"*": ".*", "?": "."}
    pattern = "".join(parts.get(char) or re.escape(char) for char in glob)
    return re.compile(pattern, re.DOTALL | (re.IGNORECASE if ignore_case else 0))


def matches_any(name, globs, ignore_case):
    return any(glob_regex(glob, ignore_case).fullmatch(name) for glob in globs)


# ---------------------------------------------------------------- file access

def ancestors(path):
    """The folders on the way to path, nearest first."""
    parent = os.path.dirname(path)
    while parent and parent != os.path.dirname(parent):
        yield parent
        parent = os.path.dirname(parent)


def make_parents(path):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)


class Disk:
    """Looks at and changes the real files."""

    def is_file(self, path):
        return os.path.isfile(path)

    def is_dir(self, path):
        return os.path.isdir(path)

    def same_contents(self, path, other):
        return filecmp.cmp(path, other, shallow=False)

    def move(self, path, dest):
        make_parents(dest)
        shutil.move(path, dest)

    def copy(self, path, dest):
        make_parents(dest)
        shutil.copy2(path, dest)

    def delete(self, path):
        os.remove(path)


class DryRun(Disk):
    """Changes nothing, but remembers what would have changed."""

    def __init__(self):
        self.files = {}  # path -> real file with its contents, None if gone
        self.folders = set()

    def _source(self, path):
        path = os.path.normpath(path)
        return self.files.get(path, path)

    def is_file(self, path):
        source = self._source(path)
        return source is not None and os.path.isfile(source)

    def is_dir(self, path):
        return os.path.normpath(path) in self.folders or os.path.isdir(path)

    def same_contents(self, path, other):
        return super().same_contents(self._source(path), self._source(other))

    def move(self, path, dest):
        self.copy(path, dest)
        self.delete(path)

    def copy(self, path, dest):
        dest = os.path.normpath(dest)
        self.folders.update(ancestors(dest))
        self.files[dest] = self._source(path)

    def delete(self, path):
        self.files[os.path.normpath(path)] = None


def blocked(disk, path):
    """Whether a folder on the way to path exists as a file."""
    return any(disk.is_file(folder) for folder in ancestors(path))


def files_below(source, recursive):
    """Relative paths of the files below source, hidden ones left out, sorted."""
    found = []
    for folder, subfolders, names in os.walk(source):
        subfolders[:] = [d for d in subfolders if recursive and not d.startswith(".")]
        for name in names:
            path = os.path.join(folder, name)
            if not name.startswith(".") and os.path.isfile(path):
                found.append(os.path.relpath(path, source).replace(os.sep, "/"))
    return sorted(found)


def list_files(sources, target, options, ignore_case):
    only = options.get("--only")
    skip = options.get("--skip", [])
    below_target = os.path.normpath(target) + "/"
    seen = set()
    result = []
    for source in sources:
        for relative in files_below(source, "--recursive" in options):
            path = f"{source}/{relative}"
            normal = os.path.normpath(path)
            name = os.path.basename(path)
            if normal in seen or normal.startswith(below_target):
                continue
            if only and not matches_any(name, only, ignore_case):
                continue
            if matches_any(name, skip, ignore_case):
                continue
            seen.add(normal)
            result.append(path)
    return result


# ---------------------------------------------------------------- journal

def read_journal(path):
    """Return the entries of the journal as [run, kind, path, dest] lists."""
    with open(path, newline="", **ENCODING) as file:
        lines = [line for line in file.read().split("\n") if line]
    entries = []
    for line in lines:
        fields = line.split("\t")
        if len(fields) != 4 or not re.fullmatch("[0-9]+", fields[0]):
            raise FilerError(f"journal {path} is damaged")
        entries.append([int(fields[0])] + fields[1:])
    return entries


class Journal:
    """Appends the changes of one run."""

    def __init__(self, path):
        if os.path.isdir(path) or blocked(Disk(), path):
            raise FilerError(f"cannot write journal {path}")
        self.path = path
        entries = read_journal(path) if os.path.exists(path) else []
        self.run = entries[-1][0] + 1 if entries else 1

    def add(self, kind, path, dest="-"):
        make_parents(self.path)
        with open(self.path, "a", newline="", **ENCODING) as file:
            file.write(f"{self.run}\t{kind}\t{path}\t{dest}\n")


class NoJournal:
    def add(self, kind, path, dest="-"):
        pass


# ---------------------------------------------------------------- run and plan

def split_ext(name):
    """Split a file name into stem and extension (with its dot)."""
    dot = name.rfind(".")
    if dot <= 0:
        return name, ""
    return name[:dot], name[dot:]


def fill(text, path, rule, count):
    name = os.path.basename(path)
    stem, ext = split_ext(name)
    values = {
        "name": name,
        "stem": stem,
        "ext": ext,
        "type": ext[1:].lower() or "none",
        "parent": os.path.basename(os.path.dirname(path)),
        "rule": rule.name,
        "count": f"{count:03d}",
    }
    return PLACEHOLDER.sub(lambda found: values[found.group(1)], text)


def free_name(disk, dest):
    folder, name = os.path.split(dest)
    stem, ext = split_ext(name)
    number = 1
    while True:
        candidate = os.path.join(folder, f"{stem}-{number}{ext}")
        if not disk.is_file(candidate) and not disk.is_dir(candidate):
            return candidate
        number += 1


class Stop(Exception):
    """The run cannot go on at this file."""


class Run:
    def __init__(self, rules, options, disk, journal):
        self.rules = rules
        self.target = options["--into"]
        self.clash = options.get("--on-clash", rules.clash)
        self.drop_duplicates = "--drop-duplicates" in options
        self.quiet = "--quiet" in options
        self.disk = disk
        self.journal = journal
        self.uses = {}  # position of a rule -> files it was used for
        self.totals = dict.fromkeys(
            ("moved", "copied", "deleted", "duplicates", "skipped", "left"), 0)
        self.candidates = list(rules.rules)
        if rules.default is not None:
            self.candidates.append(Rule("default", ["*"], folder=rules.default))

    def find_rule(self, path):
        name = os.path.basename(path)
        size = os.path.getsize(path)
        for position, rule in enumerate(self.candidates):
            if (matches_any(name, rule.match, self.rules.ignore_case)
                    and (rule.min_size is None or size >= rule.min_size)
                    and (rule.max_size is None or size <= rule.max_size)):
                return position, rule
        return None, None

    def report(self, line):
        if not self.quiet:
            print(line)

    def handle(self, path):
        position, rule = self.find_rule(path)
        if rule is None or rule.action == "keep":
            self.totals["left"] += 1
        elif rule.action == "delete":
            self.report(f"delete {path}")
            self.disk.delete(path)
            self.journal.add("delete", path)
            self.totals["deleted"] += 1
        else:
            count = self.uses[position] = self.uses.get(position, 0) + 1
            self.transfer(path, rule, count)

    def transfer(self, path, rule, count):
        """Move or copy one file as the rule says."""
        folder = fill(rule.folder, path, rule, count)
        parts = [part for part in folder.split("/") if part]
        dest = "/".join([self.target, *parts, fill(rule.rename, path, rule, count)])
        if self.disk.is_dir(dest) or blocked(self.disk, dest):
            self.report(f"stop {path}: {dest}")
            raise Stop

        arrow = "->"
        if self.disk.is_file(dest):
            if (self.drop_duplicates and rule.action == "move"
                    and self.disk.same_contents(path, dest)):
                self.report(f"duplicate {path} = {dest}")
                self.disk.delete(path)
                self.journal.add("duplicate", path, dest)
                self.totals["duplicates"] += 1
                return
            if self.clash == "skip":
                self.report(f"skip {path}: {dest}")
                self.totals["skipped"] += 1
                return
            if self.clash == "number":
                dest = free_name(self.disk, dest)
            else:
                arrow = "=>"

        self.report(f"{rule.action} {path} {arrow} {dest}")
        if rule.action == "move":
            self.disk.move(path, dest)
            self.totals["moved"] += 1
        else:
            self.disk.copy(path, dest)
            self.totals["copied"] += 1
        self.journal.add(rule.action, path, dest)

    def all(self, paths):
        """Handle the files; return the exit status."""
        status = 0
        try:
            for path in paths:
                self.handle(path)
        except Stop:
            status = 1
        print(", ".join(f"{key} {value}" for key, value in self.totals.items()))
        return status


def run_command(command, options, sources):
    rules = load_rules(options.get("--rules", "filer.ini"))
    target = options["--into"]
    for source in sources:
        if not os.path.isdir(source):
            raise FilerError(f"{source} is not a folder")
    if os.path.isfile(target):
        raise FilerError(f"{target} is a file")
    if command == "plan":
        disk, journal = DryRun(), NoJournal()
    else:
        disk, journal = Disk(), Journal(options.get("--journal", "filer.log"))
    paths = list_files(sources, target, options, rules.ignore_case)
    return Run(rules, options, disk, journal).all(paths)


# ---------------------------------------------------------------- undo

def undo_change(disk, kind, path, dest):
    """Take back one change; return (outcome, line to print)."""
    if kind == "delete":
        return "lost", f"lost {path}"
    if not disk.is_file(dest):
        return "failed", f"failed {path}"
    if kind == "copy":
        disk.delete(dest)
        return "undone", f"removed {dest}"
    if os.path.lexists(path) or blocked(disk, path):
        return "failed", f"failed {path}"
    if kind == "move":
        disk.move(dest, path)
    else:
        disk.copy(dest, path)
    return "undone", f"restored {path}"


def undo_command(options):
    path = options.get("--journal", "filer.log")
    if not os.path.isfile(path):
        raise FilerError(f"no journal {path}")
    entries = read_journal(path)
    runs = list(dict.fromkeys(entry[0] for entry in entries))
    steps = len(runs) if "--all" in options else int(options.get("--steps", 1))
    chosen = set(runs[-steps:]) if runs else set()

    totals = {"undone": 0, "lost": 0, "failed": 0}
    disk = Disk()
    for run, kind, source, dest in reversed(entries):
        if run not in chosen:
            continue
        outcome, line = undo_change(disk, kind, source, dest)
        totals[outcome] += 1
        print(line)

    remaining = [entry for entry in entries if entry[0] not in chosen]
    if remaining:
        with open(path, "w", newline="", **ENCODING) as file:
            for entry in remaining:
                file.write("\t".join(map(str, entry)) + "\n")
    else:
        os.remove(path)
    print(f"runs {len(chosen)}, " +
          ", ".join(f"{key} {value}" for key, value in totals.items()))
    return 1 if totals["failed"] else 0


def main(argv):
    sys.stdout.reconfigure(**ENCODING)
    try:
        command, options, sources = parse_command_line(argv)
        if command == "undo":
            return undo_command(options)
        return run_command(command, options, sources)
    except UsageError as error:
        print(f"filer: {error}", file=sys.stderr)
        return 2
    except (FilerError, OSError) as error:
        print(f"filer: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
