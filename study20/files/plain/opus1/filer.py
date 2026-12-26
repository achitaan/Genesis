#!/usr/bin/env python3
"""filer - sort files into folders by rules, with a journal and undo.

A run has two phases. First every file is matched against the rules and dealt
with on a FileTree, a view of the disk that remembers changes without making
them; the result is a Plan. Then "run" carries the plan out and writes the
journal, while "plan" only prints it.
"""

import filecmp
import os
import re
import shutil
import sys
from collections import Counter
from dataclasses import dataclass, field

EXIT_OK, EXIT_ERROR, EXIT_USAGE = 0, 1, 2

DEFAULT_RULES = "filer.ini"
DEFAULT_JOURNAL = "filer.log"
CLASH_MODES = ("number", "skip", "replace")
ACTIONS = ("move", "copy", "delete", "keep")


class UsageError(Exception):
    """The command line is wrong."""


class FilerError(Exception):
    """The command cannot be carried out; nothing has been changed."""


# === Command line ===

FLAG, VALUE, REPEATED = "flag", "value", "repeated"

GLOBAL_OPTIONS = {"--rules": VALUE, "--journal": VALUE}
RUN_OPTIONS = {
    "--into": VALUE,
    "--recursive": FLAG,
    "--only": REPEATED,
    "--skip": REPEATED,
    "--on-clash": VALUE,
    "--drop-duplicates": FLAG,
    "--quiet": FLAG,
}
UNDO_OPTIONS = {"--steps": VALUE, "--all": FLAG}


class OptionReader:
    """Collects the values of the options described by kinds (name -> kind)."""

    def __init__(self, kinds):
        self.kinds = kinds
        self.values = {name: [] if kind == REPEATED else None
                       for name, kind in kinds.items()}

    def read(self, args, index):
        """Read the option at args[index]; return the index behind it."""
        name = args[index]
        kind = self.kinds.get(name)
        if kind is None:
            raise UsageError(f"unknown option {name}")
        if kind == FLAG:
            self.values[name] = True
            return index + 1
        if index + 1 == len(args) or args[index + 1].startswith("-"):
            raise UsageError(f"{name} needs a value")
        value = args[index + 1]
        if kind == REPEATED:
            self.values[name].append(value)
        else:
            self.values[name] = value
        return index + 2


def read_command_arguments(args, kinds):
    """Return the option values and the arguments, which must stand together."""
    reader = OptionReader(kinds)
    arguments = []
    arguments_end = None
    index = 0
    while index < len(args):
        if args[index].startswith("-"):
            index = reader.read(args, index)
            continue
        if arguments and index != arguments_end:
            raise UsageError(f"superfluous argument {args[index]}")
        arguments.append(args[index])
        index += 1
        arguments_end = index
    return reader.values, arguments


@dataclass
class RunRequest:
    sources: list
    target: str
    recursive: bool
    only: list
    skip: list
    clash: str  # None: as the rules file says
    drop_duplicates: bool
    quiet: bool


def parse_run_request(args):
    options, sources = read_command_arguments(args, RUN_OPTIONS)
    if not sources:
        raise UsageError("no SOURCE given")
    if not options["--into"]:
        raise UsageError("--into TARGET is required")
    clash = options["--on-clash"]
    if clash is not None and clash not in CLASH_MODES:
        raise UsageError(f"unknown mode {clash}")
    return RunRequest(
        sources=sources,
        target=options["--into"],
        recursive=bool(options["--recursive"]),
        only=options["--only"],
        skip=options["--skip"],
        clash=clash,
        drop_duplicates=bool(options["--drop-duplicates"]),
        quiet=bool(options["--quiet"]),
    )


def parse_undo_steps(args):
    """Return how many runs to undo, None for all."""
    options, arguments = read_command_arguments(args, UNDO_OPTIONS)
    if arguments:
        raise UsageError(f"superfluous argument {arguments[0]}")
    steps = options["--steps"]
    if options["--all"]:
        if steps is not None:
            raise UsageError("--steps and --all exclude each other")
        return None
    if steps is None:
        return 1
    if not is_whole_number(steps) or int(steps) < 1:
        raise UsageError(f"--steps needs a whole number of at least 1, not {steps}")
    return int(steps)


def is_whole_number(text):
    return re.fullmatch("[0-9]+", text) is not None


# === Rules file ===

PLACEHOLDER = re.compile(r"\{(name|stem|ext|type|parent|rule|count)\}")
SECTION_HEADER = re.compile(r"\[(?:settings|rule ([A-Za-z0-9_-]+))\]")


@dataclass(eq=False)
class Rule:
    name: str
    globs: list = field(default_factory=list)
    action: str = "move"
    folder: str = ""
    rename: str = "{name}"
    min_size: int = None
    max_size: int = None

    def fits_size(self, size):
        return ((self.min_size is None or size >= self.min_size)
                and (self.max_size is None or size <= self.max_size))


@dataclass
class RuleBook:
    rules: list
    clash: str
    ignore_case: bool

    def find(self, name, size):
        """Return the first rule that fits a file, or None."""
        for rule in self.rules:
            if matches_any(rule.globs, name, self.ignore_case) and rule.fits_size(size):
                return rule
        return None


def matches_any(globs, name, ignore_case):
    return any(glob_matches(glob, name, ignore_case) for glob in globs)


def glob_matches(glob, name, ignore_case):
    wildcards = {"*": ".*", "?": "."}
    pattern = "".join(wildcards.get(char) or re.escape(char)
                      for char in re.sub(r"\*+", "*", glob))
    flags = re.DOTALL | (re.IGNORECASE if ignore_case else 0)
    return re.fullmatch(pattern, name, flags) is not None


def parse_choice(*choices):
    def parse(value):
        if value not in choices:
            raise ValueError(f"must be one of {', '.join(choices)}")
        return value
    return parse


def parse_yes_no(value):
    return parse_choice("yes", "no")(value) == "yes"


def parse_size(value):
    if not is_whole_number(value):
        raise ValueError("must be a whole number")
    return int(value)


def parse_globs(value):
    globs = [glob.strip(" ") for glob in value.split(",")]
    if "" in globs:
        raise ValueError("has an empty GLOB")
    return globs


def check_placeholders(template):
    if re.search(r"[{}]", PLACEHOLDER.sub("", template)):
        raise ValueError("has a brace outside a placeholder")


def parse_folder(value):
    check_placeholders(value)
    if value.startswith("/"):
        raise ValueError("must not begin with /")
    if {".", ".."} & set(value.split("/")):
        raise ValueError("must not have a part . or ..")
    return value


def parse_rename(value):
    check_placeholders(value)
    if "/" in value:
        raise ValueError("must not contain /")
    if not {"name", "stem", "count"} & set(PLACEHOLDER.findall(value)):
        raise ValueError("needs {name}, {stem} or {count}")
    return value


# For each kind of section: key -> function that turns the value into what is
# stored, raising ValueError for a wrong one.
SETTINGS_KEYS = {
    "clash": parse_choice(*CLASH_MODES),
    "ignore-case": parse_yes_no,
    "default": parse_folder,
}
RULE_KEYS = {
    "match": parse_globs,
    "action": parse_choice(*ACTIONS),
    "folder": parse_folder,
    "rename": parse_rename,
    "min-size": parse_size,
    "max-size": parse_size,
}


def read_rule_book(path):
    try:
        with open(path, encoding="utf-8", newline="\n") as file:
            text = file.read()
    except (OSError, UnicodeDecodeError) as error:
        raise FilerError(f"cannot read the rules file {path}: {error}") from error
    try:
        return parse_rule_book(text)
    except ValueError as error:
        raise FilerError(f"{path}: {error}") from error


def parse_rule_book(text):
    settings, rule_sections = parse_sections(text)
    rules = []
    for name, values in rule_sections.items():
        if "match" not in values:
            raise ValueError(f"rule {name} has no match")
        rules.append(Rule(
            name=name,
            globs=values["match"],
            action=values.get("action", "move"),
            folder=values.get("folder", ""),
            rename=values.get("rename", "{name}"),
            min_size=values.get("min-size"),
            max_size=values.get("max-size"),
        ))
    if "default" in settings:
        rules.append(Rule(name="default", globs=["*"], folder=settings["default"]))
    return RuleBook(rules=rules, clash=settings.get("clash", "number"),
                    ignore_case=settings.get("ignore-case", False))


def parse_sections(text):
    """Return the settings and, by rule name, the sections of the rules."""
    settings = None
    rule_sections = {}
    section = None
    section_keys = None
    for number, raw_line in enumerate(text.split("\n"), 1):
        line = raw_line.strip(" ")
        if not line or line[0] in "#;":
            continue
        header = SECTION_HEADER.fullmatch(line)
        if header:
            rule_name = header[1]
            section = {}
            if rule_name is None:
                if settings is not None:
                    raise ValueError(f"line {number}: second section {line}")
                settings, section_keys = section, SETTINGS_KEYS
            else:
                if rule_name in rule_sections:
                    raise ValueError(f"line {number}: second section {line}")
                rule_sections[rule_name], section_keys = section, RULE_KEYS
            continue
        key, equals, value = line.partition("=")
        key = key.strip(" ")
        if not equals or section is None or key not in section_keys:
            raise ValueError(f"line {number}: not expected here: {line}")
        if key in section:
            raise ValueError(f"line {number}: second {key} in this section")
        try:
            section[key] = section_keys[key](value.strip(" "))
        except ValueError as error:
            raise ValueError(f"line {number}: {key} {error}") from error
    return settings or {}, rule_sections


# === Names and paths ===

def split_extension(name):
    """Split a file name into {stem} and {ext}."""
    dot = name.rfind(".")
    return (name[:dot], name[dot:]) if dot > 0 else (name, "")


def fill_template(template, values):
    return PLACEHOLDER.sub(lambda match: values[match[1]], template)


def placeholder_values(path, rule, count):
    folder, name = os.path.split(path)
    stem, ext = split_extension(name)
    return {
        "name": name,
        "stem": stem,
        "ext": ext,
        "type": ext[1:].lower() or "none",
        "parent": os.path.basename(folder),
        "rule": rule.name,
        "count": f"{count:03}",
    }


def destination(target, path, rule, count):
    values = placeholder_values(path, rule, count)
    folders = [part for part in fill_template(rule.folder, values).split("/") if part]
    return "/".join([target, *folders, fill_template(rule.rename, values)])


def parent_folders(path):
    """Yield the folders on the way to path."""
    folder = os.path.dirname(path)
    while folder and folder != "/":
        yield folder
        folder = os.path.dirname(folder)


def make_parent_folders(path):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)


# === Listing the files ===

def list_files(request, ignore_case):
    """Return the paths of all files that the run deals with, in order."""
    def is_wanted(path):
        name = os.path.basename(path)
        return (not path.startswith(request.target + "/")
                and (not request.only or matches_any(request.only, name, ignore_case))
                and not matches_any(request.skip, name, ignore_case))

    listed = {}  # used as an ordered set
    for source in request.sources:
        for relative in sorted(files_below(source, request.recursive)):
            path = f"{source}/{relative}"
            if is_wanted(path):
                listed.setdefault(path)
    return list(listed)


def files_below(folder, recursive, prefix=""):
    """Yield the paths, relative to the first folder, of the files that are not hidden."""
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.startswith("."):
                continue
            if entry.is_file():
                yield prefix + entry.name
            elif recursive and entry.is_dir(follow_symlinks=False):
                yield from files_below(entry.path, recursive, f"{prefix}{entry.name}/")


# === Planning ===

FILE, FOLDER, NOTHING = "file", "folder", "nothing"


class FileTree:
    """The files on disk as they would be after changes that are not made yet."""

    def __init__(self):
        self._kinds = {}  # changed path -> FILE, FOLDER or NOTHING
        self._origins = {}  # path of a new file -> file on disk with its contents

    def kind(self, path):
        path = os.path.normpath(path)
        if path in self._kinds:
            return self._kinds[path]
        if os.path.isdir(path):
            return FOLDER
        return FILE if os.path.lexists(path) else NOTHING

    def is_blocked(self, path):
        """Tell whether no file can be at path, because of a folder or file in the way."""
        return (self.kind(path) == FOLDER
                or any(self.kind(folder) == FILE for folder in parent_folders(path)))

    def same_contents(self, path, other):
        return filecmp.cmp(self._origin(path), self._origin(other), shallow=False)

    def copy(self, path, dest):
        origin = self._origin(path)
        for folder in parent_folders(dest):
            self._kinds[os.path.normpath(folder)] = FOLDER
        dest = os.path.normpath(dest)
        self._kinds[dest] = FILE
        self._origins[dest] = origin

    def delete(self, path):
        self._kinds[os.path.normpath(path)] = NOTHING

    def _origin(self, path):
        path = os.path.normpath(path)
        return self._origins.get(path, path)


@dataclass
class Step:
    """What happens to one file: a change on disk, or kind "skip"."""
    kind: str  # move, copy, delete, duplicate or skip
    path: str
    dest: str = None
    replaces: bool = False

    @property
    def is_change(self):
        return self.kind != "skip"

    def describe(self):
        if self.kind == "delete":
            return f"delete {self.path}"
        if self.kind == "duplicate":
            return f"duplicate {self.path} = {self.dest}"
        if self.kind == "skip":
            return f"skip {self.path}: {self.dest}"
        arrow = "=>" if self.replaces else "->"
        return f"{self.kind} {self.path} {arrow} {self.dest}"


@dataclass
class Plan:
    steps: list = field(default_factory=list)
    left: int = 0
    stop_line: str = None  # set if the run ends early

    def summary(self):
        counts = Counter(step.kind for step in self.steps)
        return (f"moved {counts['move']}, copied {counts['copy']}, "
                f"deleted {counts['delete']}, duplicates {counts['duplicate']}, "
                f"skipped {counts['skip']}, left {self.left}")


def make_plan(request, book):
    tree = FileTree()
    plan = Plan()
    uses = Counter()  # rule -> files so far
    clash = request.clash or book.clash
    for path in list_files(request, book.ignore_case):
        rule = book.find(os.path.basename(path), os.path.getsize(path))
        if rule is None or rule.action == "keep":
            plan.left += 1
            continue
        uses[rule] += 1
        if rule.action == "delete":
            tree.delete(path)
            plan.steps.append(Step("delete", path))
            continue
        dest = destination(request.target, path, rule, uses[rule])
        if tree.is_blocked(dest):
            plan.stop_line = f"stop {path}: {dest}"
            break
        step = plan_transfer(tree, rule.action, path, dest, clash, request.drop_duplicates)
        if step.kind in ("move", "copy"):
            tree.copy(path, step.dest)
        if step.kind in ("move", "duplicate"):
            tree.delete(path)
        plan.steps.append(step)
    return plan


def plan_transfer(tree, action, path, dest, clash, drop_duplicates):
    """Decide how path is moved or copied to dest, which may be an existing file."""
    if tree.kind(dest) == NOTHING:
        return Step(action, path, dest)
    if drop_duplicates and action == "move" and tree.same_contents(path, dest):
        return Step("duplicate", path, dest)
    if clash == "skip":
        return Step("skip", path, dest)
    if clash == "replace":
        return Step(action, path, dest, replaces=True)
    return Step(action, path, first_free_number(tree, dest))


def first_free_number(tree, dest):
    folder, name = os.path.split(dest)
    stem, ext = split_extension(name)
    number = 1
    while True:
        candidate = f"{folder}/{stem}-{number}{ext}"
        if tree.kind(candidate) == NOTHING:
            return candidate
        number += 1


# === Journal ===

@dataclass
class JournalEntry:
    run: int
    kind: str
    path: str
    dest: str  # "-" for delete

    def format(self):
        return f"{self.run}\t{self.kind}\t{self.path}\t{self.dest}\n"


def read_journal(path):
    with open(path, encoding="utf-8", errors="surrogateescape", newline="\n") as file:
        lines = file.read().split("\n")
    entries = []
    for number, line in enumerate(lines, 1):
        if not line:
            continue
        fields = line.split("\t")
        if len(fields) != 4 or not is_whole_number(fields[0]):
            raise FilerError(f"{path}:{number}: not a line of a journal")
        entries.append(JournalEntry(int(fields[0]), *fields[1:]))
    return entries


def open_journal(path, mode):
    make_parent_folders(path)
    return open(path, mode, encoding="utf-8", errors="surrogateescape", newline="\n")


def rewrite_journal(path, entries):
    if not entries:
        os.remove(path)
        return
    with open_journal(path, "w") as file:
        file.writelines(entry.format() for entry in entries)


# === Commands ===

def sort_files(args, rules_path, journal_path, dry_run):
    request = parse_run_request(args)
    book = read_rule_book(rules_path)
    for source in request.sources:
        if not os.path.isdir(source):
            raise FilerError(f"{source} is not a folder")
    if os.path.lexists(request.target) and not os.path.isdir(request.target):
        raise FilerError(f"{request.target} is a file")

    plan = make_plan(request, book)
    if not dry_run:
        carry_out(plan, journal_path)
    if not request.quiet:
        for step in plan.steps:
            print(step.describe())
        if plan.stop_line:
            print(plan.stop_line)
    print(plan.summary())
    return EXIT_ERROR if plan.stop_line else EXIT_OK


def run_command(args, rules_path, journal_path):
    return sort_files(args, rules_path, journal_path, dry_run=False)


def plan_command(args, rules_path, journal_path):
    return sort_files(args, rules_path, journal_path, dry_run=True)


def carry_out(plan, journal_path):
    """Make the changes of a plan; each is in the journal as soon as it is made."""
    changes = [step for step in plan.steps if step.is_change]
    if not changes:
        return
    entries = read_journal(journal_path) if os.path.exists(journal_path) else []
    run = entries[-1].run + 1 if entries else 1
    with open_journal(journal_path, "a") as journal:
        for step in changes:
            make_change(step)
            journal.write(JournalEntry(run, step.kind, step.path, step.dest or "-").format())


def make_change(step):
    if step.kind in ("delete", "duplicate"):
        os.remove(step.path)
        return
    make_parent_folders(step.dest)
    if step.kind == "move":
        shutil.move(step.path, step.dest)
    else:
        shutil.copy2(step.path, step.dest)


def undo_command(args, rules_path, journal_path):
    steps = parse_undo_steps(args)
    if not os.path.isfile(journal_path):
        raise FilerError(f"there is no journal {journal_path}")
    entries = read_journal(journal_path)
    runs = list(dict.fromkeys(entry.run for entry in entries))
    undone_runs = set(runs if steps is None else runs[-steps:])

    outcomes = Counter()
    for entry in reversed(entries):
        if entry.run in undone_runs:
            outcome, line = undo_change(entry)
            outcomes[outcome] += 1
            print(line)
    rewrite_journal(journal_path, [entry for entry in entries if entry.run not in undone_runs])
    print(f"runs {len(undone_runs)}, undone {outcomes['undone']}, "
          f"lost {outcomes['lost']}, failed {outcomes['failed']}")
    return EXIT_ERROR if outcomes["failed"] else EXIT_OK


def undo_change(entry):
    """Take back one change; return the outcome (undone, lost or failed) and its line."""
    if entry.kind == "delete":
        return "lost", f"lost {entry.path}"
    failed = "failed", f"failed {entry.path}"
    if not os.path.isfile(entry.dest):
        return failed
    if entry.kind == "copy":
        os.remove(entry.dest)
        return "undone", f"removed {entry.dest}"
    if os.path.lexists(entry.path) or FileTree().is_blocked(entry.path):
        return failed
    make_parent_folders(entry.path)
    if entry.kind == "move":
        shutil.move(entry.dest, entry.path)
    else:
        shutil.copy2(entry.dest, entry.path)
    return "undone", f"restored {entry.path}"


COMMANDS = {
    "run": run_command,
    "plan": plan_command,
    "undo": undo_command,
}


def dispatch(args):
    reader = OptionReader(GLOBAL_OPTIONS)
    index = 0
    while index < len(args) and args[index].startswith("-"):
        index = reader.read(args, index)
    if index == len(args):
        raise UsageError("no command given")
    command = COMMANDS.get(args[index])
    if command is None:
        raise UsageError(f"unknown command {args[index]}")
    return command(args[index + 1:],
                   reader.values["--rules"] or DEFAULT_RULES,
                   reader.values["--journal"] or DEFAULT_JOURNAL)


def main(args):
    # File names may be any bytes, and numbers may have any length.
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    sys.set_int_max_str_digits(0)
    try:
        return dispatch(args)
    except UsageError as error:
        print(f"filer: {error}", file=sys.stderr)
        return EXIT_USAGE
    except (FilerError, OSError) as error:
        print(f"filer: {error}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
