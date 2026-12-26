"""logwatch.py - watch growing log files and raise alerts."""

import datetime
import json
import os
import re
import sys

LEVELS = ["DEBUG", "INFO", "WARN", "ERROR", "FATAL"]
GROUP_KINDS = ["all", "source", "level", "file"]
ALERT_COLUMNS = ["time", "rule", "group", "hits", "place", "level", "source", "message"]

ENTRY = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2})"
                   r" (DEBUG|INFO|WARN|ERROR|FATAL) ([^ :]+): (.*)")
RULE_LINE = re.compile(r"\[([A-Za-z0-9_-]+)\]")
DIGITS = re.compile(r"[0-9]+")

OLD_LOG_SUFFIX = ".1"
SECONDS_PER_DAY = 86400

EXIT_OK = 0
EXIT_ALERT = 1
EXIT_ERROR = 2


class LogwatchError(Exception):
    """Wrong usage or wrong input; nothing has been written."""


# ---------------------------------------------------------------- command line

FLAG = "flag"
VALUE = "value"
LIST = "list"

COMMON_OPTIONS: dict[str, str] = {"--state": VALUE}

COMMAND_OPTIONS: dict[str, dict[str, str]] = {
    "scan": {"--name": LIST, "--alerts": VALUE, "--format": VALUE, "--from-end": FLAG, "--fail": FLAG},
    "forget": {"--rules": FLAG},
    "status": {},
}


class CommandLine:
    """The arguments of a command and the values given for its options."""

    def __init__(self, command: str) -> None:
        self.command = command
        self.arguments: list[str] = []
        self.values: dict[str, list[str]] = {}

    def has(self, option: str) -> bool:
        return option in self.values

    def value(self, option: str, default: str) -> str:
        if option in self.values:
            return self.values[option][-1]
        return default

    def all_values(self, option: str) -> list[str]:
        if option in self.values:
            return self.values[option]
        return []


def parse_command_line(argv: list[str]) -> CommandLine:
    if not argv:
        raise LogwatchError("a command is missing")
    command = argv[0]
    if command not in COMMAND_OPTIONS:
        raise LogwatchError("unknown command " + command)
    line = CommandLine(command)
    position = 1
    while position < len(argv) and not argv[position].startswith("--"):
        line.arguments.append(argv[position])
        position += 1
    while position < len(argv):
        option = argv[position]
        position += 1
        kind = COMMAND_OPTIONS[command].get(option, COMMON_OPTIONS.get(option, ""))
        if kind == "":
            raise LogwatchError("unexpected argument " + option)
        value = ""
        if kind != FLAG:
            if position == len(argv):
                raise LogwatchError("a value is missing after " + option)
            value = argv[position]
            position += 1
        line.values.setdefault(option, []).append(value)
    return line


# ---------------------------------------------------------------- files

def read_file(path: str) -> str:
    """The content of a file, one character for each byte."""
    try:
        with open(path, encoding="latin-1", newline="") as file:
            return file.read()
    except OSError:
        raise LogwatchError("cannot read " + path)


def write_file(path: str, mode: str, content: str) -> None:
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)
    with open(path, mode, encoding="latin-1", newline="") as file:
        file.write(content)


def check_can_write(path: str) -> None:
    """Raise an error if no file can be written at the path."""
    if os.path.isdir(path):
        raise LogwatchError("cannot write the file " + path)
    folder = os.path.dirname(path)
    while folder != "" and not os.path.exists(folder):
        folder = os.path.dirname(folder)
    if folder != "" and not os.path.isdir(folder):
        raise LogwatchError(folder + " is not a folder")


# ---------------------------------------------------------------- patterns and times

def matches(pattern: str, text: str) -> bool:
    """Whether the whole text fits the pattern with "*" and "?"."""
    pattern_at = 0
    text_at = 0
    star_at = -1
    star_end = 0
    while text_at < len(text):
        if pattern_at < len(pattern) and pattern[pattern_at] == "*":
            star_at = pattern_at
            star_end = text_at
            pattern_at += 1
        elif pattern_at < len(pattern) and pattern[pattern_at] in ("?", text[text_at]):
            pattern_at += 1
            text_at += 1
        elif star_at >= 0:
            star_end += 1
            pattern_at = star_at + 1
            text_at = star_end
        else:
            return False
    return pattern[pattern_at:].strip("*") == ""


def parse_time(text: str) -> int:
    """The seconds of a time YYYY-MM-DD HH:MM:SS, or -1 if there is no such time."""
    hour = int(text[11:13])
    minute = int(text[14:16])
    second = int(text[17:19])
    if hour > 23 or minute > 59 or second > 59:
        return -1
    try:
        day = datetime.date(int(text[0:4]), int(text[5:7]), int(text[8:10]))
    except ValueError:
        return -1
    return day.toordinal() * SECONDS_PER_DAY + hour * 3600 + minute * 60 + second


def format_time(time: int) -> str:
    day = datetime.date.fromordinal(time // SECONDS_PER_DAY)
    seconds = time % SECONDS_PER_DAY
    hour = seconds // 3600
    minute = seconds // 60 % 60
    return f"{day.isoformat()} {hour:02d}:{minute:02d}:{seconds % 60:02d}"


# ---------------------------------------------------------------- state

class FileState:
    """How far a log file has been read."""

    def __init__(self, size: int, first: str, lines: int) -> None:
        self.size = size
        self.first = first
        self.lines = lines

    def is_start_of(self, content: str) -> bool:
        """Whether the content can be the same file, perhaps grown since."""
        return len(content) >= self.size and content.startswith(self.first + "\n")


class GroupState:
    """The hits and the last alert of one group of a rule."""

    def __init__(self) -> None:
        self.hits: list[int] = []
        self.has_alert = False
        self.last = 0

    def is_empty(self) -> bool:
        return not self.hits and not self.has_alert


class State:
    """The content of the state file."""

    def __init__(self) -> None:
        self.files: dict[str, FileState] = {}
        self.rules: dict[str, dict[str, GroupState]] = {}

    def group(self, rule: str, group: str) -> GroupState:
        return self.rules.setdefault(rule, {}).setdefault(group, GroupState())

    def drop_empty_groups(self) -> None:
        for rule in list(self.rules):
            groups = {name: group for name, group in self.rules[rule].items() if not group.is_empty()}
            if groups:
                self.rules[rule] = groups
            else:
                del self.rules[rule]


def load_state(path: str) -> State:
    if not os.path.exists(path):
        return State()
    try:
        document = json.loads(read_file(path))
    except ValueError:
        raise LogwatchError(path + " is not JSON")
    if not isinstance(document, dict) or sorted(document) != ["files", "rules"]:
        raise LogwatchError(path + " is not a state file")
    files = document["files"]
    rules = document["rules"]
    if not isinstance(files, dict) or not isinstance(rules, dict):
        raise LogwatchError(path + " is not a state file")
    state = State()
    try:
        for name, entry in files.items():
            state.files[name] = FileState(int(entry["bytes"]), str(entry["first"]), int(entry["lines"]))
        for rule, groups in rules.items():
            for name, entry in groups.items():
                group = state.group(rule, name)
                group.hits = [parse_time(str(time)) for time in entry["hits"]]
                if entry["last"] is not None:
                    group.has_alert = True
                    group.last = parse_time(str(entry["last"]))
    except (AttributeError, KeyError, TypeError, ValueError):
        raise LogwatchError(path + " is not a state file")
    state.drop_empty_groups()
    return state


def save_state(state: State, path: str) -> None:
    write_file(path, "w", format_state(state))


def format_state(state: State) -> str:
    files: dict[str, str] = {}
    for path, file in state.files.items():
        files[path] = format_object({"bytes": str(file.size), "first": json.dumps(file.first),
                                     "lines": str(file.lines)}, 2)
    rules: dict[str, str] = {}
    for rule, groups in state.rules.items():
        members = {name: format_group(group) for name, group in groups.items()}
        rules[rule] = format_object(members, 2)
    return format_object({"files": format_object(files, 1), "rules": format_object(rules, 1)}, 0) + "\n"


def format_group(group: GroupState) -> str:
    hits = [json.dumps(format_time(time)) for time in group.hits]
    last = json.dumps(format_time(group.last)) if group.has_alert else "null"
    return format_object({"hits": format_items("[", hits, "]", 4), "last": last}, 3)


def format_object(members: dict[str, str], level: int) -> str:
    """A JSON object from its members, whose values are JSON already."""
    items = [json.dumps(name) + ": " + members[name] for name in sorted(members)]
    return format_items("{", items, "}", level)


def format_items(opening: str, items: list[str], closing: str, level: int) -> str:
    if not items:
        return opening + closing
    indent = "  " * level
    return opening + "\n" + ",\n".join([indent + "  " + item for item in items]) + "\n" + indent + closing


# ---------------------------------------------------------------- log files

class Entry:
    """A line of a log file that has the form of an entry."""

    def __init__(self, time: int, level: str, source: str, message: str) -> None:
        self.time = time
        self.level = level
        self.source = source
        self.message = message
        self.path = ""
        self.in_new_file = True
        self.line = 0

    def place(self) -> str:
        suffix = "" if self.in_new_file else OLD_LOG_SUFFIX
        return f"{self.path}{suffix}:{self.line}"

    def sort_key(self) -> tuple[int, str, bool, int]:
        return self.time, self.path, self.in_new_file, self.line


def parse_entry(text: str) -> Entry | None:
    match = ENTRY.fullmatch(text)
    if match is None:
        return None
    time = parse_time(match.group(1))
    if time < 0:
        return None
    return Entry(time, match.group(2), match.group(3), match.group(4))


def find_logs(arguments: list[str], patterns: list[str]) -> list[str]:
    """The sorted paths of the log files that the arguments name."""
    paths: set[str] = set()
    for argument in arguments:
        path = os.path.normpath(argument)
        if os.path.isdir(path):
            for folder, _, names in os.walk(path):
                for name in names:
                    if any(matches(pattern, name) for pattern in patterns):
                        paths.add(os.path.normpath(os.path.join(folder, name)))
        elif os.path.exists(path):
            paths.add(path)
        else:
            raise LogwatchError(argument + " does not exist")
    return sorted(paths)


class LogReader:
    """Reads what is new in log files and notes in the state how far it got."""

    def __init__(self, state: State, from_end: bool) -> None:
        self.state = state
        self.from_end = from_end
        self.line_count = 0
        self.entries: list[Entry] = []

    def read(self, path: str) -> None:
        content = read_file(path)
        known = self.state.files.get(path)
        start = 0
        lines_before = 0
        if known is not None:
            if known.is_start_of(content):
                start = known.size
                lines_before = known.lines
            else:
                self._read_old_file(path, known)
        end = content.rfind("\n") + 1
        if end == 0:
            self.state.files.pop(path, None)
            return
        lines: list[str] = []
        if end > start:
            lines = content[start:end - 1].split("\n")
        if known is not None or not self.from_end:
            self._use_lines(path, True, lines_before, lines)
        first = content[:content.index("\n")]
        self.state.files[path] = FileState(max(start, end), first, lines_before + len(lines))

    def _read_old_file(self, path: str, known: FileState) -> None:
        """Read the rest of a file that has been replaced, if it is still there."""
        old_path = path + OLD_LOG_SUFFIX
        if not os.path.isfile(old_path):
            return
        content = read_file(old_path)
        if not known.is_start_of(content):
            return
        rest = content[known.size:]
        if rest != "":
            self._use_lines(path, False, known.lines, rest.removesuffix("\n").split("\n"))

    def _use_lines(self, path: str, in_new_file: bool, lines_before: int, lines: list[str]) -> None:
        self.line_count += len(lines)
        number = lines_before
        for line in lines:
            number += 1
            entry = parse_entry(line)
            if entry is not None:
                entry.path = path
                entry.in_new_file = in_new_file
                entry.line = number
                self.entries.append(entry)


# ---------------------------------------------------------------- rules

class Rule:
    """The conditions of a rule and what makes its hits an alert."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.level = LEVELS[0]
        self.source = "*"
        self.contains: list[str] = []
        self.excludes: list[str] = []
        self.count = 1
        self.within = 60
        self.pause = 0
        self.group = "all"

    def set(self, key: str, value: str) -> None:
        if key == "level":
            if value not in LEVELS:
                raise LogwatchError("unknown level " + value)
            self.level = value
        elif key == "source":
            self.source = value
        elif key == "contains":
            self.contains.append(value)
        elif key == "not":
            self.excludes.append(value)
        elif key == "count":
            self.count = parse_number(value, 1)
        elif key == "within":
            self.within = parse_number(value, 1)
        elif key == "pause":
            self.pause = parse_number(value, 0)
        elif key == "group":
            if value not in GROUP_KINDS:
                raise LogwatchError("unknown group " + value)
            self.group = value
        else:
            raise LogwatchError("unknown key " + key)

    def fits(self, entry: Entry) -> bool:
        if LEVELS.index(entry.level) < LEVELS.index(self.level):
            return False
        if not matches(self.source, entry.source):
            return False
        for text in self.contains:
            if text not in entry.message:
                return False
        for text in self.excludes:
            if text in entry.message:
                return False
        return True

    def group_of(self, entry: Entry) -> str:
        if self.group == "source":
            return entry.source
        if self.group == "level":
            return entry.level
        if self.group == "file":
            return entry.path
        return "all"

    def add_hit(self, group: GroupState, time: int) -> int:
        """Count a hit; return the number of hits if they raise an alert, otherwise 0."""
        if self.pause != 0 and group.has_alert and time < group.last + self.pause:
            return 0
        group.hits.append(time)
        group.hits = [hit for hit in group.hits if hit > time - self.within]
        hits = len(group.hits)
        if hits < self.count:
            return 0
        group.has_alert = True
        group.last = time
        group.hits = []
        return hits


def parse_number(value: str, lowest: int) -> int:
    if not DIGITS.fullmatch(value) or int(value) < lowest:
        raise LogwatchError("bad number " + value)
    return int(value)


def load_rules(path: str) -> list[Rule]:
    rules: list[Rule] = []
    names: set[str] = set()
    keys: set[str] = set()
    for raw_line in read_file(path).split("\n"):
        line = raw_line.strip(" ")
        if line == "" or line.startswith("#"):
            continue
        match = RULE_LINE.fullmatch(line)
        if match is not None:
            name = match.group(1)
            if name in names:
                raise LogwatchError("the rule " + name + " occurs twice")
            names.add(name)
            keys = set()
            rules.append(Rule(name))
            continue
        key, equals, value = line.partition("=")
        key = key.strip(" ")
        value = value.strip(" ")
        if equals == "" or value == "" or not rules:
            raise LogwatchError("bad line in the rules: " + line)
        if key in keys and key not in ("contains", "not"):
            raise LogwatchError("a key occurs twice in a rule: " + line)
        keys.add(key)
        rules[-1].set(key, value)
    return rules


# ---------------------------------------------------------------- alerts

class Alert:
    """An alert, raised by the last of its hits."""

    def __init__(self, rule: str, group: str, hits: int, entry: Entry) -> None:
        self.rule = rule
        self.group = group
        self.hits = hits
        self.entry = entry

    def as_text(self) -> str:
        entry = self.entry
        return (f"{format_time(entry.time)} {self.rule} {self.group} hits={self.hits} {entry.place()} "
                f"{entry.level} {entry.source}: {entry.message}")

    def as_csv(self) -> str:
        entry = self.entry
        return format_csv_row([format_time(entry.time), self.rule, self.group, str(self.hits),
                               entry.place(), entry.level, entry.source, entry.message])


def format_csv_row(fields: list[str]) -> str:
    return ",".join([quote_csv(field) for field in fields])


def quote_csv(field: str) -> str:
    if "," in field or '"' in field:
        return '"' + field.replace('"', '""') + '"'
    return field


def apply_rules(rules: list[Rule], entries: list[Entry], state: State) -> list[Alert]:
    alerts: list[Alert] = []
    for entry in sorted(entries, key=lambda item: item.sort_key()):
        for rule in rules:
            if not rule.fits(entry):
                continue
            group_name = rule.group_of(entry)
            hits = rule.add_hit(state.group(rule.name, group_name), entry.time)
            if hits > 0:
                alerts.append(Alert(rule.name, group_name, hits, entry))
    return alerts


def append_alerts(path: str, alerts: list[Alert], as_csv: bool) -> None:
    lines: list[str] = []
    if as_csv:
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            lines.append(format_csv_row(ALERT_COLUMNS))
        lines.extend([alert.as_csv() for alert in alerts])
    else:
        lines.extend([alert.as_text() for alert in alerts])
    write_file(path, "a", "\n".join(lines) + "\n")


# ---------------------------------------------------------------- commands

def run_scan(line: CommandLine, state_path: str, output: list[str]) -> int:
    if len(line.arguments) < 2:
        raise LogwatchError("scan needs RULES and LOG")
    alert_format = line.value("--format", "text")
    if alert_format not in ("text", "csv"):
        raise LogwatchError("--format must be text or csv")
    alerts_path = os.path.normpath(line.value("--alerts", ""))
    if line.has("--alerts"):
        check_can_write(alerts_path)
    patterns = line.all_values("--name") or ["*.log"]
    state = load_state(state_path)
    rules = load_rules(os.path.normpath(line.arguments[0]))
    paths = find_logs(line.arguments[1:], patterns)

    reader = LogReader(state, line.has("--from-end"))
    for path in paths:
        reader.read(path)
    rule_names = {rule.name for rule in rules}
    state.rules = {name: groups for name, groups in state.rules.items() if name in rule_names}
    alerts = apply_rules(rules, reader.entries, state)
    state.drop_empty_groups()

    if line.has("--alerts") and alerts:
        append_alerts(alerts_path, alerts, alert_format == "csv")
    save_state(state, state_path)
    output.extend([alert.as_text() for alert in alerts])
    output.append(f"files: {len(paths)}, lines: {reader.line_count}, "
                  f"entries: {len(reader.entries)}, alerts: {len(alerts)}")
    return EXIT_ALERT if alerts and line.has("--fail") else EXIT_OK


def is_at_or_below(path: str, folder: str) -> bool:
    if folder == ".":
        return not path.startswith("/") and path != ".." and not path.startswith("../")
    return path == folder or path.startswith(folder + "/")


def run_forget(line: CommandLine, state_path: str, output: list[str]) -> int:
    if not line.arguments and not line.has("--rules"):
        raise LogwatchError("forget needs PATH or --rules")
    state = load_state(state_path)
    forgotten: set[str] = set()
    for argument in line.arguments:
        folder = os.path.normpath(argument)
        found = [path for path in state.files if is_at_or_below(path, folder)]
        if not found:
            raise LogwatchError("the state has no file " + argument)
        forgotten.update(found)
    for path in forgotten:
        del state.files[path]
    if line.has("--rules"):
        state.rules = {}
    save_state(state, state_path)
    output.append(f"forgot {len(forgotten)} files")
    return EXIT_OK


def run_status(line: CommandLine, state_path: str, output: list[str]) -> int:
    if line.arguments:
        raise LogwatchError("status has no arguments")
    state = load_state(state_path)
    for path in sorted(state.files):
        file = state.files[path]
        output.append(f"file {path} lines={file.lines} bytes={file.size}")
    for rule in sorted(state.rules):
        groups = state.rules[rule]
        for name in sorted(groups):
            group = groups[name]
            last = format_time(group.last) if group.has_alert else "never"
            output.append(f"rule {rule} {name} hits={len(group.hits)} last={last}")
    return EXIT_OK


# ---------------------------------------------------------------- main

def run(argv: list[str], output: list[str]) -> int:
    line = parse_command_line(argv)
    state_path = os.path.normpath(line.value("--state", "logwatch.json"))
    check_can_write(state_path)
    if line.command == "scan":
        return run_scan(line, state_path, output)
    if line.command == "forget":
        return run_forget(line, state_path, output)
    return run_status(line, state_path, output)


def main() -> int:
    output: list[str] = []
    try:
        status = run(sys.argv[1:], output)
    except (LogwatchError, OSError) as error:
        print("logwatch.py: " + str(error), file=sys.stderr)
        return EXIT_ERROR
    for text in output:
        print(text)
    return status


if __name__ == "__main__":
    sys.exit(main())
