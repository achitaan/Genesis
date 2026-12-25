"""filer: sort files into folders by rules, with a journal and undo."""
import argparse
import os
import re
import shutil
import sys

PLACEHOLDERS = ("name", "stem", "ext", "type", "parent", "rule", "count")
CLASHES = ("number", "skip", "replace")
SETTINGS = ("clash", "default", "ignore-case")
RULE_KEYS = ("match", "action", "folder", "rename", "min-size", "max-size")


class Problem(Exception):
    """An error in the data; the program ends with status 1."""


# ---------------------------------------------------------------- rules

class Rule:
    def __init__(self, name, globs=("*",), action="move", folder="",
                 rename="{name}", smallest=0, largest=None):
        self.name = name
        self.globs = globs
        self.action = action
        self.folder = folder
        self.rename = rename
        self.smallest = smallest
        self.largest = largest
        self.count = 0

    def accepts(self, name, size, ignore_case):
        if size < self.smallest:
            return False
        if self.largest is not None and size > self.largest:
            return False
        return matches_any(name, self.globs, ignore_case)

    def target(self, path, into):
        """The path that the file gets, before clashes are looked at."""
        parent, name = path.rsplit("/", 1)
        stem, ext = split_name(name)
        values = {
            "name": name, "stem": stem, "ext": ext,
            "type": ext[1:].lower() or "none",
            "parent": parent.rsplit("/", 1)[-1],
            "rule": self.name, "count": "%03d" % self.count,
        }
        folder = [p for p in fill(self.folder, values).split("/") if p]
        return "/".join([into] + folder + [fill(self.rename, values)])


class Rules:
    def __init__(self):
        self.rules = []
        self.clash = "number"
        self.default = None
        self.ignore_case = False

    def find(self, name, size):
        for rule in self.rules:
            if rule.accepts(name, size, self.ignore_case):
                return rule
        return self.default


def split_name(name):
    dot = name.rfind(".")
    return (name, "") if dot <= 0 else (name[:dot], name[dot:])


def matches_any(name, globs, ignore_case):
    flags = re.DOTALL | (re.IGNORECASE if ignore_case else 0)
    for glob in globs:
        pattern = re.escape(glob).replace(r"\*", ".*").replace(r"\?", ".")
        if re.fullmatch(pattern, name, flags):
            return True
    return False


def fill(text, values):
    return re.sub(r"\{(\w+)\}", lambda m: values[m.group(1)], text)


def check_template(text):
    rest = text
    for word in PLACEHOLDERS:
        rest = rest.replace("{" + word + "}", "")
    if "{" in rest or "}" in rest:
        raise Problem("bad placeholder in " + text)


def check_folder(text):
    check_template(text)
    if text.startswith("/") or any(p in (".", "..") for p in text.split("/")):
        raise Problem("bad folder " + text)
    return text


def read_sections(path):
    """The settings file as a list of (section, {key: value})."""
    try:
        with open(path) as handle:
            lines = handle.read().split("\n")
    except OSError:
        raise Problem("cannot read " + path)
    sections = []
    for line in lines:
        line = line.strip()
        if not line or line[0] in "#;":
            continue
        if line[0] == "[" and line[-1] == "]":
            name = line[1:-1]
            if any(name == other for other, _ in sections):
                raise Problem("section given twice: " + name)
            sections.append((name, {}))
            continue
        key, equals, value = line.partition("=")
        key = key.strip()
        if not equals or not sections or key in sections[-1][1]:
            raise Problem("bad line: " + line)
        sections[-1][1][key] = value.strip()
    return sections


def one_of(value, allowed):
    if value not in allowed:
        raise Problem("bad value: " + value)
    return value


def size_value(text):
    if not re.fullmatch("[0-9]+", text):
        raise Problem("bad size: " + text)
    return int(text)


def make_rule(name, keys):
    for key in keys:
        one_of(key, RULE_KEYS)
    globs = [g.strip() for g in keys.get("match", "").split(",")]
    if not all(globs):
        raise Problem("rule without match: " + name)
    rename = keys.get("rename", "{name}")
    check_template(rename)
    if "/" in rename or not re.search(r"\{(name|stem|count)\}", rename):
        raise Problem("bad rename: " + rename)
    largest = keys.get("max-size")
    return Rule(
        name, globs,
        one_of(keys.get("action", "move"), ("move", "copy", "delete", "keep")),
        check_folder(keys.get("folder", "")), rename,
        size_value(keys.get("min-size", "0")),
        None if largest is None else size_value(largest))


def read_rules(path):
    result = Rules()
    for section, keys in read_sections(path):
        found = re.fullmatch(r"rule ([A-Za-z0-9_-]+)", section)
        if found:
            result.rules.append(make_rule(found.group(1), keys))
        elif section == "settings":
            for key in keys:
                one_of(key, SETTINGS)
            result.clash = one_of(keys.get("clash", "number"), CLASHES)
            case = one_of(keys.get("ignore-case", "no"), ("yes", "no"))
            result.ignore_case = case == "yes"
            if "default" in keys:
                result.default = Rule("default",
                                      folder=check_folder(keys["default"]))
        else:
            raise Problem("unknown section " + section)
    return result


# ----------------------------------------------------------------- disk

class Disk:
    """The files, or in a dry run the files as they would be."""

    def __init__(self, dry):
        self.dry = dry
        self.added = {}
        self.gone = set()

    def is_file(self, path):
        if path in self.added:
            return True
        return path not in self.gone and os.path.isfile(path)

    def is_folder(self, path):
        return os.path.isdir(path) or any(
            other.startswith(path + "/") for other in self.added)

    def exists(self, path):
        return self.is_file(path) or self.is_folder(path)

    def blocked(self, path):
        """True if no file can be made at path."""
        parts = path.split("/")
        return self.is_folder(path) or any(
            self.is_file("/".join(parts[:n])) for n in range(1, len(parts)))

    def read(self, path):
        if path in self.added:
            return self.added[path]
        with open(path, "rb") as handle:
            return handle.read()

    def copy(self, source, target):
        if self.dry:
            self.added[target] = self.read(source)
            return
        os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
        shutil.copyfile(source, target)

    def delete(self, path):
        if self.dry:
            self.added.pop(path, None)
            self.gone.add(path)
        else:
            os.remove(path)

    def move(self, source, target):
        self.copy(source, target)
        self.delete(source)


# -------------------------------------------------------------- journal

def read_journal(path):
    """The journal as a list of [run, kind, source, target]."""
    if not os.path.isfile(path):
        return []
    with open(path) as handle:
        rows = [line.split("\t") for line in handle.read().splitlines()]
    return [[int(row[0])] + row[1:] for row in rows]


def journal_text(rows):
    return "".join("\t".join(map(str, row)) + "\n" for row in rows)


# ------------------------------------------------------------- commands

def list_files(folder, recursive):
    """The files below folder, as sorted relative paths."""
    found = []
    for name in os.listdir(folder):
        if name.startswith("."):
            continue
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            found.append(name)
        elif recursive and os.path.isdir(path):
            found += [name + "/" + rest for rest in list_files(path, True)]
    return sorted(found)


def choose_files(args, ignore_case):
    chosen = {}
    for source in args.source:
        for rest in list_files(source, args.recursive):
            name = rest.rsplit("/", 1)[-1]
            path = source + "/" + rest
            if path.startswith(args.into + "/"):
                continue
            if args.only and not matches_any(name, args.only, ignore_case):
                continue
            if matches_any(name, args.skip, ignore_case):
                continue
            chosen[path] = True
    return list(chosen)


class Sorter:
    """Carries out one run."""

    def __init__(self, args, rules):
        self.args = args
        self.rules = rules
        self.clash = args.on_clash or rules.clash
        self.disk = Disk(args.command == "plan")
        self.lines = []
        self.changes = []
        self.totals = dict.fromkeys(
            ("moved", "copied", "deleted", "duplicates", "skipped", "left"), 0)

    def note(self, total, line, *change):
        self.totals[total] += 1
        if line:
            self.lines.append(line)
        if change:
            self.changes.append(change)

    def free_name(self, target):
        folder, name = target.rsplit("/", 1)
        stem, ext = split_name(name)
        number = 1
        while True:
            path = "%s/%s-%d%s" % (folder, stem, number, ext)
            if not self.disk.exists(path):
                return path
            number += 1

    def handle(self, path):
        """Deal with one file; False if the run has to stop."""
        rule = self.rules.find(path.rsplit("/", 1)[1], os.path.getsize(path))
        if rule is None or rule.action == "keep":
            self.note("left", None)
            return True
        rule.count += 1
        if rule.action == "delete":
            self.disk.delete(path)
            self.note("deleted", "delete " + path, "delete", path, "-")
            return True
        target = rule.target(path, self.args.into)
        if self.disk.blocked(target):
            self.lines.append("stop %s: %s" % (path, target))
            return False
        arrow = "->"
        if self.disk.is_file(target):
            if (self.args.drop_duplicates and rule.action == "move"
                    and self.disk.read(path) == self.disk.read(target)):
                self.disk.delete(path)
                self.note("duplicates", "duplicate %s = %s" % (path, target),
                          "duplicate", path, target)
                return True
            if self.clash == "skip":
                self.note("skipped", "skip %s: %s" % (path, target))
                return True
            if self.clash == "number":
                target = self.free_name(target)
            else:
                arrow = "=>"
        line = "%s %s %s %s" % (rule.action, path, arrow, target)
        if rule.action == "copy":
            self.disk.copy(path, target)
            self.note("copied", line, "copy", path, target)
        else:
            self.disk.move(path, target)
            self.note("moved", line, "move", path, target)
        return True


def run(args):
    rules = read_rules(args.rules)
    for source in args.source:
        if not os.path.isdir(source):
            raise Problem("no folder " + source)
    if os.path.isfile(args.into):
        raise Problem("not a folder: " + args.into)
    sorter = Sorter(args, rules)
    complete = all(sorter.handle(path)
                   for path in choose_files(args, rules.ignore_case))
    if args.command == "run" and sorter.changes:
        rows = read_journal(args.journal)
        number = rows[-1][0] + 1 if rows else 1
        os.makedirs(os.path.dirname(args.journal) or ".", exist_ok=True)
        with open(args.journal, "a") as handle:
            handle.write(journal_text([number, *c] for c in sorter.changes))
    if not args.quiet:
        for line in sorter.lines:
            print(line)
    print(", ".join("%s %d" % pair for pair in sorter.totals.items()))
    return 0 if complete else 1


def undo_one(disk, kind, source, target):
    """Take one change back; returns the line to print."""
    if kind == "delete":
        return "lost " + source
    if not disk.is_file(target):
        return "failed " + source
    if kind == "copy":
        disk.delete(target)
        return "removed " + target
    if disk.exists(source) or disk.blocked(source):
        return "failed " + source
    if kind == "move":
        disk.move(target, source)
    else:
        disk.copy(target, source)
    return "restored " + source


def undo(args):
    rows = read_journal(args.journal)
    if not rows:
        raise Problem("nothing to undo")
    numbers = sorted({row[0] for row in rows}, reverse=True)
    if not args.all:
        numbers = numbers[:args.steps or 1]
    disk = Disk(False)
    lines = [undo_one(disk, *row[1:])
             for row in reversed(rows) if row[0] in numbers]
    rest = [row for row in rows if row[0] not in numbers]
    if rest:
        with open(args.journal, "w") as handle:
            handle.write(journal_text(rest))
    else:
        os.remove(args.journal)
    lost = sum(line.startswith("lost ") for line in lines)
    failed = sum(line.startswith("failed ") for line in lines)
    for line in lines:
        print(line)
    print("runs %d, undone %d, lost %d, failed %d"
          % (len(numbers), len(lines) - lost - failed, lost, failed))
    return 1 if failed else 0


# --------------------------------------------------------- command line

def positive(text):
    if not re.fullmatch("[0-9]+", text) or int(text) == 0:
        raise argparse.ArgumentTypeError("not a positive number")
    return int(text)


def parse(argv):
    parser = argparse.ArgumentParser(prog="filer", allow_abbrev=False)
    parser.add_argument("--rules", default="filer.ini")
    parser.add_argument("--journal", default="filer.log")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("plan", "run"):
        sub = commands.add_parser(name, allow_abbrev=False)
        sub.add_argument("source", nargs="+")
        sub.add_argument("--into", required=True)
        sub.add_argument("--recursive", action="store_true")
        sub.add_argument("--only", action="append", default=[])
        sub.add_argument("--skip", action="append", default=[])
        sub.add_argument("--on-clash", choices=CLASHES)
        sub.add_argument("--drop-duplicates", action="store_true")
        sub.add_argument("--quiet", action="store_true")
        sub.set_defaults(action=run)
    sub = commands.add_parser("undo", allow_abbrev=False)
    group = sub.add_mutually_exclusive_group()
    group.add_argument("--steps", type=positive)
    group.add_argument("--all", action="store_true")
    sub.set_defaults(action=undo)
    return parser.parse_args(argv)


def main():
    args = parse(sys.argv[1:])
    try:
        return args.action(args)
    except Problem as problem:
        print("filer: %s" % problem, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
