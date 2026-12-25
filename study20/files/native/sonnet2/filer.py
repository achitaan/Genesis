#!/usr/bin/env python3
"""filer: sort files into folders by rules, with a journal and undo."""
import os
import re
import sys

PLACEHOLDER_RE = re.compile(r"\{(name|stem|ext|type|parent|rule|count)\}")
HEADER_RE = re.compile(r"\[(settings|rule [A-Za-z0-9_-]+)\]")
DIGITS_RE = re.compile(r"[0-9]+")

MODES = ["number", "skip", "replace"]
ACTIONS = ["move", "copy", "delete", "keep"]
SETTING_KEYS = ["clash", "ignore-case", "default"]
RULE_KEYS = ["match", "action", "folder", "rename", "min-size", "max-size"]


class UsageError(Exception):
    pass


class FilerError(Exception):
    pass


# ---- command line -----------------------------------------------------------

class Options:
    def __init__(self):
        self.rules_path = "filer.ini"
        self.journal_path = "filer.log"
        self.command = ""
        self.sources = []
        self.target = ""
        self.recursive = False
        self.only = []
        self.skip = []
        self.on_clash = ""
        self.drop_duplicates = False
        self.quiet = False
        self.steps = 0
        self.all_runs = False


def option_value(argv, i):
    if i >= len(argv) or argv[i].startswith("-"):
        raise UsageError("missing value for " + argv[i - 1])
    return argv[i]


def parse_args(argv):
    opts = Options()
    i = 0
    while i < len(argv) and argv[i] in ("--rules", "--journal"):
        value = option_value(argv, i + 1)
        if argv[i] == "--rules":
            opts.rules_path = value
        else:
            opts.journal_path = value
        i += 2
    if i >= len(argv) or argv[i] not in ("run", "plan", "undo"):
        raise UsageError("missing or unknown command")
    opts.command = argv[i]
    if opts.command == "undo":
        parse_undo(opts, argv, i + 1)
    else:
        parse_run(opts, argv, i + 1)
    return opts


def parse_undo(opts, argv, i):
    while i < len(argv):
        arg = argv[i]
        if arg == "--all":
            opts.all_runs = True
        elif arg == "--steps":
            i += 1
            value = option_value(argv, i)
            if DIGITS_RE.fullmatch(value) is None or int(value) < 1:
                raise UsageError("bad number of steps: " + value)
            opts.steps = int(value)
        else:
            raise UsageError("unexpected argument: " + arg)
        i += 1
    if opts.all_runs and opts.steps > 0:
        raise UsageError("--steps and --all exclude each other")


def parse_run(opts, argv, i):
    positions = []
    while i < len(argv):
        arg = argv[i]
        if arg == "--recursive":
            opts.recursive = True
        elif arg == "--drop-duplicates":
            opts.drop_duplicates = True
        elif arg == "--quiet":
            opts.quiet = True
        elif arg in ("--into", "--only", "--skip", "--on-clash"):
            i += 1
            value = option_value(argv, i)
            if arg == "--into":
                opts.target = value
            elif arg == "--only":
                opts.only.append(value)
            elif arg == "--skip":
                opts.skip.append(value)
            elif value in MODES:
                opts.on_clash = value
            else:
                raise UsageError("bad mode: " + value)
        elif arg.startswith("-"):
            raise UsageError("unknown option: " + arg)
        else:
            positions.append(i)
            opts.sources.append(arg)
        i += 1
    if not opts.sources or not opts.target:
        raise UsageError("SOURCE and --into TARGET are required")
    if positions[-1] - positions[0] != len(positions) - 1:
        raise UsageError("the SOURCEs must stand together")


# ---- rules ------------------------------------------------------------------

class Rule:
    def __init__(self, name):
        self.name = name
        self.globs = []
        self.action = "move"
        self.folder = ""
        self.rename = "{name}"
        self.min_size = -1
        self.max_size = -1


class Rules:
    def __init__(self):
        self.clash = "number"
        self.ignore_case = False
        self.rules = []
        self.default = None


def check_placeholders(text):
    rest = PLACEHOLDER_RE.sub("", text)
    if "{" in rest or "}" in rest:
        raise FilerError("bad placeholder in " + text)


def check_folder(folder):
    check_placeholders(folder)
    parts = folder.split("/")
    if folder.startswith("/") or "." in parts or ".." in parts:
        raise FilerError("bad folder: " + folder)


def check_rename(text):
    check_placeholders(text)
    if "/" in text or not ("{name}" in text or "{stem}" in text or "{count}" in text):
        raise FilerError("bad rename: " + text)


def set_setting(rules, key, value):
    if key == "clash" and value in MODES:
        rules.clash = value
    elif key == "ignore-case" and value in ("yes", "no"):
        rules.ignore_case = value == "yes"
    elif key == "default":
        check_folder(value)
        rule = Rule("default")
        rule.globs = ["*"]
        rule.folder = value
        rules.default = rule
    else:
        raise FilerError("bad setting: " + key + " = " + value)


def parse_size(value):
    if DIGITS_RE.fullmatch(value) is None:
        raise FilerError("bad size: " + value)
    return int(value)


def set_rule_key(rule, key, value):
    if key == "match":
        rule.globs = [glob.strip(" ") for glob in value.split(",")]
        if "" in rule.globs:
            raise FilerError("empty pattern in " + rule.name)
    elif key == "action":
        if value not in ACTIONS:
            raise FilerError("bad action: " + value)
        rule.action = value
    elif key == "folder":
        check_folder(value)
        rule.folder = value
    elif key == "rename":
        check_rename(value)
        rule.rename = value
    elif key == "min-size":
        rule.min_size = parse_size(value)
    else:
        rule.max_size = parse_size(value)


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def read_text(path):
    try:
        data = read_bytes(path)
    except OSError:
        raise FilerError("cannot read " + path)
    return data.decode("utf-8", "surrogateescape")


def split_lines(text):
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def load_rules(path):
    rules = Rules()
    sections = set()
    keys = set()
    section = ""
    rule = None
    for raw in split_lines(read_text(path)):
        line = raw.strip(" ")
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        header = HEADER_RE.fullmatch(line)
        if header is not None:
            section = header.group(1)
            if section in sections:
                raise FilerError("section given twice: " + section)
            sections.add(section)
            keys = set()
            if section != "settings":
                rule = Rule(section[len("rule "):])
                rules.rules.append(rule)
            continue
        key, equals, value = line.partition("=")
        key = key.strip(" ")
        value = value.strip(" ")
        if not equals or not section:
            raise FilerError("bad line: " + line)
        allowed = SETTING_KEYS if section == "settings" else RULE_KEYS
        if key not in allowed or key in keys:
            raise FilerError("bad or repeated key: " + key)
        keys.add(key)
        if section == "settings":
            set_setting(rules, key, value)
        else:
            set_rule_key(rule, key, value)
    for each in rules.rules:
        if not each.globs:
            raise FilerError("rule without match: " + each.name)
    return rules


def glob_matches(pattern, name):
    """Whether name fits pattern, in which only "*" and "?" are special."""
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


def any_matches(globs, name, ignore_case):
    for glob in globs:
        if ignore_case:
            if glob_matches(glob.lower(), name.lower()):
                return True
        elif glob_matches(glob, name):
            return True
    return False


def find_rule(rules, name, size):
    """The rule for a file, or None."""
    for rule in rules.rules:
        if rule.min_size >= 0 and size < rule.min_size:
            continue
        if rule.max_size >= 0 and size > rule.max_size:
            continue
        if any_matches(rule.globs, name, rules.ignore_case):
            return rule
    return rules.default


# ---- paths ------------------------------------------------------------------

def split_ext(name):
    dot = name.rfind(".")
    if dot > 0:
        return name[:dot], name[dot:]
    return name, ""


def ancestors(path):
    """The folders on the way to path."""
    parts = path.split("/")
    return ["/".join(parts[:end]) for end in range(1, len(parts))]


def base_name(path):
    return path.split("/")[-1]


def parent_name(path):
    return path.split("/")[-2]


def fill(template, path, rule_name, count):
    """template with its placeholders filled in for the file at path."""
    name = base_name(path)
    stem, ext = split_ext(name)
    values = {
        "name": name,
        "stem": stem,
        "ext": ext,
        "type": ext[1:].lower() or "none",
        "parent": parent_name(path),
        "rule": rule_name,
        "count": str(count).rjust(3, "0"),
    }
    # Splitting on the pattern leaves the placeholder names at the odd places.
    pieces = PLACEHOLDER_RE.split(template)
    for index in range(1, len(pieces), 2):
        pieces[index] = values[pieces[index]]
    return "".join(pieces)


# ---- the file system --------------------------------------------------------

def make_parent(path):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)


def copy_file(source, target):
    data = read_bytes(source)
    make_parent(target)
    with open(target, "wb") as f:
        f.write(data)


class Disk:
    """The files as a run sees them. With dry, changes are only remembered."""

    def __init__(self, dry):
        self.dry = dry
        self.added = {}     # path -> the real file that holds its contents
        self.removed = set()
        self.folders = set()

    def real(self, path):
        return self.added.get(path, path)

    def is_file(self, path):
        if path in self.added:
            return True
        if path in self.removed:
            return False
        return os.path.isfile(path)

    def is_dir(self, path):
        return path in self.folders or os.path.isdir(path)

    def exists(self, path):
        return self.is_file(path) or self.is_dir(path)

    def blocked(self, path):
        """Whether a folder on the way to path exists as a file."""
        for folder in ancestors(path):
            if self.is_file(folder):
                return True
        return False

    def same_contents(self, first, second):
        return read_bytes(self.real(first)) == read_bytes(self.real(second))

    def place(self, path, origin):
        self.added[path] = origin
        self.removed.discard(path)
        for folder in ancestors(path):
            self.folders.add(folder)

    def delete(self, path):
        if not self.dry:
            os.remove(path)
            return
        if path in self.added:
            del self.added[path]
        self.removed.add(path)

    def copy(self, source, target):
        if self.dry:
            self.place(target, self.real(source))
        else:
            copy_file(source, target)

    def move(self, source, target):
        if self.dry:
            origin = self.real(source)
            self.delete(source)
            self.place(target, origin)
        else:
            make_parent(target)
            os.replace(source, target)


# ---- the journal ------------------------------------------------------------

class Entry:
    def __init__(self, run, kind, path, dest):
        self.run = run
        self.kind = kind
        self.path = path
        self.dest = dest

    def line(self):
        return "%d\t%s\t%s\t%s\n" % (self.run, self.kind, self.path, self.dest)


def read_journal(path):
    entries = []
    for line in split_lines(read_text(path)):
        fields = line.split("\t")
        if len(fields) != 4 or DIGITS_RE.fullmatch(fields[0]) is None:
            raise FilerError("bad journal line: " + line)
        entries.append(Entry(int(fields[0]), fields[1], fields[2], fields[3]))
    return entries


def check_journal_place(path):
    if os.path.isdir(path):
        raise FilerError("the journal is a folder: " + path)
    for folder in ancestors(path):
        if folder and os.path.isfile(folder):
            raise FilerError("not a folder: " + folder)


def append_journal(path, entry):
    make_parent(path)
    with open(path, "ab") as f:
        f.write(entry.line().encode("utf-8", "surrogateescape"))


# ---- run and plan -----------------------------------------------------------

def list_folder(folder, recursive):
    """The files of one SOURCE, relative to it, sorted; hidden names are left out."""
    found = []
    pending = [""]
    while pending:
        rel = pending.pop()
        here = folder + "/" + rel if rel else folder
        for name in os.listdir(here):
            if name.startswith("."):
                continue
            child = rel + "/" + name if rel else name
            full = folder + "/" + child
            if os.path.isdir(full):
                if recursive:
                    pending.append(child)
            elif os.path.isfile(full):
                found.append(child)
    found.sort()
    return found


def list_files(opts, ignore_case):
    paths = []
    seen = set()
    below_target = opts.target + "/"
    for source in opts.sources:
        for rel in list_folder(source, opts.recursive):
            path = source + "/" + rel
            name = base_name(path)
            if path.startswith(below_target) or path in seen:
                continue
            if opts.only and not any_matches(opts.only, name, ignore_case):
                continue
            if any_matches(opts.skip, name, ignore_case):
                continue
            seen.add(path)
            paths.append(path)
    return paths


class Run:
    def __init__(self, opts, rules, number):
        self.opts = opts
        self.rules = rules
        self.number = number
        self.disk = Disk(opts.command == "plan")
        self.mode = opts.on_clash or rules.clash
        self.counts = {}
        self.moved = 0
        self.copied = 0
        self.deleted = 0
        self.duplicates = 0
        self.skipped = 0
        self.left = 0

    def say(self, text):
        if not self.opts.quiet:
            print(text)

    def record(self, kind, path, dest):
        if not self.disk.dry:
            append_journal(self.opts.journal_path, Entry(self.number, kind, path, dest))

    def destination(self, path, rule):
        """TARGET/folder/new name; counts the file for its rule."""
        key = "default" if rule is self.rules.default else "rule " + rule.name
        count = self.counts.get(key, 0) + 1
        self.counts[key] = count
        folder = fill(rule.folder, path, rule.name, count)
        parts = [self.opts.target]
        parts += [part for part in folder.split("/") if part]
        parts.append(fill(rule.rename, path, rule.name, count))
        return "/".join(parts)

    def free_name(self, dest):
        folder, slash, name = dest.rpartition("/")
        stem, ext = split_ext(name)
        number = 1
        while True:
            candidate = folder + slash + stem + "-" + str(number) + ext
            if not self.disk.exists(candidate):
                return candidate
            number += 1

    def handle(self, path):
        """Deal with one file. False if the run has to stop here."""
        size = os.path.getsize(self.disk.real(path))
        rule = find_rule(self.rules, base_name(path), size)
        if rule is None or rule.action == "keep":
            self.left += 1
            return True
        if rule.action == "delete":
            self.say("delete " + path)
            self.disk.delete(path)
            self.record("delete", path, "-")
            self.deleted += 1
            return True
        dest = self.destination(path, rule)
        if self.disk.is_dir(dest) or self.disk.blocked(dest):
            self.say("stop " + path + ": " + dest)
            return False
        self.transfer(path, dest, rule.action)
        return True

    def transfer(self, path, dest, action):
        arrow = " -> "
        if self.disk.is_file(dest):
            if (self.opts.drop_duplicates and action == "move"
                    and self.disk.same_contents(path, dest)):
                self.say("duplicate " + path + " = " + dest)
                self.disk.delete(path)
                self.record("duplicate", path, dest)
                self.duplicates += 1
                return
            if self.mode == "skip":
                self.say("skip " + path + ": " + dest)
                self.skipped += 1
                return
            if self.mode == "number":
                dest = self.free_name(dest)
            else:
                arrow = " => "
        self.say(action + " " + path + arrow + dest)
        if action == "move":
            self.disk.move(path, dest)
            self.moved += 1
        else:
            self.disk.copy(path, dest)
            self.copied += 1
        self.record(action, path, dest)

    def summary(self):
        return "moved %d, copied %d, deleted %d, duplicates %d, skipped %d, left %d" % (
            self.moved, self.copied, self.deleted, self.duplicates, self.skipped, self.left)


def do_run(opts):
    rules = load_rules(opts.rules_path)
    for source in opts.sources:
        if not os.path.isdir(source):
            raise FilerError("not a folder: " + source)
    if os.path.isfile(opts.target):
        raise FilerError("TARGET is a file: " + opts.target)
    number = 1
    if os.path.exists(opts.journal_path):
        entries = read_journal(opts.journal_path)
        if entries:
            number = entries[-1].run + 1
    check_journal_place(opts.journal_path)

    run = Run(opts, rules, number)
    status = 0
    for path in list_files(opts, rules.ignore_case):
        if not run.handle(path):
            status = 1
            break
    print(run.summary())
    return status


# ---- undo -------------------------------------------------------------------

class Tally:
    def __init__(self):
        self.undone = 0
        self.lost = 0
        self.failed = 0


def undo_entry(entry, disk, tally):
    """Take back one change and print what happened."""
    if entry.kind == "delete":
        print("lost " + entry.path)
        tally.lost += 1
        return
    possible = disk.is_file(entry.dest)
    if entry.kind != "copy":
        possible = possible and not disk.exists(entry.path) and not disk.blocked(entry.path)
    if not possible:
        print("failed " + entry.path)
        tally.failed += 1
        return
    if entry.kind == "copy":
        disk.delete(entry.dest)
        print("removed " + entry.dest)
    else:
        if entry.kind == "move":
            disk.move(entry.dest, entry.path)
        else:
            disk.copy(entry.dest, entry.path)
        print("restored " + entry.path)
    tally.undone += 1


def do_undo(opts):
    if not os.path.isfile(opts.journal_path):
        raise FilerError("there is no journal: " + opts.journal_path)
    entries = read_journal(opts.journal_path)
    runs = []
    for entry in entries:
        if entry.run not in runs:
            runs.append(entry.run)
    if not opts.all_runs:
        steps = opts.steps or 1
        runs = runs[max(0, len(runs) - steps):]
    chosen = set(runs)

    disk = Disk(False)
    tally = Tally()
    for entry in reversed(entries):
        if entry.run in chosen:
            undo_entry(entry, disk, tally)

    kept = [entry.line() for entry in entries if entry.run not in chosen]
    if kept:
        with open(opts.journal_path, "wb") as f:
            f.write("".join(kept).encode("utf-8", "surrogateescape"))
    else:
        os.remove(opts.journal_path)
    print("runs %d, undone %d, lost %d, failed %d" % (
        len(chosen), tally.undone, tally.lost, tally.failed))
    return 1 if tally.failed else 0


def main():
    try:
        opts = parse_args(sys.argv[1:])
        if opts.command == "undo":
            return do_undo(opts)
        return do_run(opts)
    except UsageError as error:
        print("filer: " + str(error), file=sys.stderr)
        return 2
    except (FilerError, OSError) as error:
        print("filer: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
