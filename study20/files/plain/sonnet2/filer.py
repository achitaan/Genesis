#!/usr/bin/env python3
"""filer - sort files into folders by rules, with a journal and undo."""
import os
import re
import shutil
import sys
from dataclasses import dataclass, field

PLACEHOLDER = re.compile(r"\{(name|stem|ext|type|parent|rule|count)\}")
SECTION = re.compile(r"\[(?:(settings)|rule ([A-Za-z0-9_-]+))\]")
ACTIONS = ("move", "copy", "delete", "keep")
CLASH_MODES = ("number", "skip", "replace")
SUMMARY_KEYS = ("moved", "copied", "deleted", "duplicates", "skipped", "left")


class UsageError(Exception):
    pass


class FilerError(Exception):
    """An error that ends the program with status 1 before anything is changed."""


@dataclass
class Rule:
    name: str
    patterns: list = field(default_factory=list)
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


# ----------------------------------------------------------------- command line

def parse_args(argv):
    options = {"rules": "filer.ini", "journal": "filer.log", "sources": [],
               "only": [], "skip": []}
    args = iter(argv)

    def value_of(option):
        value = next(args, None)
        if value is None or value.startswith("-"):
            raise UsageError(f"missing value for {option}")
        return value

    for arg in args:
        if arg in ("--rules", "--journal"):
            options[arg[2:]] = value_of(arg)
        elif arg in ("run", "plan", "undo"):
            command = options["command"] = arg
            break
        else:
            raise UsageError(f"unknown command or option {arg}")
    else:
        raise UsageError("no command")

    if command == "undo":
        for arg in args:
            if arg == "--all":
                options["all"] = True
            elif arg == "--steps":
                value = value_of(arg)
                if not re.fullmatch(r"[0-9]+", value) or int(value) < 1:
                    raise UsageError("--steps needs a whole number of at least 1")
                options["steps"] = int(value)
            else:
                raise UsageError(f"unexpected argument {arg}")
        if "all" in options and "steps" in options:
            raise UsageError("--steps cannot be used with --all")
        return options

    closed = False
    for arg in args:
        if not arg.startswith("-"):
            if closed:
                raise UsageError("the SOURCEs must stand together")
            options["sources"].append(arg)
            continue
        closed = bool(options["sources"])
        if arg in ("--recursive", "--drop-duplicates", "--quiet"):
            options[arg[2:]] = True
        elif arg in ("--only", "--skip"):
            options[arg[2:]].append(value_of(arg))
        elif arg == "--into":
            options["into"] = value_of(arg)
        elif arg == "--on-clash":
            mode = value_of(arg)
            if mode not in CLASH_MODES:
                raise UsageError(f"unknown mode {mode}")
            options["on-clash"] = mode
        else:
            raise UsageError(f"unknown option {arg}")
    if not options["sources"]:
        raise UsageError("no SOURCE given")
    if "into" not in options:
        raise UsageError("--into is required")
    return options


# ------------------------------------------------------------------- rules file

def check_braces(text):
    rest = PLACEHOLDER.sub("", text)
    if "{" in rest or "}" in rest:
        raise ValueError("brace outside a placeholder")


def folder_value(value):
    check_braces(value)
    if value.startswith("/") or any(p in (".", "..") for p in value.split("/")):
        raise ValueError(f"wrong folder {value}")
    return value


def rename_value(value):
    check_braces(value)
    if "/" in value or not any(p in value for p in ("{name}", "{stem}", "{count}")):
        raise ValueError(f"wrong name {value}")
    return value


def match_value(value):
    patterns = [p.strip(" ") for p in value.split(",")]
    if not all(patterns):
        raise ValueError("empty pattern")
    return patterns


def choice_value(choices):
    def convert(value):
        if value not in choices:
            raise ValueError(f"{value!r} is not one of {', '.join(choices)}")
        return value
    return convert


def size_value(value):
    if not re.fullmatch(r"[0-9]+", value):
        raise ValueError(f"not a number: {value}")
    return int(value)


SETTING_KEYS = {
    "clash": choice_value(CLASH_MODES),
    "ignore-case": choice_value(("yes", "no")),
    "default": folder_value,
}
# key -> (attribute of Rule, converter)
RULE_KEYS = {
    "match": ("patterns", match_value),
    "action": ("action", choice_value(ACTIONS)),
    "folder": ("folder", folder_value),
    "rename": ("rename", rename_value),
    "min-size": ("min_size", size_value),
    "max-size": ("max_size", size_value),
}


def read_sections(path):
    """Return a dict from section (None for settings, else rule name) to keys."""
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as f:
            lines = f.read().split("\n")
    except OSError as e:
        raise FilerError(f"cannot read {path}: {e.strerror}")
    sections = {}
    current = None
    for number, line in enumerate(lines, 1):
        line = line.strip(" ")
        where = f"{path}:{number}"
        if not line or line.startswith(("#", ";")):
            continue
        header = SECTION.fullmatch(line)
        if header:
            name = header.group(2)
            if name in sections:
                raise FilerError(f"{where}: section given twice")
            current = sections[name] = {}
            continue
        key, equals, value = line.partition("=")
        if not equals or current is None:
            raise FilerError(f"{where}: wrong line")
        key = key.strip(" ")
        if key in current:
            raise FilerError(f"{where}: {key} given twice")
        current[key] = (value.strip(" "), where)
    return sections


def load_rules(path):
    def convert(converter, value, where):
        try:
            return converter(value)
        except ValueError as e:
            raise FilerError(f"{where}: {e}")

    sections = read_sections(path)
    rules = Rules(rules=[])
    default = None
    for name, keys in sections.items():
        if name is None:
            for key, (value, where) in keys.items():
                if key not in SETTING_KEYS:
                    raise FilerError(f"{where}: unknown key {key}")
                value = convert(SETTING_KEYS[key], value, where)
                if key == "clash":
                    rules.clash = value
                elif key == "ignore-case":
                    rules.ignore_case = value == "yes"
                else:
                    default = Rule("default", ["*"], folder=value)
            continue
        rule = Rule(name)
        for key, (value, where) in keys.items():
            if key not in RULE_KEYS:
                raise FilerError(f"{where}: unknown key {key}")
            attribute, converter = RULE_KEYS[key]
            setattr(rule, attribute, convert(converter, value, where))
        if not rule.patterns:
            raise FilerError(f"{path}: rule {name} has no match")
        rules.rules.append(rule)
    if default:
        rules.rules.append(default)
    return rules


# ------------------------------------------------------------------ file system

class Disk:
    """The changes that a run makes, carried out on the real files."""

    def is_file(self, path):
        return os.path.isfile(path)

    def is_dir(self, path):
        return os.path.isdir(path)

    def exists(self, path):
        return os.path.lexists(path)

    def real_path(self, path):
        """Where the contents of this file can be read now."""
        return path

    def size(self, path):
        return os.path.getsize(self.real_path(path))

    def same_contents(self, first, second):
        first, second = self.real_path(first), self.real_path(second)
        if os.path.getsize(first) != os.path.getsize(second):
            return False
        with open(first, "rb") as a, open(second, "rb") as b:
            while True:
                chunk = a.read(65536)
                if chunk != b.read(65536):
                    return False
                if not chunk:
                    return True

    def blocked(self, path):
        """True if path is a folder or a folder on the way to it is a file."""
        if self.is_dir(path):
            return True
        parent = os.path.dirname(path)
        while parent:
            if self.is_file(parent):
                return True
            parent = os.path.dirname(parent)
        return False

    def make_parent(self, path):
        if os.path.dirname(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)

    def move(self, source, target):
        self.make_parent(target)
        shutil.move(source, target)

    def copy(self, source, target):
        self.make_parent(target)
        if os.path.lexists(target):
            os.remove(target)
        shutil.copy2(source, target)

    def delete(self, path):
        os.remove(path)


class DryDisk(Disk):
    """Remembers the changes instead of making them, for plan."""

    def __init__(self):
        self.files = {}         # path -> real file with its contents, None if gone
        self.folders = set()    # folders that would have been made

    def key(self, path):
        return os.path.abspath(path)

    def is_file(self, path):
        key = self.key(path)
        if key in self.files:
            return self.files[key] is not None
        return os.path.isfile(path)

    def is_dir(self, path):
        return self.key(path) in self.folders or os.path.isdir(path)

    def exists(self, path):
        key = self.key(path)
        if key in self.files:
            return self.files[key] is not None
        return key in self.folders or os.path.lexists(path)

    def real_path(self, path):
        return self.files.get(self.key(path)) or path

    def make_parent(self, path):
        parent = os.path.dirname(self.key(path))
        while parent != os.path.dirname(parent):
            self.folders.add(parent)
            parent = os.path.dirname(parent)

    def move(self, source, target):
        self.copy(source, target)
        self.delete(source)

    def copy(self, source, target):
        self.make_parent(target)
        self.files[self.key(target)] = self.real_path(source)

    def delete(self, path):
        self.files[self.key(path)] = None


# ---------------------------------------------------------------------- journal

def read_journal(path):
    """The entries as lists [run, kind, PATH, DEST]."""
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
        return [line.split("\t") for line in f.read().split("\n") if line]


def write_journal(path, entries, mode):
    if os.path.dirname(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode, encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.writelines("\t".join(entry) + "\n" for entry in entries)


def check_journal_writable(path):
    if os.path.isdir(path):
        raise FilerError(f"{path} is a folder")
    parent = os.path.dirname(path)
    while parent and not os.path.exists(parent):
        parent = os.path.dirname(parent)
    if parent and not os.path.isdir(parent):
        raise FilerError(f"{parent} is a file")


# -------------------------------------------------------------------------- run

def glob_regex(pattern, ignore_case):
    parts = {"*": ".*", "?": "."}
    regex = "".join(parts.get(c) or re.escape(c) for c in pattern)
    flags = re.DOTALL | (re.IGNORECASE if ignore_case else 0)
    return re.compile(regex, flags)


def matches_any(name, patterns, ignore_case):
    return any(glob_regex(p, ignore_case).fullmatch(name) for p in patterns)


def files_below(folder, recursive):
    """The paths below folder, hidden ones left out, in ASCII order."""
    def fail(error):
        raise error

    found = []
    for directory, subfolders, names in os.walk(folder, onerror=fail):
        subfolders[:] = [s for s in subfolders if recursive and not s.startswith(".")]
        prefix = os.path.relpath(directory, folder)
        prefix = "" if prefix == "." else prefix + "/"
        found += [prefix + n for n in names
                  if not n.startswith(".")
                  and os.path.isfile(os.path.join(directory, n))]
    return sorted(found)


def list_files(options, ignore_case):
    target = os.path.abspath(options["into"])
    listed = []
    seen = set()
    for source in options["sources"]:
        for relative in files_below(source, options.get("recursive", False)):
            path = f"{source}/{relative}"
            key = os.path.abspath(path)
            name = os.path.basename(path)
            if key in seen or key.startswith(os.path.join(target, "")):
                continue
            if options["only"] and not matches_any(name, options["only"], ignore_case):
                continue
            if matches_any(name, options["skip"], ignore_case):
                continue
            seen.add(key)
            listed.append(path)
    return listed


def split_name(name):
    """Return (stem, ext)."""
    dot = name.rfind(".")
    return (name[:dot], name[dot:]) if dot > 0 else (name, "")


def fill(template, values):
    return PLACEHOLDER.sub(lambda match: values[match.group(1)], template)


def target_of(path, rule, count, into):
    name = os.path.basename(path)
    stem, ext = split_name(name)
    values = {
        "name": name,
        "stem": stem,
        "ext": ext,
        "type": ext[1:].lower() or "none",
        "parent": os.path.basename(os.path.dirname(path)),
        "rule": rule.name,
        "count": f"{count:03d}",
    }
    folder = [part for part in fill(rule.folder, values).split("/") if part]
    return "/".join([into, *folder, fill(rule.rename, values)])


def numbered(dest, disk):
    folder, name = os.path.split(dest)
    stem, ext = split_name(name)
    number = 1
    while True:
        candidate = f"{folder}/{stem}-{number}{ext}"
        if not disk.exists(candidate):
            return candidate
        number += 1


class Run:
    def __init__(self, options, rules, disk, record):
        self.into = options["into"]
        self.quiet = options.get("quiet", False)
        self.drop_duplicates = options.get("drop-duplicates", False)
        self.clash = options.get("on-clash", rules.clash)
        self.rules = rules
        self.disk = disk
        self.record = record        # called with (kind, path, dest) after a change
        self.totals = dict.fromkeys(SUMMARY_KEYS, 0)
        self.counts = {}            # position of a rule -> files it was used for

    def say(self, line):
        if not self.quiet:
            print(line)

    def find_rule(self, path):
        name = os.path.basename(path)
        for index, rule in enumerate(self.rules.rules):
            if not matches_any(name, rule.patterns, self.rules.ignore_case):
                continue
            if rule.min_size is not None and self.disk.size(path) < rule.min_size:
                continue
            if rule.max_size is not None and self.disk.size(path) > rule.max_size:
                continue
            return index, rule
        return None, None

    def handle(self, path):
        """Deal with one file; False if the run has to stop here."""
        index, rule = self.find_rule(path)
        if rule is None:
            self.totals["left"] += 1
            return True
        count = self.counts[index] = self.counts.get(index, 0) + 1
        if rule.action == "keep":
            self.totals["left"] += 1
        elif rule.action == "delete":
            self.say(f"delete {path}")
            self.disk.delete(path)
            self.record("delete", path, "-")
            self.totals["deleted"] += 1
        else:
            return self.transfer(path, rule.action,
                                 target_of(path, rule, count, self.into))
        return True

    def transfer(self, path, action, dest):
        disk = self.disk
        if disk.blocked(dest):
            self.say(f"stop {path}: {dest}")
            print(f"filer: cannot use {dest}", file=sys.stderr)
            return False
        arrow = "->"
        if disk.exists(dest):
            if (self.drop_duplicates and action == "move" and disk.is_file(dest)
                    and disk.same_contents(path, dest)):
                self.say(f"duplicate {path} = {dest}")
                disk.delete(path)
                self.record("duplicate", path, dest)
                self.totals["duplicates"] += 1
                return True
            if self.clash == "skip":
                self.say(f"skip {path}: {dest}")
                self.totals["skipped"] += 1
                return True
            if self.clash == "number":
                dest = numbered(dest, disk)
            else:
                arrow = "=>"
        self.say(f"{action} {path} {arrow} {dest}")
        if action == "move":
            disk.move(path, dest)
            self.totals["moved"] += 1
        else:
            disk.copy(path, dest)
            self.totals["copied"] += 1
        self.record(action, path, dest)
        return True


def cmd_run(options):
    rules = load_rules(options["rules"])
    for source in options["sources"]:
        if not os.path.isdir(source):
            raise FilerError(f"{source} is not a folder")
    if os.path.isfile(options["into"]):
        raise FilerError(f"{options['into']} is a file")
    files = list_files(options, rules.ignore_case)

    if options["command"] == "plan":
        run = Run(options, rules, DryDisk(), lambda *change: None)
    else:
        journal = options["journal"]
        check_journal_writable(journal)
        entries = read_journal(journal) if os.path.exists(journal) else []
        number = str(int(entries[-1][0]) + 1) if entries else "1"

        def record(*change):
            write_journal(journal, [[number, *change]], "a")

        run = Run(options, rules, Disk(), record)

    completed = all(run.handle(path) for path in files)
    print(", ".join(f"{key} {value}" for key, value in run.totals.items()))
    return 0 if completed else 1


# ------------------------------------------------------------------------- undo

def undo_change(disk, kind, path, dest):
    """Take back one change; return (word for the output, path to print)."""
    if kind == "delete":
        return "lost", path
    if kind == "copy":
        if not disk.is_file(dest):
            return "failed", path
        disk.delete(dest)
        return "removed", dest
    if not disk.is_file(dest) or disk.exists(path) or disk.blocked(path):
        return "failed", path
    if kind == "move":
        disk.move(dest, path)
    else:
        disk.copy(dest, path)
    return "restored", path


def cmd_undo(options):
    journal = options["journal"]
    if not os.path.isfile(journal):
        raise FilerError(f"there is no journal {journal}")
    entries = read_journal(journal)
    runs = list(dict.fromkeys(entry[0] for entry in entries))
    if not options.get("all"):
        runs = runs[-options.get("steps", 1):]
    selected = set(runs)

    disk = Disk()
    totals = {"undone": 0, "lost": 0, "failed": 0}
    for entry in reversed(entries):
        number, kind, path, dest = entry
        if number not in selected:
            continue
        try:
            word, shown = undo_change(disk, kind, path, dest)
        except OSError as e:
            print(f"filer: {e}", file=sys.stderr)
            word, shown = "failed", path
        print(f"{word} {shown}")
        totals[word if word in totals else "undone"] += 1

    remaining = [entry for entry in entries if entry[0] not in selected]
    if remaining:
        write_journal(journal, remaining, "w")
    else:
        os.remove(journal)
    print(f"runs {len(runs)}, " + ", ".join(f"{k} {v}" for k, v in totals.items()))
    return 1 if totals["failed"] else 0


def main(argv):
    try:
        options = parse_args(argv)
        if options["command"] == "undo":
            return cmd_undo(options)
        return cmd_run(options)
    except UsageError as e:
        print(f"filer: {e}", file=sys.stderr)
        return 2
    except (FilerError, OSError) as e:
        print(f"filer: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="surrogateescape")
    sys.exit(main(sys.argv[1:]))
