#!/usr/bin/env python3
"""filer - sort files into folders by rules, with a journal and undo."""

import os
import sys

DEFAULT_RULES_FILE = "filer.ini"
DEFAULT_JOURNAL_FILE = "filer.log"

CLASH_MODES = ("number", "skip", "replace")
ACTIONS = ("move", "copy", "delete", "keep")
PLACEHOLDERS = ("name", "stem", "ext", "type", "parent", "rule", "count")
RULE_KEYS = ("match", "action", "folder", "rename", "min-size", "max-size")
SETTING_KEYS = ("clash", "ignore-case", "default")
DIGITS = "0123456789"


class UsageError(Exception):
    """The command line is wrong (exit status 2)."""


class FilerError(Exception):
    """Something else is wrong before anything was changed (exit status 1)."""


# ---------------------------------------------------------------------------
# Command line

class Options:
    def __init__(self):
        self.rules_file = DEFAULT_RULES_FILE
        self.journal_file = DEFAULT_JOURNAL_FILE
        self.command = ""
        self.sources = []
        self.target = None
        self.recursive = False
        self.only = []
        self.skip = []
        self.on_clash = None
        self.drop_duplicates = False
        self.quiet = False
        self.steps = None
        self.undo_all = False


def option_value(args, index):
    """Return the value of the option at args[index]."""
    if index + 1 >= len(args) or args[index + 1].startswith("-"):
        raise UsageError("missing value for " + args[index])
    return args[index + 1]


def is_number(text):
    return text != "" and all(char in DIGITS for char in text)


def parse_command_line(args):
    options = Options()
    index = 0
    while index < len(args) and args[index].startswith("-"):
        name = args[index]
        if name == "--rules":
            options.rules_file = option_value(args, index)
        elif name == "--journal":
            options.journal_file = option_value(args, index)
        else:
            raise UsageError("unknown option " + name)
        index += 2
    if index >= len(args):
        raise UsageError("no command")
    options.command = args[index]
    rest = args[index + 1:]
    if options.command in ("run", "plan"):
        parse_run_arguments(rest, options)
    elif options.command == "undo":
        parse_undo_arguments(rest, options)
    else:
        raise UsageError("unknown command " + options.command)
    return options


def parse_run_arguments(args, options):
    index = 0
    while index < len(args):
        name = args[index]
        width = 2
        if name == "--into":
            options.target = option_value(args, index)
        elif name == "--only":
            options.only.append(option_value(args, index))
        elif name == "--skip":
            options.skip.append(option_value(args, index))
        elif name == "--on-clash":
            options.on_clash = option_value(args, index)
            if options.on_clash not in CLASH_MODES:
                raise UsageError("unknown mode " + options.on_clash)
        else:
            width = 1
            if name == "--recursive":
                options.recursive = True
            elif name == "--drop-duplicates":
                options.drop_duplicates = True
            elif name == "--quiet":
                options.quiet = True
            elif name.startswith("-"):
                raise UsageError("unknown option " + name)
            else:
                options.sources.append(name)
        index += width
    if not options.sources:
        raise UsageError("no SOURCE")
    if options.target is None:
        raise UsageError("--into is required")


def parse_undo_arguments(args, options):
    index = 0
    while index < len(args):
        name = args[index]
        if name == "--all":
            options.undo_all = True
            index += 1
        elif name == "--steps":
            value = option_value(args, index)
            if not is_number(value) or int(value) < 1:
                raise UsageError("N must be a whole number of at least 1")
            options.steps = int(value)
            index += 2
        else:
            raise UsageError("unexpected argument " + name)
    if options.undo_all and options.steps is not None:
        raise UsageError("--steps and --all exclude each other")


# ---------------------------------------------------------------------------
# Names, patterns and templates

def glob_matches(pattern, name):
    """Match a whole name; only "*" and "?" are special."""
    p = 0
    n = 0
    star = -1
    resume = 0
    while n < len(name):
        if p < len(pattern) and pattern[p] == "*":
            star = p
            resume = n
            p += 1
        elif p < len(pattern) and (pattern[p] == "?" or pattern[p] == name[n]):
            p += 1
            n += 1
        elif star >= 0:
            resume += 1
            n = resume
            p = star + 1
        else:
            return False
    while p < len(pattern) and pattern[p] == "*":
        p += 1
    return p == len(pattern)


def matches_any(patterns, name, ignore_case):
    if ignore_case:
        name = name.lower()
    for pattern in patterns:
        if ignore_case:
            pattern = pattern.lower()
        if glob_matches(pattern, name):
            return True
    return False


def split_extension(name):
    """Split a name into stem and extension (which keeps its ".")."""
    dot = name.rfind(".")
    if dot <= 0:
        return name, ""
    return name[:dot], name[dot:]


def parse_template(text):
    """Split a FOLDER or TEXT into (is_placeholder, text) pieces."""
    pieces = []
    literal = ""
    index = 0
    while index < len(text):
        char = text[index]
        if char == "{":
            end = text.find("}", index)
            key = text[index + 1:end]
            if end < 0 or key not in PLACEHOLDERS:
                raise FilerError("bad placeholder in " + text)
            pieces.append((False, literal))
            pieces.append((True, key))
            literal = ""
            index = end + 1
        elif char == "}":
            raise FilerError("bad placeholder in " + text)
        else:
            literal += char
            index += 1
    pieces.append((False, literal))
    return pieces


def fill_template(pieces, values):
    result = ""
    for is_placeholder, text in pieces:
        if is_placeholder:
            result += values[text]
        else:
            result += text
    return result


def placeholder_values(path, rule_name, count):
    parts = path.split("/")
    name = parts[-1]
    stem, ext = split_extension(name)
    return {
        "name": name,
        "stem": stem,
        "ext": ext,
        "type": ext[1:].lower() or "none",
        "parent": parts[-2],
        "rule": rule_name,
        "count": str(count).zfill(3),
    }


# ---------------------------------------------------------------------------
# Rules file

class Rule:
    def __init__(self, name):
        self.name = name
        self.patterns = []
        self.action = "move"
        self.folder = parse_template("")
        self.rename = parse_template("{name}")
        self.min_size = None
        self.max_size = None
        self.count = 0

    def fits(self, name, size, ignore_case):
        if self.min_size is not None and size < self.min_size:
            return False
        if self.max_size is not None and size > self.max_size:
            return False
        return matches_any(self.patterns, name, ignore_case)


class Config:
    def __init__(self):
        self.clash = "number"
        self.ignore_case = False
        self.rules = []


def read_sections(path):
    """Return the sections of the rules file as {header: {key: value}}."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
    except (OSError, UnicodeError):
        raise FilerError("cannot read rules file " + path)
    sections = {}
    current = None
    number = 0
    for raw_line in text.split("\n"):
        number += 1
        line = raw_line.strip()
        where = path + ", line " + str(number) + ": "
        if line == "" or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            header = line[1:-1]
            if header != "settings" and not is_rule_header(header):
                raise FilerError(where + "unknown section")
            if header in sections:
                raise FilerError(where + "section given twice")
            current = {}
            sections[header] = current
        elif "=" in line:
            if current is None:
                raise FilerError(where + "value before the first section")
            key, value = line.split("=", 1)
            key = key.strip()
            if key in current:
                raise FilerError(where + "key given twice")
            current[key] = value.strip()
        else:
            raise FilerError(where + "not understood")
    return sections


def is_rule_header(header):
    if not header.startswith("rule "):
        return False
    name = header[5:]
    return name != "" and all(c.isalnum() or c in "-_" for c in name)


def parse_folder(text):
    if text.startswith("/"):
        raise FilerError("folder must not begin with /: " + text)
    parts = text.split("/")
    if "." in parts or ".." in parts:
        raise FilerError("folder must not have . or .. parts: " + text)
    return parse_template(text)


def parse_rename(text):
    if "/" in text:
        raise FilerError("rename must not contain /: " + text)
    pieces = parse_template(text)
    for is_placeholder, key in pieces:
        if is_placeholder and key in ("name", "stem", "count"):
            return pieces
    raise FilerError("rename needs {name}, {stem} or {count}: " + text)


def parse_size(text):
    if not is_number(text):
        raise FilerError("not a size: " + text)
    return int(text)


def build_rule(name, entries):
    rule = Rule(name)
    for key in entries:
        value = entries[key]
        if key not in RULE_KEYS:
            raise FilerError("unknown key in rule " + name + ": " + key)
        if key == "match":
            rule.patterns = [part.strip() for part in value.split(",")]
            if "" in rule.patterns:
                raise FilerError("empty pattern in rule " + name)
        elif key == "action":
            if value not in ACTIONS:
                raise FilerError("unknown action: " + value)
            rule.action = value
        elif key == "folder":
            rule.folder = parse_folder(value)
        elif key == "rename":
            rule.rename = parse_rename(value)
        elif key == "min-size":
            rule.min_size = parse_size(value)
        else:
            rule.max_size = parse_size(value)
    if not rule.patterns:
        raise FilerError("rule without match: " + name)
    return rule


def load_config(path):
    sections = read_sections(path)
    config = Config()
    default_rule = None
    for header in sections:
        entries = sections[header]
        if header != "settings":
            config.rules.append(build_rule(header[5:], entries))
            continue
        for key in entries:
            value = entries[key]
            if key not in SETTING_KEYS:
                raise FilerError("unknown setting: " + key)
            if key == "clash":
                if value not in CLASH_MODES:
                    raise FilerError("unknown clash mode: " + value)
                config.clash = value
            elif key == "ignore-case":
                if value not in ("yes", "no"):
                    raise FilerError("ignore-case must be yes or no")
                config.ignore_case = value == "yes"
            else:
                default_rule = Rule("default")
                default_rule.patterns = ["*"]
                default_rule.folder = parse_folder(value)
    if default_rule is not None:
        config.rules.append(default_rule)
    return config


# ---------------------------------------------------------------------------
# File system access

def parent_folders(path):
    """All folders on the way to path, outermost first."""
    parts = path.split("/")
    return ["/".join(parts[:end]) for end in range(1, len(parts))]


def make_parents(path):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def copy_contents(source, dest):
    data = read_bytes(source)
    with open(dest, "wb") as handle:
        handle.write(data)


def move_file(source, dest):
    """Move a file, replacing dest if it exists."""
    os.replace(source, dest)


class Disk:
    """The real file system."""

    def is_file(self, path):
        return os.path.isfile(path)

    def is_folder(self, path):
        return os.path.isdir(path)

    def location(self, path):
        """Where the contents of the file path can be read."""
        return path

    def move(self, source, dest):
        make_parents(dest)
        move_file(source, dest)

    def copy(self, source, dest):
        make_parents(dest)
        copy_contents(source, dest)

    def delete(self, path):
        os.remove(path)


class Preview(Disk):
    """Behaves like Disk after changes, but only remembers them."""

    def __init__(self):
        # path -> where its contents are now, or "" if the file is gone
        self.changed = {}
        self.new_folders = set()

    def is_file(self, path):
        if path in self.changed:
            return self.changed[path] != ""
        return os.path.isfile(path)

    def is_folder(self, path):
        return path in self.new_folders or os.path.isdir(path)

    def location(self, path):
        return self.changed.get(path, path)

    def move(self, source, dest):
        self.copy(source, dest)
        self.delete(source)

    def copy(self, source, dest):
        self.new_folders.update(parent_folders(dest))
        self.changed[dest] = self.location(source)

    def delete(self, path):
        self.changed[path] = ""


# ---------------------------------------------------------------------------
# Journal

class Entry:
    def __init__(self, run, kind, path, dest):
        self.run = run
        self.kind = kind
        self.path = path
        self.dest = dest

    def line(self):
        fields = [str(self.run), self.kind, self.path, self.dest]
        return "\t".join(fields) + "\n"


def read_journal(path):
    entries = []
    try:
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
    except (OSError, UnicodeError):
        raise FilerError("cannot read journal " + path)
    for line in text.split("\n"):
        if line == "":
            continue
        fields = line.split("\t")
        if len(fields) != 4 or not is_number(fields[0]):
            raise FilerError("damaged journal " + path)
        entries.append(Entry(int(fields[0]), fields[1], fields[2], fields[3]))
    return entries


def next_run_number(path):
    if not os.path.exists(path):
        return 1
    entries = read_journal(path)
    if not entries:
        return 1
    return entries[-1].run + 1


# ---------------------------------------------------------------------------
# run and plan

def files_below(folder, recursive):
    """Paths, relative to folder, of the files that are not hidden."""
    found = []
    pending = [""]
    while pending:
        prefix = pending.pop()
        directory = folder + "/" + prefix if prefix else folder
        for name in os.listdir(directory):
            if name.startswith("."):
                continue
            full = folder + "/" + prefix + name
            if os.path.isfile(full):
                found.append(prefix + name)
            elif recursive and os.path.isdir(full):
                pending.append(prefix + name + "/")
    return sorted(found)


def list_files(options, ignore_case):
    listed = []
    seen = set()
    for source in options.sources:
        for relative in files_below(source, options.recursive):
            path = source + "/" + relative
            name = relative.split("/")[-1]
            if path.startswith(options.target + "/") or path in seen:
                continue
            if options.only and not matches_any(options.only, name, ignore_case):
                continue
            if matches_any(options.skip, name, ignore_case):
                continue
            seen.add(path)
            listed.append(path)
    return listed


class Run:
    """One run (or plan) over the listed files."""

    def __init__(self, config, options):
        self.config = config
        self.options = options
        self.planning = options.command == "plan"
        self.files = Preview() if self.planning else Disk()
        self.clash = options.on_clash or config.clash
        self.moved = 0
        self.copied = 0
        self.deleted = 0
        self.duplicates = 0
        self.skipped = 0
        self.left = 0
        self.number = next_run_number(options.journal_file)

    def report(self, line):
        if not self.options.quiet:
            print(line)

    def record(self, kind, path, dest):
        if self.planning:
            return
        journal = self.options.journal_file
        make_parents(journal)
        with open(journal, "a", encoding="utf-8") as handle:
            handle.write(Entry(self.number, kind, path, dest).line())

    def find_rule(self, path):
        name = path.split("/")[-1]
        size = os.path.getsize(self.files.location(path))
        for rule in self.config.rules:
            if rule.fits(name, size, self.config.ignore_case):
                return rule
        return None

    def destination(self, rule, path):
        values = placeholder_values(path, rule.name, rule.count)
        folder = fill_template(rule.folder, values)
        parts = [self.options.target]
        parts.extend([part for part in folder.split("/") if part])
        parts.append(fill_template(rule.rename, values))
        return "/".join(parts)

    def blocked(self, dest):
        if self.files.is_folder(dest):
            return True
        return any(self.files.is_file(part) for part in parent_folders(dest))

    def numbered(self, dest):
        """The first free name "stem-N.ext" next to dest."""
        folder, name = dest.rsplit("/", 1)
        stem, ext = split_extension(name)
        number = 1
        while True:
            candidate = folder + "/" + stem + "-" + str(number) + ext
            if not (self.files.is_file(candidate) or
                    self.files.is_folder(candidate)):
                return candidate
            number += 1

    def same_contents(self, first, second):
        first = self.files.location(first)
        second = self.files.location(second)
        if os.path.getsize(first) != os.path.getsize(second):
            return False
        return read_bytes(first) == read_bytes(second)

    def handle_file(self, path):
        """Deal with one file; return False if the run has to stop."""
        rule = self.find_rule(path)
        if rule is None:
            self.left += 1
            return True
        rule.count += 1
        if rule.action == "keep":
            self.left += 1
        elif rule.action == "delete":
            self.report("delete " + path)
            self.files.delete(path)
            self.record("delete", path, "-")
            self.deleted += 1
        else:
            return self.transfer(rule.action, path, self.destination(rule, path))
        return True

    def transfer(self, action, path, dest):
        """Move or copy path to dest, resolving a clash."""
        if self.blocked(dest):
            self.report("stop " + path + ": " + dest)
            return False
        arrow = " -> "
        if self.files.is_file(dest):
            if (self.options.drop_duplicates and action == "move"
                    and self.same_contents(path, dest)):
                self.report("duplicate " + path + " = " + dest)
                self.files.delete(path)
                self.record("duplicate", path, dest)
                self.duplicates += 1
                return True
            if self.clash == "skip":
                self.report("skip " + path + ": " + dest)
                self.skipped += 1
                return True
            if self.clash == "number":
                dest = self.numbered(dest)
            else:
                arrow = " => "
        self.report(action + " " + path + arrow + dest)
        if action == "move":
            self.files.move(path, dest)
            self.moved += 1
        else:
            self.files.copy(path, dest)
            self.copied += 1
        self.record(action, path, dest)
        return True

    def summary(self):
        return ("moved " + str(self.moved) +
                ", copied " + str(self.copied) +
                ", deleted " + str(self.deleted) +
                ", duplicates " + str(self.duplicates) +
                ", skipped " + str(self.skipped) +
                ", left " + str(self.left))


def command_run(options):
    config = load_config(options.rules_file)
    for source in options.sources:
        if not os.path.isdir(source):
            raise FilerError("not a folder: " + source)
    if os.path.isfile(options.target):
        raise FilerError("target is a file: " + options.target)
    paths = list_files(options, config.ignore_case)
    run = Run(config, options)
    status = 0
    for path in paths:
        if not run.handle_file(path):
            status = 1
            break
    print(run.summary())
    return status


# ---------------------------------------------------------------------------
# undo

def can_restore(entry):
    if not os.path.isfile(entry.dest) or os.path.exists(entry.path):
        return False
    return not any(os.path.isfile(part) for part in parent_folders(entry.path))


def undo_entry(entry):
    """Take back one change; return "lost", "failed" or "undone"."""
    if entry.kind == "delete":
        print("lost " + entry.path)
        return "lost"
    if entry.kind == "copy":
        if os.path.isfile(entry.dest):
            os.remove(entry.dest)
            print("removed " + entry.dest)
            return "undone"
    elif can_restore(entry):
        make_parents(entry.path)
        if entry.kind == "move":
            move_file(entry.dest, entry.path)
        else:
            copy_contents(entry.dest, entry.path)
        print("restored " + entry.path)
        return "undone"
    print("failed " + entry.path)
    return "failed"


def command_undo(options):
    journal = options.journal_file
    if not os.path.isfile(journal):
        raise FilerError("no journal " + journal)
    entries = read_journal(journal)
    runs = []
    for entry in entries:
        if entry.run not in runs:
            runs.append(entry.run)
    if not options.undo_all:
        steps = options.steps or 1
        runs = runs[-steps:]
    taken = set(runs)
    results = {"undone": 0, "lost": 0, "failed": 0}
    for entry in reversed(entries):
        if entry.run in taken:
            results[undo_entry(entry)] += 1
    kept = [entry for entry in entries if entry.run not in taken]
    if kept:
        with open(journal, "w", encoding="utf-8") as handle:
            for entry in kept:
                handle.write(entry.line())
    else:
        os.remove(journal)
    print("runs " + str(len(runs)) +
          ", undone " + str(results["undone"]) +
          ", lost " + str(results["lost"]) +
          ", failed " + str(results["failed"]))
    return 1 if results["failed"] else 0


def main(args):
    try:
        options = parse_command_line(args)
        if options.command == "undo":
            return command_undo(options)
        return command_run(options)
    except UsageError as error:
        print("filer: " + str(error), file=sys.stderr)
        return 2
    except (FilerError, OSError) as error:
        print("filer: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
