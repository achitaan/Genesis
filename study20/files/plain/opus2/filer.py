#!/usr/bin/env python3
"""filer - sort files into folders by rules, with a journal and undo.

"run" and "plan" share all their logic. They differ only in the file system
they work on: DiskTree really changes files, PlannedTree only remembers what
would have been changed.
"""

import argparse
import filecmp
import os
import re
import shutil
import sys
from collections import Counter
from dataclasses import dataclass

EXIT_OK = 0
EXIT_FAILED = 1

CLASH_MODES = ("number", "skip", "replace")
ACTIONS = ("move", "copy", "delete", "keep")
NO_DEST = "-"  # stands in the journal for the target of a deleted file

PLACEHOLDER = re.compile(r"\{(name|stem|ext|type|parent|rule|count)\}")
SECTION_HEADER = re.compile(r"\[(?:settings|rule ([A-Za-z0-9_-]+))\]")


class FilerError(Exception):
    """An error that ends the program before anything is changed."""


# --- Paths -----------------------------------------------------------------

def split_ending(name):
    """Split a file name into stem and ending; the ending has its "."."""
    dot = name.rfind(".")
    return (name[:dot], name[dot:]) if dot > 0 else (name, "")


def folders_above(path):
    """Yield all folders on the way to path, the nearest first."""
    folder = os.path.dirname(path)
    while folder and folder != os.path.dirname(folder):
        yield folder
        folder = os.path.dirname(folder)


def make_folders_for(path):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)


def read_text(path):
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as file:
        return file.read()


def write_text(path, text, mode="w"):
    make_folders_for(path)
    with open(path, mode, encoding="utf-8", errors="surrogateescape", newline="") as file:
        file.write(text)


# --- File systems ----------------------------------------------------------

class DiskTree:
    """The real files."""

    def is_file(self, path):
        return os.path.isfile(path)

    def is_folder(self, path):
        return os.path.isdir(path)

    def exists(self, path):
        return os.path.lexists(path)

    def is_blocked(self, path):
        """Tell whether a folder on the way to path exists as a file."""
        return any(self.is_file(folder) for folder in folders_above(path))

    def same_contents(self, one, other):
        return filecmp.cmp(one, other, shallow=False)

    def move(self, path, dest):
        make_folders_for(dest)
        shutil.move(path, dest)

    def copy(self, path, dest):
        make_folders_for(dest)
        shutil.copy2(path, dest)

    def delete(self, path):
        os.remove(path)


class PlannedTree(DiskTree):
    """The files as they would be after changes that are only remembered."""

    def __init__(self):
        self.origins = {}  # changed path -> file on the disk with its contents, None if deleted
        self.new_folders = set()

    def is_file(self, path):
        if path in self.origins:
            return self.origins[path] is not None
        return super().is_file(path)

    def is_folder(self, path):
        return path in self.new_folders or super().is_folder(path)

    def exists(self, path):
        if path in self.origins:
            return self.is_file(path) or self.is_folder(path)
        return path in self.new_folders or super().exists(path)

    def same_contents(self, one, other):
        return super().same_contents(self.origin(one), self.origin(other))

    def origin(self, path):
        return self.origins.get(path, path)

    def move(self, path, dest):
        self.copy(path, dest)
        self.delete(path)

    def copy(self, path, dest):
        self.new_folders.update(folders_above(dest))
        self.origins[dest] = self.origin(path)

    def delete(self, path):
        self.origins[path] = None


# --- Rules file ------------------------------------------------------------

@dataclass
class Rule:
    name: str
    globs: list
    action: str = "move"
    folder: str = ""
    rename: str = "{name}"
    min_size: int = None
    max_size: int = None

    def fits(self, name, size, ignore_case):
        return (matches_any(name, self.globs, ignore_case)
                and (self.min_size is None or size >= self.min_size)
                and (self.max_size is None or size <= self.max_size))


@dataclass
class Rules:
    rules: list  # with the one for the setting "default", if any, at the end
    clash: str = "number"
    ignore_case: bool = False

    def find(self, name, size):
        for rule in self.rules:
            if rule.fits(name, size, self.ignore_case):
                return rule
        return None


def matches_any(name, globs, ignore_case):
    flags = re.DOTALL | (re.IGNORECASE if ignore_case else 0)
    return any(re.fullmatch(glob_to_regex(glob), name, flags) for glob in globs)


def glob_to_regex(glob):
    wildcards = {"*": ".*", "?": "."}
    return "".join(wildcards.get(char) or re.escape(char) for char in glob)


def one_of(*choices):
    def parse(value):
        if value not in choices:
            raise ValueError(f"must be one of {', '.join(choices)}")
        return value
    return parse


def parse_yes_or_no(value):
    return one_of("yes", "no")(value) == "yes"


def parse_globs(value):
    globs = [glob.strip(" ") for glob in value.split(",")]
    if "" in globs:
        raise ValueError("empty GLOB")
    return globs


def parse_size(value):
    if not re.fullmatch(r"[0-9]+", value):
        raise ValueError("not a number of bytes")
    return int(value)


def check_placeholders(template):
    rest = PLACEHOLDER.sub("", template)
    if "{" in rest or "}" in rest:
        raise ValueError("a brace that belongs to no placeholder")


def parse_folder(value):
    check_placeholders(value)
    if value.startswith("/"):
        raise ValueError("must not begin with /")
    if any(part in (".", "..") for part in value.split("/")):
        raise ValueError('must not have a part "." or ".."')
    return value


def parse_rename(value):
    check_placeholders(value)
    if "/" in value:
        raise ValueError("must not contain /")
    if not any(needed in value for needed in ("{name}", "{stem}", "{count}")):
        raise ValueError("needs {name}, {stem} or {count}")
    return value


# For each key: the attribute it sets and the function that reads its value.
SETTINGS_KEYS = {
    "clash": ("clash", one_of(*CLASH_MODES)),
    "ignore-case": ("ignore_case", parse_yes_or_no),
    "default": ("default", parse_folder),
}
RULE_KEYS = {
    "match": ("globs", parse_globs),
    "action": ("action", one_of(*ACTIONS)),
    "folder": ("folder", parse_folder),
    "rename": ("rename", parse_rename),
    "min-size": ("min_size", parse_size),
    "max-size": ("max_size", parse_size),
}


def parse_sections(text):
    """Return the sections as a dictionary from rule name to values.

    The section [settings] has the name None. Raise ValueError if a line is
    wrong.
    """
    sections = {}
    keys = values = None
    for number, line in enumerate(text.split("\n"), 1):
        line = line.strip(" ")
        if not line or line.startswith(("#", ";")):
            continue
        header = SECTION_HEADER.fullmatch(line)
        if header:
            name = header[1]
            if name in sections:
                raise ValueError(f"line {number}: section given twice")
            keys = SETTINGS_KEYS if name is None else RULE_KEYS
            values = sections[name] = {}
            continue
        key, equals, value = (part.strip(" ") for part in line.partition("="))
        if not equals or values is None or key not in keys:
            raise ValueError(f"line {number}: not expected here: {line}")
        attribute, parse = keys[key]
        if attribute in values:
            raise ValueError(f"line {number}: {key} given twice")
        try:
            values[attribute] = parse(value)
        except ValueError as error:
            raise ValueError(f"line {number}: {key}: {error}") from error
    return sections


def parse_rules(text):
    sections = parse_sections(text)
    settings = sections.pop(None, {})
    default_folder = settings.pop("default", None)
    rules = []
    for name, values in sections.items():
        if "globs" not in values:
            raise ValueError(f"rule {name} has no match")
        rules.append(Rule(name, **values))
    if default_folder is not None:
        rules.append(Rule("default", ["*"], folder=default_folder))
    return Rules(rules, **settings)


def read_rules(path):
    try:
        return parse_rules(read_text(path))
    except (OSError, ValueError) as error:
        raise FilerError(f"{path}: {error}") from error


# --- Journal ---------------------------------------------------------------

@dataclass
class Change:
    run: int
    kind: str  # move, copy, delete or duplicate
    path: str
    dest: str = NO_DEST

    def to_line(self):
        return f"{self.run}\t{self.kind}\t{self.path}\t{self.dest}\n"


def read_journal(path):
    changes = []
    for line in read_text(path).split("\n"):
        if line:
            run, kind, source, dest = line.split("\t")
            changes.append(Change(int(run), kind, source, dest))
    return changes


# --- run and plan ----------------------------------------------------------

def files_below(folder, recursive):
    """Return the paths of the visible files below folder, in order."""
    found = []
    for parent, folders, names in os.walk(folder):
        folders[:] = [name for name in folders if recursive and not name.startswith(".")]
        found += [os.path.join(parent, name) for name in names if not name.startswith(".")]
    return sorted(found)  # all share the prefix "folder/"


def list_files(options, ignore_case):
    """Return the paths of all files that run has to deal with."""
    paths = {}  # used as an ordered set
    for source in options.sources:
        for path in files_below(source, options.recursive):
            name = os.path.basename(path)
            if path.startswith(options.into + "/"):
                continue
            if options.only and not matches_any(name, options.only, ignore_case):
                continue
            if matches_any(name, options.skip, ignore_case):
                continue
            paths[path] = True
    return list(paths)


class Stop(Exception):
    """A target is in the way; the run ends here."""


class Filing:
    """One run (or plan): deals with files one by one."""

    def __init__(self, tree, rules, target, clash, drop_duplicates):
        self.tree = tree
        self.rules = rules
        self.target = target
        self.clash = clash
        self.drop_duplicates = drop_duplicates
        self.rule_uses = Counter()  # by id, as names need not be unique
        self.counts = Counter()     # for the summary
        self.output = []
        self.changes = []           # (kind, path, dest) for the journal

    def file_all(self, paths):
        """Deal with the files in order; return False if the run had to stop."""
        try:
            for path in paths:
                self.file_one(path)
        except Stop as stop:
            self.output.append(f"stop {stop}")
            return False
        return True

    def file_one(self, path):
        rule = self.rules.find(os.path.basename(path), os.path.getsize(path))
        if rule is None or rule.action == "keep":
            self.counts["left"] += 1
            return
        if rule.action == "delete":
            self.tree.delete(path)
            self.record("delete", "deleted", f"delete {path}", path)
            return

        self.rule_uses[id(rule)] += 1
        dest = self.destination(rule, path)
        if self.tree.is_folder(dest) or self.tree.is_blocked(dest):
            raise Stop(f"{path}: {dest}")

        arrow = "->"
        if self.tree.is_file(dest):
            if (self.drop_duplicates and rule.action == "move"
                    and self.tree.same_contents(path, dest)):
                self.tree.delete(path)
                self.record("duplicate", "duplicates", f"duplicate {path} = {dest}", path, dest)
                return
            if self.clash == "skip":
                self.counts["skipped"] += 1
                self.output.append(f"skip {path}: {dest}")
                return
            if self.clash == "number":
                dest = self.free_name(dest)
            else:
                arrow = "=>"
        self.transfer(rule.action, path, arrow, dest)

    def transfer(self, action, path, arrow, dest):
        if action == "move":
            self.tree.move(path, dest)
            summary_word = "moved"
        else:
            self.tree.copy(path, dest)
            summary_word = "copied"
        self.record(action, summary_word, f"{action} {path} {arrow} {dest}", path, dest)

    def record(self, kind, summary_word, line, path, dest=NO_DEST):
        self.counts[summary_word] += 1
        self.output.append(line)
        self.changes.append((kind, path, dest))

    def destination(self, rule, path):
        folder, name = os.path.split(path)
        stem, ending = split_ending(name)
        values = {
            "name": name,
            "stem": stem,
            "ext": ending,
            "type": ending[1:].lower() or "none",
            "parent": os.path.basename(folder),
            "rule": rule.name,
            "count": f"{self.rule_uses[id(rule)]:03d}",
        }

        def fill_in(template):
            return PLACEHOLDER.sub(lambda match: values[match[1]], template)

        parts = [part for part in fill_in(rule.folder).split("/") if part]
        return "/".join([self.target, *parts, fill_in(rule.rename)])

    def free_name(self, dest):
        """Return dest with the first number for which nothing exists."""
        folder, name = os.path.split(dest)
        stem, ending = split_ending(name)
        number = 1
        while True:
            candidate = f"{folder}/{stem}-{number}{ending}"
            if not self.tree.exists(candidate):
                return candidate
            number += 1

    def summary(self):
        words = ("moved", "copied", "deleted", "duplicates", "skipped", "left")
        return ", ".join(f"{word} {self.counts[word]}" for word in words)


def add_to_journal(path, changes):
    """Append the changes of one run, as (kind, path, dest), to the journal."""
    old = read_journal(path) if os.path.exists(path) else []
    run = old[-1].run + 1 if old else 1
    write_text(path, "".join(Change(run, *change).to_line() for change in changes), mode="a")


def command_file(options):
    """Carry out run or plan."""
    rules = read_rules(options.rules)
    for source in options.sources:
        if not os.path.isdir(source):
            raise FilerError(f"{source} is not a folder")
    if os.path.isfile(options.into):
        raise FilerError(f"{options.into} is a file")

    is_plan = options.command == "plan"
    filing = Filing(PlannedTree() if is_plan else DiskTree(), rules, options.into,
                    options.on_clash or rules.clash, options.drop_duplicates)
    try:
        finished = filing.file_all(list_files(options, rules.ignore_case))
    finally:  # what was done must be in the journal, whatever happens
        if filing.changes and not is_plan:
            add_to_journal(options.journal, filing.changes)
    output = [] if options.quiet else filing.output
    return [*output, filing.summary()], EXIT_OK if finished else EXIT_FAILED


# --- undo ------------------------------------------------------------------

def undo_change(tree, change):
    """Take back one change; return the first word of the line about it."""
    if change.kind == "delete":
        return "lost"
    if not tree.is_file(change.dest):
        return "failed"
    if change.kind == "copy":
        tree.delete(change.dest)
        return "removed"
    if tree.exists(change.path) or tree.is_blocked(change.path):
        return "failed"
    if change.kind == "move":
        tree.move(change.dest, change.path)
    else:
        tree.copy(change.dest, change.path)
    return "restored"


def command_undo(options):
    if not os.path.isfile(options.journal):
        raise FilerError(f"there is no journal {options.journal}")
    changes = read_journal(options.journal)
    runs = sorted({change.run for change in changes})
    if not options.all:
        runs = runs[-options.steps:]
    undone = [change for change in changes if change.run in runs]
    kept = [change for change in changes if change.run not in runs]

    tree = DiskTree()
    counts = Counter()
    output = []
    for change in reversed(undone):
        word = undo_change(tree, change)
        counts[word] += 1
        output.append(f"{word} {change.dest if word == 'removed' else change.path}")

    if kept:
        write_text(options.journal, "".join(change.to_line() for change in kept))
    else:
        os.remove(options.journal)
    output.append(f"runs {len(runs)}, undone {counts['restored'] + counts['removed']}, "
                  f"lost {counts['lost']}, failed {counts['failed']}")
    return output, EXIT_FAILED if counts["failed"] else EXIT_OK


# --- Command line ----------------------------------------------------------

def parse_steps(text):
    if not re.fullmatch(r"[0-9]+", text) or int(text) < 1:
        raise argparse.ArgumentTypeError(f"not a number of at least 1: {text!r}")
    return int(text)


def parse_arguments(arguments):
    parser = argparse.ArgumentParser(prog="filer", add_help=False, allow_abbrev=False)
    parser.add_argument("--rules", default="filer.ini", metavar="FILE")
    parser.add_argument("--journal", default="filer.log", metavar="FILE")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    for name in ("run", "plan"):
        command = commands.add_parser(name, add_help=False, allow_abbrev=False)
        command.set_defaults(function=command_file)
        command.add_argument("sources", nargs="+", metavar="SOURCE")
        command.add_argument("--into", required=True, metavar="TARGET")
        command.add_argument("--recursive", action="store_true")
        command.add_argument("--only", action="append", default=[], metavar="GLOB")
        command.add_argument("--skip", action="append", default=[], metavar="GLOB")
        command.add_argument("--on-clash", choices=CLASH_MODES)
        command.add_argument("--drop-duplicates", action="store_true")
        command.add_argument("--quiet", action="store_true")

    undo = commands.add_parser("undo", add_help=False, allow_abbrev=False)
    undo.set_defaults(function=command_undo)
    how_many = undo.add_mutually_exclusive_group()
    how_many.add_argument("--steps", type=parse_steps, default=1, metavar="N")
    how_many.add_argument("--all", action="store_true")
    return parser.parse_args(arguments)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    options = parse_arguments(sys.argv[1:])
    try:
        output, status = options.function(options)
    except (FilerError, OSError) as error:
        print(f"filer: {error}", file=sys.stderr)
        return EXIT_FAILED
    for line in output:
        print(line)
    return status


if __name__ == "__main__":
    sys.exit(main())
