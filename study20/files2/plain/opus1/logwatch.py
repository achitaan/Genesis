#!/usr/bin/env python3
"""logwatch.py - watch growing log files and raise alerts.

A scan reads the new lines of the log files, puts the entries among them in one
order and gives them to the rules. What has been read and the hits that may still
lead to an alert are kept in a state file. Files are only written at the very end.
"""

import datetime
import functools
import json
import os
import re
import sys
from dataclasses import dataclass, field
from types import SimpleNamespace

DEFAULT_STATE_FILE = "logwatch.json"
DEFAULT_LOG_PATTERN = "*.log"
LEVELS = ("DEBUG", "INFO", "WARN", "ERROR", "FATAL")    # from low to high


class LogwatchError(Exception):
    """An error with exit status 2 and nothing on standard output."""


# ---------------------------------------------------------------- command line

@dataclass
class CommandSpec:
    """What a command accepts: a range for its arguments, and its options."""
    min_arguments: int = 0
    max_arguments: int = None       # None: any number
    single: tuple = ()
    repeatable: tuple = ()
    flags: tuple = ()


COMMANDS = {
    "scan": CommandSpec(min_arguments=2, single=("alerts", "format"),
                        repeatable=("name",), flags=("from_end", "fail")),
    "forget": CommandSpec(flags=("rules",)),
    "status": CommandSpec(max_arguments=0),
}


def parse_command_line(args):
    """Return (command, its arguments, namespace with its options)."""
    if not args or args[0] not in COMMANDS:
        raise LogwatchError("usage: logwatch.py scan|forget|status ...")
    command, spec = args[0], COMMANDS[args[0]]
    first_option = next((i for i, arg in enumerate(args) if arg.startswith("--")),
                        len(args))
    arguments = args[1:first_option]
    if len(arguments) < spec.min_arguments or (
            spec.max_arguments is not None and len(arguments) > spec.max_arguments):
        raise LogwatchError(f"wrong number of arguments for {command}")
    return command, arguments, parse_options(args[first_option:], spec)


def parse_options(args, spec):
    single = {f"--{name}": name for name in spec.single + ("state",)}
    repeatable = {f"--{name}": name for name in spec.repeatable}
    flags = {f"--{name.replace('_', '-')}": name for name in spec.flags}
    values = {name: None for name in single.values()}
    values.update({name: [] for name in repeatable.values()})
    values.update({name: False for name in flags.values()})
    rest = iter(args)
    for option in rest:
        if option in flags:
            values[flags[option]] = True
            continue
        if option not in single and option not in repeatable:
            raise LogwatchError(f"unknown option {option!r}")
        value = next(rest, None)
        if value is None:
            raise LogwatchError(f"{option} needs a value")
        if option in single:
            values[single[option]] = value
        else:
            values[repeatable[option]].append(value)
    return SimpleNamespace(**values)


# ----------------------------------------------------------- files and patterns

def read_bytes(path):
    with open(path, "rb") as file:
        return file.read()


def write_text(path, text, mode="wb"):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, mode) as file:
        file.write(os.fsencode(text))


def check_writable(path):
    """Make sure that path can be a file: no folder there, no file above it."""
    if not path or os.path.isdir(path):
        raise LogwatchError(f"{path!r} is not a file")
    folder = os.path.dirname(path)
    while folder and not os.path.lexists(folder):
        folder = os.path.dirname(folder)
    if folder and not os.path.isdir(folder):
        raise LogwatchError(f"{folder} is not a folder")


def shortest_path(path):
    if not path:
        raise LogwatchError("empty path")
    return os.path.normpath(path)


def compile_pattern(pattern):
    wildcards = {"*": ".*", "?": "."}
    pattern = re.sub(r"\*+", "*", pattern)
    return re.compile("".join(wildcards.get(c) or re.escape(c) for c in pattern),
                      re.DOTALL)


# ----------------------------------------------------------------------- times

# Times are kept as texts in the form of the log files, which sort by time.
TIME = r"[0-9]{4}-[0-9]{2}-[0-9]{2} (?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]"


def is_real_date(text):
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        return False
    return True


@functools.lru_cache(maxsize=100_000)
def to_seconds(time):
    """Return the time as a number of seconds, for calculations of any size."""
    moment = datetime.datetime.strptime(time, "%Y-%m-%d %H:%M:%S")
    return (moment.toordinal() * 86400
            + moment.hour * 3600 + moment.minute * 60 + moment.second)


# ----------------------------------------------------------------------- rules

@dataclass
class Rule:
    name: str
    level: str = LEVELS[0]
    source: re.Pattern = None
    contains: list = field(default_factory=list)
    excludes: list = field(default_factory=list)
    count: int = 1
    within: int = 60
    pause: int = 0
    group: str = "all"

    def fits(self, entry):
        return (LEVELS.index(entry.level) >= LEVELS.index(self.level)
                and (self.source is None or self.source.fullmatch(entry.source))
                and all(text in entry.message for text in self.contains)
                and not any(text in entry.message for text in self.excludes))

    def group_of(self, entry):
        return {"all": "all", "source": entry.source, "level": entry.level,
                "file": entry.path}[self.group]


def parse_choice(*choices):
    def parse(value):
        if value not in choices:
            raise ValueError
        return value
    return parse


def parse_number(minimum):
    def parse(value):
        if not re.fullmatch("[0-9]+", value) or int(value) < minimum:
            raise ValueError
        return int(value)
    return parse


# key in the rules file: (attribute of Rule, function for the value)
SINGLE_KEYS = {
    "level": ("level", parse_choice(*LEVELS)),
    "source": ("source", compile_pattern),
    "count": ("count", parse_number(1)),
    "within": ("within", parse_number(1)),
    "pause": ("pause", parse_number(0)),
    "group": ("group", parse_choice("all", "source", "level", "file")),
}
REPEATABLE_KEYS = {"contains": "contains", "not": "excludes"}


def parse_rules(text):
    """Return the rules in their order."""
    rules = {}
    current, seen = None, set()
    for number, line in enumerate(text.split("\n"), 1):
        line = line.strip(" ")
        if not line or line.startswith("#"):
            continue
        if match := re.fullmatch(r"\[([A-Za-z0-9_-]+)\]", line):
            name = match[1]
            if name in rules:
                raise LogwatchError(f"rules line {number}: {name} occurs twice")
            current, seen = Rule(name), set()
            rules[name] = current
            continue
        key, _, value = line.partition("=")
        key, value = key.rstrip(" "), value.lstrip(" ")
        if current is None or not value or key in seen:
            raise LogwatchError(f"rules line {number}: {line!r} is wrong here")
        if key in REPEATABLE_KEYS:
            getattr(current, REPEATABLE_KEYS[key]).append(value)
        elif key in SINGLE_KEYS:
            seen.add(key)
            attribute, parse = SINGLE_KEYS[key]
            try:
                setattr(current, attribute, parse(value))
            except ValueError:
                raise LogwatchError(f"rules line {number}: bad value {value!r}")
        else:
            raise LogwatchError(f"rules line {number}: unknown key {key!r}")
    return list(rules.values())


# ----------------------------------------------------------------------- state

class State:
    """What is kept between scans.

    files: {path: {"bytes", "first", "lines"}}
    rules: {rule name: {group: {"hits", "last"}}}
    """

    def __init__(self, files, rules):
        self.files = files
        self.rules = rules

    @classmethod
    def load(cls, path):
        try:
            text = os.fsdecode(read_bytes(path))
        except FileNotFoundError:
            return cls({}, {})
        try:
            data = json.loads(text)
        except ValueError as error:
            raise LogwatchError(f"bad state file {path}: {error}")
        if (not isinstance(data, dict) or data.keys() != {"files", "rules"}
                or not all(isinstance(part, dict) for part in data.values())):
            raise LogwatchError(f"bad state file {path}")
        return cls(**data)

    def save(self, path):
        data = {"files": self.files, "rules": self.rules}
        write_text(path, json.dumps(data, indent=2, sort_keys=True) + "\n")

    def keep_rules(self, names):
        self.rules = {name: groups for name, groups in self.rules.items()
                      if name in names}

    def group(self, rule_name, group_name):
        """Return the record of a group, a new one if there is none."""
        groups = self.rules.setdefault(rule_name, {})
        return groups.setdefault(group_name, {"hits": [], "last": None})


# ------------------------------------------------------------------- log files

@dataclass
class Entry:
    time: str
    level: str
    source: str
    message: str
    path: str           # the path of the log file, also for the rest of an old file
    place: str          # PATH:LINE as shown


ENTRY = re.compile(rf"({TIME}) ({'|'.join(LEVELS)}) ([^ :]+): (.*)", re.DOTALL)


def parse_entry(line, path, place):
    """Return the Entry for a line, or None if the line is not an entry."""
    match = ENTRY.fullmatch(line)
    if not match or not is_real_date(line[:10]):
        return None
    return Entry(*match.groups(), path, place)


class LogContent:
    """The content of a log file at the time of the scan."""

    def __init__(self, path):
        self.path = path
        self._data = read_bytes(path)
        self._complete = self._data.rfind(b"\n") + 1    # length of the complete lines

    def continues(self, record):
        """Tell whether this is the file, perhaps longer, that record describes."""
        first, _, _ = self._data.partition(b"\n")
        return (len(self._data) >= record["bytes"]
                and os.fsdecode(first) == record["first"])

    def lines_from(self, position, with_incomplete=False):
        end = len(self._data) if with_incomplete else self._complete
        lines = os.fsdecode(self._data[position:end]).split("\n")
        if lines[-1] == "":
            lines.pop()
        return lines

    def record(self, line_count):
        """Return the state for a file read to the end, None without a line."""
        if not self._complete:
            return None
        first, _, _ = self._data.partition(b"\n")
        return {"bytes": self._complete, "first": os.fsdecode(first),
                "lines": line_count}


def find_logs(arguments, patterns):
    """Return the sorted paths of the log files that the arguments name."""
    regexes = [compile_pattern(pattern) for pattern in patterns]
    found = set()
    for argument in arguments:
        path = shortest_path(argument)
        if os.path.isdir(path):
            for parent, _, names in os.walk(path):
                found.update(os.path.normpath(os.path.join(parent, name))
                             for name in names
                             if any(regex.fullmatch(name) for regex in regexes))
        elif os.path.exists(path):
            found.add(path)
        else:
            raise LogwatchError(f"{path} is missing")
    return sorted(found)


class LogReader:
    """Reads what is new in log files and brings their state up to date."""

    def __init__(self, files, from_end):
        self._files = files             # the part "files" of the state
        self._from_end = from_end
        self.line_count = 0
        self.entries = []

    def read(self, path):
        content = LogContent(path)
        record = self._files.pop(path, None)
        position, lines_before = 0, 0
        if record is not None:
            if content.continues(record):
                position, lines_before = record["bytes"], record["lines"]
            else:
                self._read_old_rest(path, record)
        lines = content.lines_from(position)
        if record is not None or not self._from_end:
            self._use(lines, lines_before, path, path)
        if new_record := content.record(lines_before + len(lines)):
            self._files[path] = new_record

    def _read_old_rest(self, path, record):
        """Read the rest of a file that log rotation has renamed."""
        old_path = path + ".1"
        if not os.path.isfile(old_path):
            return
        old = LogContent(old_path)
        if old.continues(record):
            lines = old.lines_from(record["bytes"], with_incomplete=True)
            self._use(lines, record["lines"], path, old_path)

    def _use(self, lines, lines_before, path, shown_path):
        self.line_count += len(lines)
        for number, line in enumerate(lines, lines_before + 1):
            if entry := parse_entry(line, path, f"{shown_path}:{number}"):
                self.entries.append(entry)

    def ordered_entries(self):
        """Return the entries by time, then path; files were read in path order."""
        return sorted(self.entries, key=lambda entry: (entry.time, entry.path))


# ---------------------------------------------------------------------- alerts

@dataclass
class Alert:
    rule: str
    group: str
    hits: int
    entry: Entry

    COLUMNS = ("time", "rule", "group", "hits", "place", "level", "source", "message")

    def as_text(self):
        entry = self.entry
        return (f"{entry.time} {self.rule} {self.group} hits={self.hits} "
                f"{entry.place} {entry.level} {entry.source}: {entry.message}\n")

    def as_csv(self):
        entry = self.entry
        return csv_row((entry.time, self.rule, self.group, str(self.hits),
                        entry.place, entry.level, entry.source, entry.message))


def csv_row(fields):
    return ",".join('"' + text.replace('"', '""') + '"'
                    if "," in text or '"' in text else text
                    for text in fields) + "\n"


def apply_rule(rule, entry, state):
    """Give an entry to a rule; return an Alert if it raises one."""
    if not rule.fits(entry):
        return None
    group_name = rule.group_of(entry)
    group = state.group(rule.name, group_name)
    now = to_seconds(entry.time)
    if (rule.pause and group["last"] is not None
            and now < to_seconds(group["last"]) + rule.pause):
        return None
    hits = [time for time in group["hits"] if to_seconds(time) > now - rule.within]
    hits.append(entry.time)
    group["hits"] = hits
    if len(hits) < rule.count:
        return None
    group["hits"], group["last"] = [], entry.time
    return Alert(rule.name, group_name, len(hits), entry)


def append_alerts(path, alerts, file_format):
    if file_format == "csv":
        is_new = not os.path.exists(path) or os.path.getsize(path) == 0
        text = csv_row(Alert.COLUMNS) if is_new else ""
        text += "".join(alert.as_csv() for alert in alerts)
    else:
        text = "".join(alert.as_text() for alert in alerts)
    write_text(path, text, "ab")


# -------------------------------------------------------------------- commands

def command_scan(arguments, options, state_path):
    if options.format not in (None, "text", "csv"):
        raise LogwatchError(f"bad format {options.format!r}")
    rules_path, *logs = arguments
    rules = parse_rules(os.fsdecode(read_bytes(rules_path)))
    state = State.load(state_path)
    paths = find_logs(logs, options.name or [DEFAULT_LOG_PATTERN])
    check_writable(state_path)
    if options.alerts is not None:
        check_writable(options.alerts)

    reader = LogReader(state.files, options.from_end)
    for path in paths:
        reader.read(path)
    state.keep_rules({rule.name for rule in rules})
    alerts = [alert for entry in reader.ordered_entries() for rule in rules
              if (alert := apply_rule(rule, entry, state))]

    if options.alerts is not None and alerts:
        append_alerts(options.alerts, alerts, options.format)
    state.save(state_path)
    output = "".join(alert.as_text() for alert in alerts)
    output += (f"files: {len(paths)}, lines: {reader.line_count}, "
               f"entries: {len(reader.entries)}, alerts: {len(alerts)}\n")
    return int(options.fail and bool(alerts)), output


def command_forget(arguments, options, state_path):
    if not arguments and not options.rules:
        raise LogwatchError("forget needs a PATH or --rules")
    state = State.load(state_path)
    check_writable(state_path)
    forgotten = set()
    for argument in arguments:
        path = shortest_path(argument)
        fitting = {stored for stored in state.files if is_at_or_below(stored, path)}
        if not fitting:
            raise LogwatchError(f"{path} is not in the state")
        forgotten |= fitting
    for path in forgotten:
        del state.files[path]
    if options.rules:
        state.rules = {}
    state.save(state_path)
    return 0, f"forgot {len(forgotten)} files\n"


def is_at_or_below(path, folder):
    if folder == ".":
        return not path.startswith(("/", "../"))
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def command_status(_arguments, _options, state_path):
    state = State.load(state_path)
    lines = [f"file {path} lines={record['lines']} bytes={record['bytes']}\n"
             for path, record in sorted(state.files.items())]
    for rule_name, groups in sorted(state.rules.items()):
        for group_name, group in sorted(groups.items()):
            lines.append(f"rule {rule_name} {group_name} hits={len(group['hits'])} "
                         f"last={group['last'] or 'never'}\n")
    return 0, "".join(lines)


# ---------------------------------------------------------------- main program

COMMAND_FUNCTIONS = {
    "scan": command_scan,
    "forget": command_forget,
    "status": command_status,
}


def main():
    try:
        command, arguments, options = parse_command_line(sys.argv[1:])
        state_path = DEFAULT_STATE_FILE if options.state is None else options.state
        status, output = COMMAND_FUNCTIONS[command](arguments, options, state_path)
    except (LogwatchError, OSError) as error:
        print(f"logwatch.py: {error}", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(os.fsencode(output))
    return status


if __name__ == "__main__":
    sys.exit(main())
