"""filer - sort files into folders by rules, with a journal and undo.

A run has two phases. First every change is planned against a Tree, which shows the files as they
will be after the changes planned so far while the disk stays as it is. Then the planned changes
are carried out and written to the journal. "plan" is a run without the second phase.
"""

import os
import sys

DEFAULT_RULES = "filer.ini"
DEFAULT_JOURNAL = "filer.log"

CLASH_MODES = ["number", "skip", "replace"]
ACTIONS = ["move", "copy", "delete", "keep"]
PLACEHOLDERS = ["name", "stem", "ext", "type", "parent", "rule", "count"]
NAMING_PLACEHOLDERS = ["{name}", "{stem}", "{count}"]
SETTING_KEYS = ["clash", "ignore-case", "default"]
RULE_KEYS = ["match", "action", "folder", "rename", "min-size", "max-size"]

SECTION_CHARACTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_"
DIGITS = "0123456789"


class UsageError(Exception):
    """The command line is wrong (exit status 2)."""


class FilerError(Exception):
    """The command cannot be carried out (exit status 1)."""


# ---------------------------------------------------------------- small helpers


def consists_of(text: str, characters: str) -> bool:
    """Tell whether text is not empty and has only the given characters."""
    for character in text:
        if character not in characters:
            return False
    return text != ""


def split_extension(name: str) -> tuple[str, str]:
    """Split a file name into {stem} and {ext}."""
    dot = name.rfind(".")
    if dot <= 0:
        return name, ""
    return name[:dot], name[dot:]


def folders_above(path: str) -> list[str]:
    """All folders on the way to path, the outermost first."""
    folders: list[str] = []
    for position, character in enumerate(path):
        if character == "/" and position > 0:
            folders.append(path[:position])
    return folders


def make_folder_for(path: str) -> None:
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)


def read_bytes(path: str) -> bytes:
    with open(path, "rb") as file:
        return file.read()


def copy_file(path: str, target: str) -> None:
    with open(target, "wb") as file:
        file.write(read_bytes(path))


def move_file(path: str, target: str) -> None:
    """Move a file, replacing target if it exists."""
    try:
        os.replace(path, target)
    except OSError:  # for instance if target is on another file system
        copy_file(path, target)
        os.remove(path)


def same_contents(first: str, second: str) -> bool:
    if os.path.getsize(first) != os.path.getsize(second):
        return False
    return read_bytes(first) == read_bytes(second)


def glob_matches(glob: str, name: str) -> bool:
    """Match the whole name against a glob in which only "*" and "?" are special."""
    g = 0
    n = 0
    star = -1  # position of the last "*" seen
    resume = 0  # where the name goes on if that "*" takes one character more
    while n < len(name):
        if g < len(glob) and glob[g] == "*":
            star = g
            resume = n
            g += 1
        elif g < len(glob) and (glob[g] == "?" or glob[g] == name[n]):
            g += 1
            n += 1
        elif star >= 0:
            resume += 1
            n = resume
            g = star + 1
        else:
            return False
    while g < len(glob) and glob[g] == "*":
        g += 1
    return g == len(glob)


def any_glob_matches(globs: list[str], name: str, ignore_case: bool) -> bool:
    for glob in globs:
        if ignore_case:
            if glob_matches(glob.lower(), name.lower()):
                return True
        elif glob_matches(glob, name):
            return True
    return False


# ---------------------------------------------------------------- command line


class Options:
    """The command line."""

    def __init__(self) -> None:
        self.rules_path = DEFAULT_RULES
        self.journal_path = DEFAULT_JOURNAL
        self.command = ""
        # run and plan
        self.sources: list[str] = []
        self.target = ""
        self.recursive = False
        self.only: list[str] = []
        self.skip: list[str] = []
        self.clash = ""  # empty: as the rules file says
        self.drop_duplicates = False
        self.quiet = False
        # undo
        self.steps = 1
        self.all_steps = False


def option_value(args: list[str], position: int) -> str:
    """The value of the option at position."""
    if position + 1 >= len(args) or args[position + 1].startswith("-"):
        raise UsageError("missing value for " + args[position])
    return args[position + 1]


def parse_command_line(args: list[str]) -> Options:
    options = Options()
    position = 0
    while position < len(args) and args[position].startswith("-"):
        if args[position] == "--rules":
            options.rules_path = option_value(args, position)
        elif args[position] == "--journal":
            options.journal_path = option_value(args, position)
        else:
            raise UsageError("unknown option " + args[position])
        position += 2
    if position >= len(args):
        raise UsageError("no command")
    options.command = args[position]
    rest = args[position + 1 :]
    if options.command == "run" or options.command == "plan":
        parse_run_arguments(rest, options)
    elif options.command == "undo":
        parse_undo_arguments(rest, options)
    else:
        raise UsageError("unknown command " + options.command)
    return options


def parse_run_arguments(args: list[str], options: Options) -> None:
    has_target = False
    sources_end = -1  # position behind the last SOURCE seen
    position = 0
    while position < len(args):
        word = args[position]
        if not word.startswith("-"):
            if sources_end >= 0 and sources_end != position:
                raise UsageError("superfluous argument " + word)
            options.sources.append(word)
            position += 1
            sources_end = position
            continue
        if word == "--recursive":
            options.recursive = True
            position += 1
            continue
        if word == "--drop-duplicates":
            options.drop_duplicates = True
            position += 1
            continue
        if word == "--quiet":
            options.quiet = True
            position += 1
            continue
        if word not in ["--into", "--only", "--skip", "--on-clash"]:
            raise UsageError("unknown option " + word)
        value = option_value(args, position)
        if word == "--into":
            options.target = value
            has_target = True
        elif word == "--only":
            options.only.append(value)
        elif word == "--skip":
            options.skip.append(value)
        else:
            if value not in CLASH_MODES:
                raise UsageError("unknown mode " + value)
            options.clash = value
        position += 2
    if len(options.sources) == 0:
        raise UsageError("no SOURCE")
    if not has_target:
        raise UsageError("--into is missing")


def parse_undo_arguments(args: list[str], options: Options) -> None:
    has_steps = False
    position = 0
    while position < len(args):
        word = args[position]
        if word == "--all":
            options.all_steps = True
            position += 1
        elif word == "--steps":
            value = option_value(args, position)
            if not consists_of(value, DIGITS) or int(value) < 1:
                raise UsageError("--steps needs a whole number of at least 1")
            options.steps = int(value)
            has_steps = True
            position += 2
        elif word.startswith("-"):
            raise UsageError("unknown option " + word)
        else:
            raise UsageError("superfluous argument " + word)
    if has_steps and options.all_steps:
        raise UsageError("--steps and --all exclude each other")


# ---------------------------------------------------------------- rules file


class Rule:
    """One rule; used counts the files it has been used for in this run."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.globs: list[str] = []
        self.action = "move"
        self.folder = ""
        self.rename = "{name}"
        self.min_size = 0
        self.max_size = -1  # below 0: no limit
        self.used = 0

    def fits(self, name: str, size: int, ignore_case: bool) -> bool:
        if size < self.min_size:
            return False
        if self.max_size >= 0 and size > self.max_size:
            return False
        return any_glob_matches(self.globs, name, ignore_case)


class RuleBook:
    """The contents of a rules file. The setting "default" is the last rule."""

    def __init__(self) -> None:
        self.clash = "number"
        self.ignore_case = False
        self.rules: list[Rule] = []

    def rule_for(self, name: str, size: int) -> int:
        """The index of the rule for a file, or -1."""
        for index, rule in enumerate(self.rules):
            if rule.fits(name, size, self.ignore_case):
                return index
        return -1


def check_template(text: str) -> None:
    """Check that braces are used only for placeholders."""
    position = 0
    while position < len(text):
        if text[position] == "}":
            raise FilerError('"}" outside a placeholder')
        if text[position] == "{":
            end = text.find("}", position)
            if end < 0 or text[position + 1 : end] not in PLACEHOLDERS:
                raise FilerError('"{" outside a placeholder')
            position = end
        position += 1


def checked_folder(value: str) -> str:
    check_template(value)
    if value.startswith("/"):
        raise FilerError("folder begins with /")
    for part in value.split("/"):
        if part == "." or part == "..":
            raise FilerError('folder has a part "." or ".."')
    return value


def checked_rename(value: str) -> str:
    check_template(value)
    if "/" in value:
        raise FilerError("rename contains /")
    for placeholder in NAMING_PLACEHOLDERS:
        if placeholder in value:
            return value
    raise FilerError("rename has none of {name}, {stem} and {count}")


def checked_globs(value: str) -> list[str]:
    globs: list[str] = []
    for part in value.split(","):
        glob = part.strip(" ")
        if glob == "":
            raise FilerError("empty GLOB")
        globs.append(glob)
    return globs


def checked_size(value: str) -> int:
    if not consists_of(value, DIGITS):
        raise FilerError("size is not a whole number")
    return int(value)


def checked_word(value: str, allowed: list[str]) -> str:
    if value not in allowed:
        raise FilerError("unknown value " + value)
    return value


class RulesParser:
    """Reads the lines of a rules file into a RuleBook."""

    def __init__(self) -> None:
        self.book = RuleBook()
        self.section = ""  # header of the current section, empty before the first
        self.sections: list[str] = []
        self.keys: list[str] = []  # keys seen in the current section
        self.has_default = False
        self.default_folder = ""

    def parse(self, text: str) -> RuleBook:
        for number, raw in enumerate(text.split("\n")):
            line = raw.strip(" ")
            if line == "" or line.startswith("#") or line.startswith(";"):
                continue
            try:
                self.parse_line(line)
            except FilerError as error:
                raise FilerError("line " + str(number + 1) + ": " + str(error))
        for rule in self.book.rules:
            if len(rule.globs) == 0:
                raise FilerError("rule " + rule.name + " has no match")
        if self.has_default:
            last = Rule("default")
            last.globs.append("*")
            last.folder = self.default_folder
            self.book.rules.append(last)
        return self.book

    def parse_line(self, line: str) -> None:
        if line.startswith("[") and line.endswith("]"):
            self.begin_section(line)
            return
        equals = line.find("=")
        if equals < 0:
            raise FilerError("neither a section nor KEY = VALUE")
        if self.section == "":
            raise FilerError("KEY = VALUE before the first section")
        key = line[:equals].strip(" ")
        value = line[equals + 1 :].strip(" ")
        if key in self.keys:
            raise FilerError("key given twice: " + key)
        self.keys.append(key)
        if self.section == "[settings]":
            self.set_setting(key, value)
        else:
            self.set_rule_key(self.book.rules[-1], key, value)

    def begin_section(self, header: str) -> None:
        if header in self.sections:
            raise FilerError("section given twice: " + header)
        if header != "[settings]":
            name = header[6:-1]
            if not header.startswith("[rule ") or not consists_of(name, SECTION_CHARACTERS):
                raise FilerError("unknown section " + header)
            self.book.rules.append(Rule(name))
        self.sections.append(header)
        self.section = header
        self.keys = []

    def set_setting(self, key: str, value: str) -> None:
        if key not in SETTING_KEYS:
            raise FilerError("unknown setting " + key)
        if key == "clash":
            self.book.clash = checked_word(value, CLASH_MODES)
        elif key == "ignore-case":
            self.book.ignore_case = checked_word(value, ["yes", "no"]) == "yes"
        else:
            self.default_folder = checked_folder(value)
            self.has_default = True

    def set_rule_key(self, rule: Rule, key: str, value: str) -> None:
        if key not in RULE_KEYS:
            raise FilerError("unknown key " + key)
        if key == "match":
            rule.globs = checked_globs(value)
        elif key == "action":
            rule.action = checked_word(value, ACTIONS)
        elif key == "folder":
            rule.folder = checked_folder(value)
        elif key == "rename":
            rule.rename = checked_rename(value)
        elif key == "min-size":
            rule.min_size = checked_size(value)
        else:
            rule.max_size = checked_size(value)


def read_rules(path: str) -> RuleBook:
    try:
        text = read_bytes(path).decode("utf-8")
    except (OSError, ValueError):
        raise FilerError("cannot read the rules file " + path)
    try:
        return RulesParser().parse(text)
    except FilerError as error:
        raise FilerError(path + ": " + str(error))


# ---------------------------------------------------------------- targets


def placeholder_value(key: str, path: str, rule: Rule) -> str:
    """The text of a placeholder for the file at path."""
    name = os.path.basename(path)
    stem, extension = split_extension(name)
    if key == "name":
        return name
    if key == "stem":
        return stem
    if key == "ext":
        return extension
    if key == "type":
        kind = extension[1:].lower()
        return kind if kind != "" else "none"
    if key == "parent":
        return os.path.basename(os.path.dirname(path))
    if key == "rule":
        return rule.name
    count = str(rule.used)
    while len(count) < 3:
        count = "0" + count
    return count


def fill_template(text: str, path: str, rule: Rule) -> str:
    """Replace the placeholders of a checked FOLDER or TEXT."""
    result = ""
    position = 0
    while position < len(text):
        if text[position] == "{":
            end = text.find("}", position)
            result += placeholder_value(text[position + 1 : end], path, rule)
            position = end + 1
        else:
            result += text[position]
            position += 1
    return result


def destination(target: str, path: str, rule: Rule) -> str:
    """Where the rule puts the file at path: TARGET/folder/new name."""
    result = target
    for part in fill_template(rule.folder, path, rule).split("/"):
        if part != "":
            result += "/" + part
    return result + "/" + fill_template(rule.rename, path, rule)


# ---------------------------------------------------------------- planning


class Change:
    """A change of the files; kind is move, copy, delete or duplicate, target "-" for delete."""

    def __init__(self, kind: str, path: str, target: str) -> None:
        self.kind = kind
        self.path = path
        self.target = target


class Tree:
    """The files as they will be after the planned changes; the disk stays as it is."""

    def __init__(self) -> None:
        # For files that are changed: the file on disk that has the contents, empty if deleted.
        self.origins: dict[str, str] = {}
        self.new_folders: set[str] = set()

    def is_file(self, path: str) -> bool:
        if path in self.origins:
            return self.origins[path] != ""
        return os.path.isfile(path)

    def is_folder(self, path: str) -> bool:
        return path in self.new_folders or os.path.isdir(path)

    def exists(self, path: str) -> bool:
        return self.is_file(path) or self.is_folder(path)

    def origin(self, path: str) -> str:
        """The file on disk that has the contents of the file at path."""
        if path in self.origins:
            return self.origins[path]
        return path

    def is_blocked(self, path: str) -> bool:
        """Tell whether no file can be put at path because of a folder or a file in the way."""
        if self.is_folder(path):
            return True
        for folder in folders_above(path):
            if self.is_file(folder):
                return True
        return False

    def apply(self, change: Change) -> None:
        if change.kind == "move" or change.kind == "copy":
            for folder in folders_above(change.target):
                self.new_folders.add(folder)
            self.origins[change.target] = self.origin(change.path)
        if change.kind != "copy":
            self.origins[change.path] = ""


class Planner:
    """Decides what happens to each file and collects changes, output and totals."""

    def __init__(self, options: Options, book: RuleBook) -> None:
        self.target = options.target
        self.drop_duplicates = options.drop_duplicates
        self.clash = options.clash if options.clash != "" else book.clash
        self.book = book
        self.tree = Tree()
        self.changes: list[Change] = []
        self.lines: list[str] = []
        self.skipped = 0
        self.left = 0
        self.stopped = False

    def plan(self, paths: list[str]) -> None:
        for path in paths:
            self.plan_file(path)
            if self.stopped:
                return

    def plan_file(self, path: str) -> None:
        index = self.book.rule_for(os.path.basename(path), os.path.getsize(path))
        if index < 0:
            self.left += 1
            return
        rule = self.book.rules[index]
        rule.used += 1
        if rule.action == "keep":
            self.left += 1
        elif rule.action == "delete":
            self.add_change("delete", path, "-", "delete " + path)
        else:
            self.plan_transfer(path, rule)

    def plan_transfer(self, path: str, rule: Rule) -> None:
        """Plan a move or copy."""
        target = destination(self.target, path, rule)
        action = rule.action
        if self.tree.is_blocked(target):
            self.lines.append("stop " + path + ": " + target)
            self.stopped = True
        elif not self.tree.is_file(target):
            self.add_change(action, path, target, action + " " + path + " -> " + target)
        elif self.drop_duplicates and action == "move" and self.is_duplicate(path, target):
            self.add_change("duplicate", path, target, "duplicate " + path + " = " + target)
        elif self.clash == "skip":
            self.lines.append("skip " + path + ": " + target)
            self.skipped += 1
        elif self.clash == "number":
            free = self.numbered(target)
            self.add_change(action, path, free, action + " " + path + " -> " + free)
        else:
            self.add_change(action, path, target, action + " " + path + " => " + target)

    def is_duplicate(self, path: str, target: str) -> bool:
        return same_contents(self.tree.origin(path), self.tree.origin(target))

    def numbered(self, target: str) -> str:
        """The first of the numbered names for target that is free."""
        folder = os.path.dirname(target)
        stem, extension = split_extension(os.path.basename(target))
        number = 1
        while True:
            candidate = folder + "/" + stem + "-" + str(number) + extension
            if not self.tree.exists(candidate):
                return candidate
            number += 1

    def add_change(self, kind: str, path: str, target: str, line: str) -> None:
        change = Change(kind, path, target)
        self.tree.apply(change)
        self.changes.append(change)
        self.lines.append(line)

    def count(self, kind: str) -> int:
        total = 0
        for change in self.changes:
            if change.kind == kind:
                total += 1
        return total

    def summary(self) -> str:
        return (
            f"moved {self.count('move')}, copied {self.count('copy')}, "
            f"deleted {self.count('delete')}, duplicates {self.count('duplicate')}, "
            f"skipped {self.skipped}, left {self.left}"
        )


# ---------------------------------------------------------------- run and plan


def files_below(folder: str, prefix: str, recursive: bool) -> list[str]:
    """The files in folder that are not hidden, each path relative and preceded by prefix."""
    found: list[str] = []
    for name in os.listdir(folder):
        if name.startswith("."):
            continue
        path = folder + "/" + name
        if os.path.isdir(path):
            if recursive:
                found.extend(files_below(path, prefix + name + "/", recursive))
        elif os.path.isfile(path):
            found.append(prefix + name)
    return found


def list_files(options: Options, ignore_case: bool) -> list[str]:
    """The files that a run deals with, in order."""
    paths: list[str] = []
    seen: set[str] = set()
    for source in options.sources:
        for relative in sorted(files_below(source, "", options.recursive)):
            path = source + "/" + relative
            name = os.path.basename(path)
            if path in seen or path.startswith(options.target + "/"):
                continue
            if len(options.only) > 0 and not any_glob_matches(options.only, name, ignore_case):
                continue
            if any_glob_matches(options.skip, name, ignore_case):
                continue
            seen.add(path)
            paths.append(path)
    return paths


def carry_out(change: Change) -> None:
    if change.kind == "move":
        make_folder_for(change.target)
        move_file(change.path, change.target)
    elif change.kind == "copy":
        make_folder_for(change.target)
        copy_file(change.path, change.target)
    else:
        os.remove(change.path)


def run(options: Options) -> int:
    """The commands run and plan."""
    book = read_rules(options.rules_path)
    for source in options.sources:
        if not os.path.isdir(source):
            raise FilerError("not a folder: " + source)
    if os.path.isfile(options.target):
        raise FilerError("the target is a file: " + options.target)

    planner = Planner(options, book)
    planner.plan(list_files(options, book.ignore_case))

    if options.command == "run" and len(planner.changes) > 0:
        run_number = next_run_number(read_journal(options.journal_path))
        done: list[str] = []
        try:
            for change in planner.changes:
                carry_out(change)
                done.append(journal_line(run_number, change))
        finally:
            append_journal(options.journal_path, done)

    if not options.quiet:
        for line in planner.lines:
            print(line)
    print(planner.summary())
    return 1 if planner.stopped else 0


# ---------------------------------------------------------------- journal


def journal_line(run_number: int, change: Change) -> str:
    return str(run_number) + "\t" + change.kind + "\t" + change.path + "\t" + change.target


def read_journal(path: str) -> list[str]:
    """The lines of the journal, none if there is no journal."""
    if not os.path.isfile(path):
        return []
    lines: list[str] = []
    for line in read_bytes(path).decode("utf-8").split("\n"):
        if line != "":
            lines.append(line)
    return lines


def run_number_of(line: str) -> int:
    return int(line.split("\t")[0])


def next_run_number(lines: list[str]) -> int:
    if len(lines) == 0:
        return 1
    return run_number_of(lines[-1]) + 1


def append_journal(path: str, lines: list[str]) -> None:
    make_folder_for(path)
    with open(path, "a", encoding="utf-8") as file:
        for line in lines:
            file.write(line + "\n")


def replace_journal(path: str, lines: list[str]) -> None:
    """Write the remaining lines; a journal without lines is deleted."""
    if len(lines) == 0:
        os.remove(path)
        return
    with open(path, "w", encoding="utf-8") as file:
        for line in lines:
            file.write(line + "\n")


# ---------------------------------------------------------------- undo


def can_restore(path: str) -> bool:
    """Tell whether nothing is at path and nothing prevents a file there."""
    if os.path.exists(path):
        return False
    for folder in folders_above(path):
        if os.path.isfile(folder):
            return False
    return True


def take_back(kind: str, path: str, target: str) -> str:
    """Take back one change; the result is the first word of the line to print."""
    if kind == "delete":
        return "lost"
    if not os.path.isfile(target):
        return "failed"
    if kind == "copy":
        os.remove(target)
        return "removed"
    if not can_restore(path):
        return "failed"
    make_folder_for(path)
    if kind == "move":
        move_file(target, path)
    else:
        copy_file(target, path)
    return "restored"


def undo(options: Options) -> int:
    if not os.path.isfile(options.journal_path):
        raise FilerError("no journal " + options.journal_path)
    lines = read_journal(options.journal_path)

    output: list[str] = []
    runs = 0
    undone = 0
    lost = 0
    failed = 0
    last_run = -1
    while len(lines) > 0:
        fields = lines[-1].split("\t")
        run_number = int(fields[0])
        if run_number != last_run:
            if not options.all_steps and runs == options.steps:
                break
            runs += 1
            last_run = run_number
        path = fields[2]
        target = fields[3]
        result = take_back(fields[1], path, target)
        if result == "lost":
            lost += 1
        elif result == "failed":
            failed += 1
        else:
            undone += 1
        output.append(result + " " + (target if result == "removed" else path))
        lines.pop()
    replace_journal(options.journal_path, lines)

    for line in output:
        print(line)
    print(f"runs {runs}, undone {undone}, lost {lost}, failed {failed}")
    return 1 if failed > 0 else 0


# ---------------------------------------------------------------- main


def main(args: list[str]) -> int:
    try:
        options = parse_command_line(args)
        if options.command == "undo":
            return undo(options)
        return run(options)
    except UsageError as error:
        print("filer: " + str(error), file=sys.stderr)
        return 2
    except (FilerError, OSError) as error:
        print("filer: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
