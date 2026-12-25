"""logwatch.py - watch growing log files and raise alerts."""

import json
import os
import sys
from dataclasses import dataclass, field
from typing import Optional

DIGITS = "0123456789"
NAME_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ" + DIGITS + "-_"
LEVELS = ["DEBUG", "INFO", "WARN", "ERROR", "FATAL"]  # from low to high
GROUP_KINDS = ["all", "source", "level", "file"]
MONTH_DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
CSV_HEADER = "time,rule,group,hits,place,level,source,message"


class LogwatchError(Exception):
    """An error that ends the program with status 2."""


# ---------------------------------------------------------------- general helpers


def consists_of(text: str, allowed: str) -> bool:
    """True if text is not empty and has only allowed characters."""
    for char in text:
        if char not in allowed:
            return False
    return text != ""


def fits(pattern: str, text: str) -> bool:
    """True if the pattern with * and ? fits the whole text."""
    p = 0
    t = 0
    star = -1  # place of the last "*" in the pattern
    resume = 0  # where the text after that "*" is tried next
    while t < len(text):
        if p < len(pattern) and pattern[p] == "*":
            star = p
            resume = t
            p += 1
        elif p < len(pattern) and (pattern[p] == "?" or pattern[p] == text[t]):
            p += 1
            t += 1
        elif star >= 0:
            resume += 1
            t = resume
            p = star + 1
        else:
            return False
    while p < len(pattern) and pattern[p] == "*":
        p += 1
    return p == len(pattern)


def read_file(path: str) -> str:
    with open(path, "r", newline="") as stream:
        return stream.read()


def write_file(path: str, text: str, mode: str) -> None:
    """Write a file, or add to it with mode "a"; create the folders it needs."""
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)
    with open(path, mode, newline="") as stream:
        stream.write(text)


def check_place(path: str) -> None:
    """Make sure that a file can be written at path."""
    if path == "" or os.path.isdir(path):
        raise LogwatchError("is a folder: " + path)
    folder = os.path.dirname(path)
    while folder != "" and not os.path.exists(folder):
        folder = os.path.dirname(folder)
    if folder != "" and not os.path.isdir(folder):
        raise LogwatchError("not a folder: " + folder)


# ---------------------------------------------------------------- times


@dataclass
class Moment:
    text: str  # YYYY-MM-DD HH:MM:SS
    seconds: int  # since the beginning of year 1


def is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def days_before(year: int, month: int) -> int:
    """Number of days from the beginning of year 1 to the beginning of a month."""
    past = year - 1
    days = past * 365 + past // 4 - past // 100 + past // 400
    for index in range(month - 1):
        days += MONTH_DAYS[index]
    if month > 2 and is_leap(year):
        days += 1
    return days


def parse_moment(text: str) -> Optional[Moment]:
    """The moment written as YYYY-MM-DD HH:MM:SS, None if it is not a real one."""
    if len(text) != 19 or text[4] + text[7] + text[10] + text[13] + text[16] != "-- ::":
        return None
    parts = [text[:4], text[5:7], text[8:10], text[11:13], text[14:16], text[17:]]
    if not consists_of("".join(parts), DIGITS):
        return None
    year, month, day = int(parts[0]), int(parts[1]), int(parts[2])
    hour, minute, second = int(parts[3]), int(parts[4]), int(parts[5])
    if year < 1 or month < 1 or month > 12 or hour > 23 or minute > 59 or second > 59:
        return None
    month_days = 29 if month == 2 and is_leap(year) else MONTH_DAYS[month - 1]
    if day < 1 or day > month_days:
        return None
    days = days_before(year, month) + day - 1
    return Moment(text, days * 86400 + hour * 3600 + minute * 60 + second)


# ---------------------------------------------------------------- command line


@dataclass
class Options:
    command: str
    arguments: list[str]
    state: str = "logwatch.json"
    names: list[str] = field(default_factory=list)
    alerts: Optional[str] = None
    format: str = "text"
    from_end: bool = False
    fail: bool = False
    rules: bool = False


def allowed_options(command: str) -> list[str]:
    if command == "scan":
        return ["--state", "--name", "--alerts", "--format", "--from-end", "--fail"]
    if command == "forget":
        return ["--state", "--rules"]
    if command == "status":
        return ["--state"]
    raise LogwatchError("unknown command: " + command)


def parse_arguments(args: list[str]) -> Options:
    if not args:
        raise LogwatchError("usage: logwatch.py scan|forget|status ...")
    allowed = allowed_options(args[0])
    index = 1
    while index < len(args) and not args[index].startswith("--"):
        index += 1
    options = Options(args[0], args[1:index])
    while index < len(args):
        option = args[index]
        index += 1
        if option not in allowed:
            raise LogwatchError("unknown option: " + option)
        if option == "--from-end":
            options.from_end = True
        elif option == "--fail":
            options.fail = True
        elif option == "--rules":
            options.rules = True
        else:
            if index == len(args):
                raise LogwatchError("missing value after " + option)
            set_value(options, option, args[index])
            index += 1
    check_arguments(options)
    return options


def set_value(options: Options, option: str, value: str) -> None:
    if option == "--state":
        options.state = value
    elif option == "--name":
        options.names.append(value)
    elif option == "--alerts":
        options.alerts = value
    else:
        options.format = value


def check_arguments(options: Options) -> None:
    count = len(options.arguments)
    if options.command == "scan" and count < 2:
        raise LogwatchError("scan needs RULES and LOG")
    if options.command == "status" and count > 0:
        raise LogwatchError("status has no arguments")
    if options.command == "forget" and count == 0 and not options.rules:
        raise LogwatchError("forget needs PATH or --rules")
    if options.format not in ("text", "csv"):
        raise LogwatchError("bad format: " + options.format)


# ---------------------------------------------------------------- rules


@dataclass
class Rule:
    name: str
    level: int = 0  # index in LEVELS
    source: str = "*"
    contains: list[str] = field(default_factory=list)
    excludes: list[str] = field(default_factory=list)
    count: int = 1
    within: int = 60
    pause: int = 0
    group: str = "all"


def parse_number(text: str, lowest: int) -> int:
    if not consists_of(text, DIGITS) or int(text) < lowest:
        raise LogwatchError("bad number in rules: " + text)
    return int(text)


def set_key(rule: Rule, key: str, value: str) -> None:
    if key == "level":
        if value not in LEVELS:
            raise LogwatchError("bad level in rules: " + value)
        rule.level = LEVELS.index(value)
    elif key == "source":
        rule.source = value
    elif key == "contains":
        rule.contains.append(value)
    elif key == "not":
        rule.excludes.append(value)
    elif key == "count":
        rule.count = parse_number(value, 1)
    elif key == "within":
        rule.within = parse_number(value, 1)
    elif key == "pause":
        rule.pause = parse_number(value, 0)
    elif key == "group":
        if value not in GROUP_KINDS:
            raise LogwatchError("bad group in rules: " + value)
        rule.group = value
    else:
        raise LogwatchError("unknown key in rules: " + key)


def parse_rules(text: str) -> list[Rule]:
    rules: list[Rule] = []
    names: list[str] = []
    used_keys: list[str] = []  # keys of the current rule
    for raw in text.split("\n"):
        line = raw.strip(" ")
        if line == "" or line.startswith("#"):
            continue
        if line.startswith("["):
            name = line[1:-1]
            if not line.endswith("]") or not consists_of(name, NAME_CHARS) or name in names:
                raise LogwatchError("bad rule name: " + line)
            rules.append(Rule(name))
            names.append(name)
            used_keys = []
            continue
        equals = line.find("=")
        if equals < 0 or not rules:
            raise LogwatchError("bad line in rules: " + line)
        key = line[:equals].strip(" ")
        value = line[equals + 1:].strip(" ")
        if value == "":
            raise LogwatchError("empty value in rules: " + line)
        if key in used_keys and key not in ("contains", "not"):
            raise LogwatchError("key occurs twice in a rule: " + key)
        used_keys.append(key)
        set_key(rules[-1], key, value)
    return rules


# ---------------------------------------------------------------- state


@dataclass
class FileState:
    bytes: int
    first: str
    lines: int


@dataclass
class GroupState:
    hits: list[Moment] = field(default_factory=list)
    last: Optional[Moment] = None


@dataclass
class State:
    files: dict[str, FileState] = field(default_factory=dict)
    rules: dict[str, dict[str, GroupState]] = field(default_factory=dict)


def stored_object(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise LogwatchError("bad state file: object expected")
    return value


def stored_text(value: object) -> str:
    if not isinstance(value, str):
        raise LogwatchError("bad state file: text expected")
    return value


def stored_number(value: object) -> int:
    if not isinstance(value, int):
        raise LogwatchError("bad state file: number expected")
    return value


def stored_moment(value: object) -> Moment:
    moment = parse_moment(stored_text(value))
    if moment is None:
        raise LogwatchError("bad state file: time expected")
    return moment


def parse_file_state(value: object) -> FileState:
    members = stored_object(value)
    return FileState(
        stored_number(members.get("bytes")),
        stored_text(members.get("first")),
        stored_number(members.get("lines")),
    )


def parse_group_state(value: object) -> GroupState:
    members = stored_object(value)
    group = GroupState()
    hits = members.get("hits")
    if not isinstance(hits, list):
        raise LogwatchError("bad state file: list expected")
    for hit in hits:
        group.hits.append(stored_moment(hit))
    last = members.get("last")
    if last is not None:
        group.last = stored_moment(last)
    return group


def load_state(path: str) -> State:
    state = State()
    if not os.path.exists(path):
        return state
    try:
        data = json.loads(read_file(path))
    except ValueError:
        raise LogwatchError("bad state file: no JSON")
    members = stored_object(data)
    if sorted(members) != ["files", "rules"]:
        raise LogwatchError("bad state file: files and rules expected")
    for file_path, file_value in stored_object(members["files"]).items():
        state.files[file_path] = parse_file_state(file_value)
    for rule, rule_value in stored_object(members["rules"]).items():
        groups: dict[str, GroupState] = {}
        for group, group_value in stored_object(rule_value).items():
            groups[group] = parse_group_state(group_value)
        state.rules[rule] = groups
    return state


def format_block(items: list[str], brackets: str, indent: str) -> str:
    """An object or a list in JSON, with every item on its own line."""
    if not items:
        return brackets
    inner = ",\n".join([indent + "  " + item for item in items])
    return brackets[0] + "\n" + inner + "\n" + indent + brackets[1]


def format_file_state(state: FileState, indent: str) -> str:
    items = [
        '"bytes": ' + str(state.bytes),
        '"first": ' + json.dumps(state.first),
        '"lines": ' + str(state.lines),
    ]
    return format_block(items, "{}", indent)


def format_group_state(group: GroupState, indent: str) -> str:
    hits = [json.dumps(hit.text) for hit in group.hits]
    last = "null" if group.last is None else json.dumps(group.last.text)
    items = ['"hits": ' + format_block(hits, "[]", indent + "  "), '"last": ' + last]
    return format_block(items, "{}", indent)


def format_state(state: State) -> str:
    files: list[str] = []
    for path in sorted(state.files):
        files.append(json.dumps(path) + ": " + format_file_state(state.files[path], " " * 4))
    rules: list[str] = []
    for rule in sorted(state.rules):
        groups: list[str] = []
        for name in sorted(state.rules[rule]):
            group = format_group_state(state.rules[rule][name], " " * 6)
            groups.append(json.dumps(name) + ": " + group)
        if groups:
            rules.append(json.dumps(rule) + ": " + format_block(groups, "{}", " " * 4))
    items = [
        '"files": ' + format_block(files, "{}", "  "),
        '"rules": ' + format_block(rules, "{}", "  "),
    ]
    return format_block(items, "{}", "") + "\n"


# ---------------------------------------------------------------- log files


@dataclass
class Entry:
    moment: Moment
    level: str
    source: str
    message: str
    path: str  # of the log file, also if the entry comes from the old file
    is_new: bool  # False for the rest of an old file
    line_number: int

    def sort_key(self) -> tuple[int, str, bool, int]:
        return (self.moment.seconds, self.path, self.is_new, self.line_number)

    def place(self) -> str:
        path = self.path if self.is_new else self.path + ".1"
        return path + ":" + str(self.line_number)


def parse_entry(line: str, path: str, is_new: bool, line_number: int) -> Optional[Entry]:
    """The entry in a line, None if the line has another form."""
    if len(line) < 20 or line[19] != " ":
        return None
    moment = parse_moment(line[:19])
    if moment is None:
        return None
    level_end = line.find(" ", 20)
    if level_end < 0 or line[20:level_end] not in LEVELS:
        return None
    source_end = line.find(":", level_end + 1)
    if source_end < 0 or line[source_end + 1:source_end + 2] != " ":
        return None
    source = line[level_end + 1:source_end]
    if source == "" or " " in source:
        return None
    message = line[source_end + 2:]
    return Entry(moment, line[20:level_end], source, message, path, is_new, line_number)


def find_logs(arguments: list[str], patterns: list[str]) -> list[str]:
    """The paths of all log files, sorted, each once."""
    paths: set[str] = set()
    for argument in arguments:
        path = os.path.normpath(argument)
        if argument != "" and os.path.isdir(path):
            add_logs_below(path, patterns, paths)
        elif argument != "" and os.path.exists(path):
            paths.add(path)
        else:
            raise LogwatchError("log not found: " + argument)
    return sorted(paths)


def add_logs_below(folder: str, patterns: list[str], paths: set[str]) -> None:
    for name in os.listdir(folder):
        path = os.path.normpath(os.path.join(folder, name))
        if os.path.isdir(path):
            add_logs_below(path, patterns, paths)
        elif any([fits(pattern, name) for pattern in patterns]):
            paths.add(path)


def continues(content: str, known: FileState) -> bool:
    """True if this is still the file of which a part was read."""
    return len(content) >= known.bytes and content.split("\n", 1)[0] == known.first


class LogReader:
    """Reads what is new in the log files and brings their states up to date."""

    def __init__(self, files: dict[str, FileState], from_end: bool) -> None:
        self.files = files
        self.from_end = from_end
        self.line_count = 0
        self.entries: list[Entry] = []

    def read(self, path: str) -> None:
        content = read_file(path)
        complete = content.rfind("\n") + 1  # length without an incomplete last line
        known = self.files.get(path)
        skipped_bytes = 0
        skipped_lines = 0
        if known is None:
            if self.from_end:
                skipped_bytes = complete
                skipped_lines = content.count("\n")
        elif continues(content, known):
            skipped_bytes = known.bytes
            skipped_lines = known.lines
        else:
            self.read_old_file(path, known)
        self.take_lines(content[skipped_bytes:complete], path, True, skipped_lines)
        if complete > 0:
            first = content.split("\n", 1)[0]
            self.files[path] = FileState(complete, first, content.count("\n"))
        elif path in self.files:
            del self.files[path]

    def read_old_file(self, path: str, known: FileState) -> None:
        """Read the rest of a file that has been replaced."""
        old_path = path + ".1"
        if not os.path.isfile(old_path):
            return
        content = read_file(old_path)
        if continues(content, known):
            self.take_lines(content[known.bytes:], path, False, known.lines)

    def take_lines(self, text: str, path: str, is_new: bool, lines_before: int) -> None:
        lines = text.split("\n")
        if lines[-1] == "":
            lines.pop()
        self.line_count += len(lines)
        number = lines_before
        for line in lines:
            number += 1
            entry = parse_entry(line, path, is_new, number)
            if entry is not None:
                self.entries.append(entry)


# ---------------------------------------------------------------- alerts


@dataclass
class Alert:
    rule: str
    group: str
    hits: int
    entry: Entry

    def as_text(self) -> str:
        entry = self.entry
        return (
            f"{entry.moment.text} {self.rule} {self.group} hits={self.hits} "
            f"{entry.place()} {entry.level} {entry.source}: {entry.message}"
        )

    def as_csv(self) -> str:
        entry = self.entry
        fields = [entry.moment.text, self.rule, self.group, str(self.hits), entry.place()]
        fields.extend([entry.level, entry.source, entry.message])
        return ",".join([csv_field(text) for text in fields])


def csv_field(text: str) -> str:
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def is_hit(rule: Rule, entry: Entry) -> bool:
    if LEVELS.index(entry.level) < rule.level or not fits(rule.source, entry.source):
        return False
    for text in rule.contains:
        if text not in entry.message:
            return False
    for text in rule.excludes:
        if text in entry.message:
            return False
    return True


def group_name(rule: Rule, entry: Entry) -> str:
    if rule.group == "source":
        return entry.source
    if rule.group == "level":
        return entry.level
    if rule.group == "file":
        return entry.path
    return "all"


def count_hit(rule: Rule, group: GroupState, moment: Moment) -> int:
    """Add a hit to its group; the result is the number of hits of an alert, 0 without one."""
    if rule.pause != 0 and group.last is not None:
        if moment.seconds < group.last.seconds + rule.pause:
            return 0
    group.hits.append(moment)
    oldest = moment.seconds - rule.within
    group.hits = [hit for hit in group.hits if hit.seconds > oldest]
    count = len(group.hits)
    if count < rule.count:
        return 0
    group.last = moment
    group.hits = []
    return count


def find_alerts(rules: list[Rule], entries: list[Entry], state: State) -> list[Alert]:
    """Send the entries through the rules; updates the groups in the state."""
    alerts: list[Alert] = []
    for entry in sorted(entries, key=lambda entry: entry.sort_key()):
        for rule in rules:
            if not is_hit(rule, entry):
                continue
            if rule.name not in state.rules:
                state.rules[rule.name] = {}
            groups = state.rules[rule.name]
            name = group_name(rule, entry)
            if name not in groups:
                groups[name] = GroupState()
            hits = count_hit(rule, groups[name], entry.moment)
            if hits > 0:
                alerts.append(Alert(rule.name, name, hits, entry))
    return alerts


def write_alerts(path: str, form: str, alerts: list[Alert]) -> None:
    """Add the alerts at the end of the file."""
    lines: list[str] = []
    if form == "csv":
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            lines.append(CSV_HEADER)
        lines.extend([alert.as_csv() for alert in alerts])
    else:
        lines.extend([alert.as_text() for alert in alerts])
    write_file(path, "\n".join(lines) + "\n", "a")


# ---------------------------------------------------------------- commands


def run_scan(options: Options, state: State) -> int:
    rules = parse_rules(read_file(options.arguments[0]))
    patterns = options.names if options.names else ["*.log"]
    paths = find_logs(options.arguments[1:], patterns)
    reader = LogReader(state.files, options.from_end)
    for path in paths:
        reader.read(path)
    rule_names = [rule.name for rule in rules]
    for name in list(state.rules):
        if name not in rule_names:
            del state.rules[name]
    alerts = find_alerts(rules, reader.entries, state)

    if options.alerts is not None and alerts:
        check_place(options.alerts)
        write_alerts(options.alerts, options.format, alerts)
    write_file(options.state, format_state(state), "w")
    for alert in alerts:
        print(alert.as_text())
    print(
        f"files: {len(paths)}, lines: {reader.line_count}, "
        f"entries: {len(reader.entries)}, alerts: {len(alerts)}"
    )
    return 1 if options.fail and alerts else 0


def is_below(path: str, folder: str) -> bool:
    if folder == ".":
        return not path.startswith("/") and not path.startswith("../")
    return path.startswith(folder.rstrip("/") + "/")


def run_forget(options: Options, state: State) -> int:
    forgotten: set[str] = set()
    for argument in options.arguments:
        wanted = os.path.normpath(argument)
        found = [path for path in state.files if path == wanted or is_below(path, wanted)]
        if argument == "" or not found:
            raise LogwatchError("not in the state: " + argument)
        forgotten.update(found)
    for path in forgotten:
        del state.files[path]
    if options.rules:
        state.rules = {}
    write_file(options.state, format_state(state), "w")
    print(f"forgot {len(forgotten)} files")
    return 0


def run_status(state: State) -> int:
    for path in sorted(state.files):
        known = state.files[path]
        print(f"file {path} lines={known.lines} bytes={known.bytes}")
    for rule in sorted(state.rules):
        for name in sorted(state.rules[rule]):
            group = state.rules[rule][name]
            last = "never" if group.last is None else group.last.text
            print(f"rule {rule} {name} hits={len(group.hits)} last={last}")
    return 0


def run(args: list[str]) -> int:
    options = parse_arguments(args)
    state = load_state(options.state)
    if options.command == "status":
        return run_status(state)
    check_place(options.state)
    if options.command == "forget":
        return run_forget(options, state)
    return run_scan(options, state)


def main() -> int:
    try:
        return run(sys.argv[1:])
    except LogwatchError as error:
        print("logwatch.py: " + str(error), file=sys.stderr)
    except OSError as error:
        print("logwatch.py: " + str(error), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
