"""filer - sort files into folders by rules, with a journal and undo."""

import os
import string
import sys

NAME_CHARS = string.ascii_letters + string.digits + "-_"
CLASH_MODES = ("number", "skip", "replace")
ACTIONS = ("move", "copy", "delete", "keep")
PLACEHOLDERS = ("name", "stem", "ext", "type", "parent", "rule", "count")

USAGE = "usage: filer [--rules FILE] [--journal FILE] run|plan|undo ..."


class UsageError(Exception):
    """The command line is wrong (exit status 2)."""


class FilerError(Exception):
    """The command cannot be carried out (exit status 1); nothing is changed."""


# --- texts and paths ------------------------------------------------------


def consists_of(text: str, allowed: str) -> bool:
    """Whether text is not empty and has only allowed characters."""
    if text == "":
        return False
    for char in text:
        if char not in allowed:
            return False
    return True


def ending_start(name: str) -> int:
    """The index where the {ext} part of a file name begins."""
    dot = name.rfind(".")
    return dot if dot > 0 else len(name)


def matches_glob(name: str, glob: str) -> bool:
    """Whether glob, with its "*" and "?", matches the whole name."""
    name_index = 0
    glob_index = 0
    star = -1  # the last "*" passed in glob
    star_end = 0  # where the part of name that it stands for ends
    while name_index < len(name):
        char = glob[glob_index] if glob_index < len(glob) else ""
        if char == "*":
            star = glob_index
            star_end = name_index
            glob_index += 1
        elif char == "?" or char == name[name_index]:
            name_index += 1
            glob_index += 1
        elif star >= 0:
            star_end += 1
            name_index = star_end
            glob_index = star + 1
        else:
            return False
    return glob[glob_index:].strip("*") == ""


def matches_any(name: str, globs: list[str], ignore_case: bool) -> bool:
    for glob in globs:
        if ignore_case:
            if matches_glob(name.lower(), glob.lower()):
                return True
        elif matches_glob(name, glob):
            return True
    return False


def folders_on_way(path: str) -> list[str]:
    """The folders that a file path goes through, the outermost first."""
    folders: list[str] = []
    slash = path.find("/")
    while slash >= 0:
        if slash > 0:
            folders.append(path[:slash])
        slash = path.find("/", slash + 1)
    return folders


def read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8", newline="") as file:
        return file.read()


def read_bytes(path: str) -> bytes:
    with open(path, "rb") as file:
        return file.read()


def copy_file(path: str, dest: str) -> None:
    contents = read_bytes(path)
    with open(dest, "wb") as file:
        file.write(contents)


def move_file(path: str, dest: str) -> None:
    try:
        os.rename(path, dest)
    except OSError:  # dest may be on another file system
        copy_file(path, dest)
        os.remove(path)


def make_folder_for(path: str) -> None:
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)


# --- rules file -----------------------------------------------------------


class Rule:
    def __init__(self, name: str) -> None:
        self.name: str = name
        self.globs: list[str] = []
        self.action: str = "move"
        self.folder: str = ""
        self.rename: str = "{name}"
        self.min_size: int = -1  # -1 means no limit, as for max_size
        self.max_size: int = -1
        self.used: int = 0  # the number of files so far in this run

    def fits(self, path: str, name: str, ignore_case: bool) -> bool:
        if not matches_any(name, self.globs, ignore_case):
            return False
        if self.min_size < 0 and self.max_size < 0:
            return True
        size = os.path.getsize(path)
        return size >= self.min_size and (self.max_size < 0 or size <= self.max_size)


class Rules:
    """The contents of a rules file."""

    def __init__(self) -> None:
        self.clash: str = "number"
        self.ignore_case: bool = False
        self.rules: list[Rule] = []

    def find(self, path: str) -> Rule | None:
        """The first rule that fits a file."""
        name = os.path.basename(path)
        for rule in self.rules:
            if rule.fits(path, name, self.ignore_case):
                return rule
        return None


def check_template(text: str) -> None:
    """Raise an error if there is a brace outside a placeholder."""
    rest = text
    for placeholder in PLACEHOLDERS:
        rest = rest.replace("{" + placeholder + "}", " ")
    if "{" in rest or "}" in rest:
        raise FilerError("wrong placeholder in " + text)


def checked_folder(text: str) -> str:
    check_template(text)
    parts = text.split("/")
    if text.startswith("/") or "." in parts or ".." in parts:
        raise FilerError("wrong folder " + text)
    return text


def checked_rename(text: str) -> str:
    check_template(text)
    distinct = "{name}" in text or "{stem}" in text or "{count}" in text
    if "/" in text or not distinct:
        raise FilerError("wrong file name " + text)
    return text


def checked_choice(value: str, choices: tuple[str, ...]) -> str:
    if value not in choices:
        raise FilerError("unknown value " + value)
    return value


def checked_size(value: str) -> int:
    if not consists_of(value, string.digits):
        raise FilerError("wrong size " + value)
    return int(value)


def parse_globs(value: str) -> list[str]:
    globs = [glob.strip(" ") for glob in value.split(",")]
    if "" in globs:
        raise FilerError("empty pattern in " + value)
    return globs


def set_rule_key(rule: Rule, key: str, value: str) -> None:
    if key == "match":
        rule.globs = parse_globs(value)
    elif key == "action":
        rule.action = checked_choice(value, ACTIONS)
    elif key == "folder":
        rule.folder = checked_folder(value)
    elif key == "rename":
        rule.rename = checked_rename(value)
    elif key == "min-size":
        rule.min_size = checked_size(value)
    elif key == "max-size":
        rule.max_size = checked_size(value)
    else:
        raise FilerError("unknown key " + key)


class RulesParser:
    """Reads a rules file line by line."""

    def __init__(self) -> None:
        self.result: Rules = Rules()
        self.default: Rule = Rule("default")
        self.default.globs = ["*"]
        self.has_default: bool = False
        self.sections: set[str] = set()  # the headers so far
        self.in_settings: bool = False
        self.keys: set[str] = set()  # the keys so far in this section

    def parse(self, text: str) -> Rules:
        for index, raw_line in enumerate(text.split("\n")):
            line = raw_line.strip(" ")
            if line == "" or line.startswith("#") or line.startswith(";"):
                continue
            try:
                self.add_line(line)
            except FilerError as error:
                raise FilerError("line " + str(index + 1) + ": " + str(error))
        for rule in self.result.rules:
            if not rule.globs:
                raise FilerError("rule " + rule.name + " has no match")
        if self.has_default:
            self.result.rules.append(self.default)
        return self.result

    def add_line(self, line: str) -> None:
        if line.startswith("[") and line.endswith("]"):
            self.add_header(line)
            return
        before, equals, after = line.partition("=")
        if equals == "":
            raise FilerError("neither a header nor KEY = VALUE")
        if not self.sections:
            raise FilerError("no section header before this line")
        key = before.strip(" ")
        value = after.strip(" ")
        if key in self.keys:
            raise FilerError("second " + key + " in this section")
        self.keys.add(key)
        if self.in_settings:
            self.set_setting(key, value)
        else:
            set_rule_key(self.result.rules[-1], key, value)

    def add_header(self, line: str) -> None:
        if line in self.sections:
            raise FilerError("second section " + line)
        self.sections.add(line)
        self.keys = set()
        self.in_settings = line == "[settings]"
        if not self.in_settings:
            name = line[len("[rule ") : -1]
            if not line.startswith("[rule ") or not consists_of(name, NAME_CHARS):
                raise FilerError("unknown section " + line)
            self.result.rules.append(Rule(name))

    def set_setting(self, key: str, value: str) -> None:
        if key == "clash":
            self.result.clash = checked_choice(value, CLASH_MODES)
        elif key == "ignore-case":
            self.result.ignore_case = checked_choice(value, ("yes", "no")) == "yes"
        elif key == "default":
            self.default.folder = checked_folder(value)
            self.has_default = True
        else:
            raise FilerError("unknown key " + key)


def read_rules(path: str) -> Rules:
    try:
        text = read_text(path)
    except (OSError, UnicodeDecodeError) as error:
        raise FilerError("cannot read the rules file: " + str(error))
    try:
        return RulesParser().parse(text)
    except FilerError as error:
        raise FilerError(path + ": " + str(error))


def fill_in(template: str, values: dict[str, str]) -> str:
    """Replace the placeholders of a checked template."""
    parts: list[str] = []
    index = 0
    while index < len(template):
        start = template.find("{", index)
        if start < 0:
            parts.append(template[index:])
            break
        end = template.find("}", start)
        parts.append(template[index:start])
        parts.append(values[template[start + 1 : end]])
        index = end + 1
    return "".join(parts)


def target_path(path: str, rule: Rule, target: str) -> str:
    """Where a rule wants to have a file, according to its folder and rename."""
    name = os.path.basename(path)
    start = ending_start(name)
    kind = name[start:].lower().replace(".", "")
    values: dict[str, str] = {
        "name": name,
        "stem": name[:start],
        "ext": name[start:],
        "type": kind if kind != "" else "none",
        "parent": os.path.basename(os.path.dirname(path)),
        "rule": rule.name,
        "count": str(rule.used).rjust(3, "0"),
    }
    parts = [part for part in fill_in(rule.folder, values).split("/") if part != ""]
    return "/".join([target] + parts + [fill_in(rule.rename, values)])


# --- files ----------------------------------------------------------------


class FileTree:
    """The files on the disk, as they are changed by a run.

    With dry_run nothing is changed on the disk, but remembered here, so that
    later questions are answered as if it had been.
    """

    def __init__(self, dry_run: bool) -> None:
        self.dry_run: bool = dry_run
        # for changed paths the file on the disk with the contents, "" if gone
        self.origins: dict[str, str] = {}
        self.new_folders: set[str] = set()

    def is_file(self, path: str) -> bool:
        if path in self.origins:
            return self.origins[path] != ""
        return os.path.exists(path) and not os.path.isdir(path)

    def is_folder(self, path: str) -> bool:
        return path in self.new_folders or os.path.isdir(path)

    def exists(self, path: str) -> bool:
        return self.is_file(path) or self.is_folder(path)

    def is_blocked(self, path: str) -> bool:
        """Whether a folder on the way to path exists as a file."""
        for folder in folders_on_way(path):
            if self.is_file(folder):
                return True
        return False

    def origin(self, path: str) -> str:
        return self.origins.get(path, path)

    def have_same_contents(self, first: str, second: str) -> bool:
        first_origin = self.origin(first)
        second_origin = self.origin(second)
        if os.path.getsize(first_origin) != os.path.getsize(second_origin):
            return False
        return read_bytes(first_origin) == read_bytes(second_origin)

    def delete(self, path: str) -> None:
        if self.dry_run:
            self.origins[path] = ""
        else:
            os.remove(path)

    def copy(self, path: str, dest: str) -> None:
        """Copy a file, making missing folders; dest may be a file."""
        if self.dry_run:
            self.origins[dest] = self.origin(path)
            self.new_folders.update(folders_on_way(dest))
        else:
            make_folder_for(dest)
            copy_file(path, dest)

    def move(self, path: str, dest: str) -> None:
        """Move a file, making missing folders; dest may be a file."""
        if self.dry_run:
            self.copy(path, dest)
            self.delete(path)
        else:
            make_folder_for(dest)
            move_file(path, dest)


# --- journal --------------------------------------------------------------


class Change:
    """A line of the journal."""

    def __init__(self, run: int, kind: str, path: str, dest: str) -> None:
        self.run: int = run
        self.kind: str = kind
        self.path: str = path
        self.dest: str = dest

    def to_line(self) -> str:
        return str(self.run) + "\t" + self.kind + "\t" + self.path + "\t" + self.dest + "\n"


def read_journal(path: str) -> list[Change]:
    changes: list[Change] = []
    for line in read_text(path).split("\n"):
        if line != "":
            fields = line.split("\t")
            if len(fields) != 4 or not consists_of(fields[0], string.digits):
                raise FilerError(path + ": wrong line: " + line)
            changes.append(Change(int(fields[0]), fields[1], fields[2], fields[3]))
    return changes


def next_run_number(path: str) -> int:
    if not os.path.exists(path):
        return 1
    changes = read_journal(path)
    return changes[-1].run + 1 if changes else 1


def append_to_journal(path: str, change: Change) -> None:
    make_folder_for(path)
    with open(path, "a", encoding="utf-8", newline="") as file:
        file.write(change.to_line())


def replace_journal(path: str, changes: list[Change]) -> None:
    if not changes:
        os.remove(path)
        return
    with open(path, "w", encoding="utf-8", newline="") as file:
        for change in changes:
            file.write(change.to_line())


# --- command line ---------------------------------------------------------


class Options:
    def __init__(self) -> None:
        self.rules: str = "filer.ini"
        self.journal: str = "filer.log"
        self.command: str = ""
        # run and plan
        self.sources: list[str] = []
        self.target: str = ""
        self.recursive: bool = False
        self.only: list[str] = []
        self.skip: list[str] = []
        self.on_clash: str = ""  # "" means the setting of the rules file
        self.drop_duplicates: bool = False
        self.quiet: bool = False
        # undo
        self.steps: int = 0  # 0 means not given
        self.all: bool = False


def option_value(args: list[str], index: int) -> str:
    """The value of the option at index."""
    if index + 1 >= len(args) or args[index + 1].startswith("-"):
        raise UsageError("missing value for " + args[index])
    return args[index + 1]


def set_run_value(options: Options, name: str, value: str) -> None:
    if name == "--into":
        options.target = value
    elif name == "--only":
        options.only.append(value)
    elif name == "--skip":
        options.skip.append(value)
    elif value in CLASH_MODES:
        options.on_clash = value
    else:
        raise UsageError("unknown mode: " + value)


def set_run_flag(options: Options, name: str) -> None:
    if name == "--recursive":
        options.recursive = True
    elif name == "--drop-duplicates":
        options.drop_duplicates = True
    elif name == "--quiet":
        options.quiet = True
    else:
        raise UsageError("unknown option: " + name)


def parse_run_args(options: Options, args: list[str]) -> None:
    index = 0
    while index < len(args):
        arg = args[index]
        if not arg.startswith("-"):
            options.sources.append(arg)
        elif arg in ("--into", "--only", "--skip", "--on-clash"):
            set_run_value(options, arg, option_value(args, index))
            index += 1
        else:
            set_run_flag(options, arg)
        index += 1
    if not options.sources:
        raise UsageError("no SOURCE given")
    if options.target == "":
        raise UsageError("--into TARGET is required")


def parse_undo_args(options: Options, args: list[str]) -> None:
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--all":
            options.all = True
        elif arg == "--steps":
            value = option_value(args, index)
            if not consists_of(value, string.digits) or int(value) == 0:
                raise UsageError("wrong number of steps: " + value)
            options.steps = int(value)
            index += 1
        else:
            raise UsageError("unknown option or argument: " + arg)
        index += 1
    if options.all and options.steps > 0:
        raise UsageError("--steps cannot be used with --all")


def parse_args(args: list[str]) -> Options:
    options = Options()
    index = 0
    while index < len(args) and args[index].startswith("-"):
        if args[index] == "--rules":
            options.rules = option_value(args, index)
        elif args[index] == "--journal":
            options.journal = option_value(args, index)
        else:
            raise UsageError("unknown option: " + args[index])
        index += 2
    if index == len(args):
        raise UsageError("no command given")
    options.command = args[index]
    if options.command in ("run", "plan"):
        parse_run_args(options, args[index + 1 :])
    elif options.command == "undo":
        parse_undo_args(options, args[index + 1 :])
    else:
        raise UsageError("unknown command: " + options.command)
    return options


# --- run and plan ---------------------------------------------------------


def collect_below(source: str, below: str, recursive: bool, found: list[str]) -> None:
    """Add the files in source/below to found, as paths below source."""
    for name in os.listdir(source + "/" + below):
        if name.startswith("."):
            continue
        path = below + name
        if os.path.isdir(source + "/" + path):
            if recursive:
                collect_below(source, path + "/", recursive, found)
        elif os.path.isfile(source + "/" + path):
            found.append(path)


def list_files(options: Options, ignore_case: bool) -> list[str]:
    """The files that a run deals with, in this order."""
    listed: set[str] = set()
    result: list[str] = []
    for source in options.sources:
        found: list[str] = []
        collect_below(source, "", options.recursive, found)
        for below in sorted(found):
            path = source + "/" + below
            name = os.path.basename(path)
            if path in listed or path.startswith(options.target + "/"):
                continue
            if options.only and not matches_any(name, options.only, ignore_case):
                continue
            if matches_any(name, options.skip, ignore_case):
                continue
            listed.add(path)
            result.append(path)
    return result


class Run:
    """A run, or with the command plan only what it would do."""

    def __init__(self, options: Options, rules: Rules) -> None:
        self.options: Options = options
        self.rules: Rules = rules
        self.clash: str = options.on_clash if options.on_clash != "" else rules.clash
        self.dry_run: bool = options.command == "plan"
        self.tree: FileTree = FileTree(self.dry_run)
        self.number: int = 0 if self.dry_run else next_run_number(options.journal)
        self.moved: int = 0
        self.copied: int = 0
        self.deleted: int = 0
        self.duplicates: int = 0
        self.skipped: int = 0
        self.left: int = 0

    def report(self, line: str) -> None:
        if not self.options.quiet:
            print(line)

    def record(self, kind: str, path: str, dest: str) -> None:
        if not self.dry_run:
            append_to_journal(self.options.journal, Change(self.number, kind, path, dest))

    def summary(self) -> str:
        parts = [
            "moved " + str(self.moved),
            "copied " + str(self.copied),
            "deleted " + str(self.deleted),
            "duplicates " + str(self.duplicates),
            "skipped " + str(self.skipped),
            "left " + str(self.left),
        ]
        return ", ".join(parts)

    def deal_with(self, path: str) -> bool:
        """Do what the rules say with a file; False if the run has to stop."""
        rule = self.rules.find(path)
        if rule is None or rule.action == "keep":
            self.left += 1
            return True
        rule.used += 1
        if rule.action == "delete":
            self.tree.delete(path)
            self.deleted += 1
            self.record("delete", path, "-")
            self.report("delete " + path)
            return True
        dest = target_path(path, rule, self.options.target)
        if self.tree.is_folder(dest) or self.tree.is_blocked(dest):
            self.report("stop " + path + ": " + dest)
            return False
        if self.tree.is_file(dest):
            self.settle_clash(path, dest, rule.action)
        else:
            self.transfer(path, dest, rule.action, "->")
        return True

    def settle_clash(self, path: str, dest: str, action: str) -> None:
        """Deal with a file whose target exists as a file."""
        drop = self.options.drop_duplicates and action == "move"
        if drop and self.tree.have_same_contents(path, dest):
            self.tree.delete(path)
            self.duplicates += 1
            self.record("duplicate", path, dest)
            self.report("duplicate " + path + " = " + dest)
        elif self.clash == "skip":
            self.skipped += 1
            self.report("skip " + path + ": " + dest)
        elif self.clash == "replace":
            self.transfer(path, dest, action, "=>")
        else:
            self.transfer(path, self.numbered(dest), action, "->")

    def numbered(self, dest: str) -> str:
        """The first of the numbered variants of dest that does not exist."""
        name_start = dest.rfind("/") + 1
        split = name_start + ending_start(dest[name_start:])
        number = 1
        while self.tree.exists(dest[:split] + "-" + str(number) + dest[split:]):
            number += 1
        return dest[:split] + "-" + str(number) + dest[split:]

    def transfer(self, path: str, dest: str, action: str, arrow: str) -> None:
        if action == "copy":
            self.tree.copy(path, dest)
            self.copied += 1
        else:
            self.tree.move(path, dest)
            self.moved += 1
        self.record(action, path, dest)
        self.report(action + " " + path + " " + arrow + " " + dest)


def run_files(options: Options) -> int:
    rules = read_rules(options.rules)
    for source in options.sources:
        if not os.path.isdir(source):
            raise FilerError("not a folder: " + source)
    if os.path.exists(options.target) and not os.path.isdir(options.target):
        raise FilerError("not a folder: " + options.target)
    run = Run(options, rules)
    status = 0
    for path in list_files(options, rules.ignore_case):
        if not run.deal_with(path):
            status = 1
            break
    print(run.summary())
    return status


# --- undo -----------------------------------------------------------------


def take_back(change: Change, tree: FileTree) -> bool:
    """Undo a move, copy or duplicate; False if that is not possible."""
    if not tree.is_file(change.dest):
        return False
    if change.kind == "copy":
        tree.delete(change.dest)
        return True
    if tree.exists(change.path) or tree.is_blocked(change.path):
        return False
    if change.kind == "move":
        tree.move(change.dest, change.path)
    else:
        tree.copy(change.dest, change.path)
    return True


def undo(options: Options) -> int:
    if not os.path.isfile(options.journal):
        raise FilerError("no journal " + options.journal)
    changes = read_journal(options.journal)
    steps = max(options.steps, 1)
    tree = FileTree(False)
    runs = 0
    undone = 0
    lost = 0
    failed = 0
    last_run = -1
    while changes:
        change = changes[-1]
        if change.run != last_run:
            if runs == steps and not options.all:
                break
            runs += 1
            last_run = change.run
        changes.pop()
        if change.kind == "delete":
            lost += 1
            print("lost " + change.path)
        elif not take_back(change, tree):
            failed += 1
            print("failed " + change.path)
        else:
            undone += 1
            if change.kind == "copy":
                print("removed " + change.dest)
            else:
                print("restored " + change.path)
    replace_journal(options.journal, changes)
    counts = "undone " + str(undone) + ", lost " + str(lost) + ", failed " + str(failed)
    print("runs " + str(runs) + ", " + counts)
    return 1 if failed > 0 else 0


def main() -> int:
    try:
        options = parse_args(sys.argv[1:])
        if options.command == "undo":
            return undo(options)
        return run_files(options)
    except UsageError as error:
        print("filer: " + str(error), file=sys.stderr)
        print(USAGE, file=sys.stderr)
        return 2
    except (FilerError, OSError, UnicodeDecodeError) as error:
        print("filer: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
