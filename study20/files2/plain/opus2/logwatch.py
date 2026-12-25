#!/usr/bin/env python3
"""logwatch.py - watch growing log files and raise alerts."""

import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta

USAGE = """usage: logwatch.py COMMAND ARGUMENTS [options]
  scan RULES LOG... [--name PATTERN]... [--alerts FILE] [--format text|csv] [--from-end] [--fail]
  forget [PATH]... [--rules]
  status
all commands: [--state FILE]"""

# Bytes that are not valid text survive reading and writing unchanged.
TEXT_FORMAT = {"encoding": "utf-8", "errors": "surrogateescape"}


class Error(Exception):
    """A problem that ends the program with exit status 2."""


# ---------------------------------------------------------------- command line

FLAG, VALUE, LIST = "flag", "value", "list"

COMMON_OPTIONS = {"--state": VALUE}


def parse_arguments(args, kinds):
    """Split args into the leading arguments and a dictionary of all options.

    kinds maps each option to FLAG, VALUE or LIST. Options that are not given
    are False, None or [] in the result.
    """
    count = 0
    while count < len(args) and not args[count].startswith("--"):
        count += 1
    defaults = {FLAG: False, VALUE: None}
    options = {name: [] if kind == LIST else defaults[kind]
               for name, kind in kinds.items()}
    rest = iter(args[count:])
    for name in rest:
        if name not in kinds:
            raise Error(f"unexpected argument: {name}\n{USAGE}")
        if kinds[name] == FLAG:
            options[name] = True
            continue
        value = next(rest, None)
        if value is None:
            raise Error(f"{name} needs a value")
        if kinds[name] == LIST:
            options[name].append(value)
        else:
            options[name] = value
    return args[:count], options


# ---------------------------------------------------------------- paths and patterns

def shortest_path(path):
    path = os.path.normpath(path)
    return path[1:] if path.startswith("//") else path


def is_below(path, folder):
    """Whether path is somewhere below folder; both in their shortest form."""
    if folder == ".":
        return path != "." and not path.startswith("/") and path.split("/")[0] != ".."
    return path.startswith(folder.rstrip("/") + "/")


def check_writable(path):
    """Raise an error if path is a folder or would need a folder where a file is."""
    if os.path.isdir(path):
        raise Error(f"{path} is a folder")
    folder = os.path.dirname(path)
    while folder and not os.path.lexists(folder):
        folder = os.path.dirname(folder)
    if folder and not os.path.isdir(folder):
        raise Error(f"{folder} is not a folder")


def write_file(path, content, mode="w"):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, mode, newline="", **TEXT_FORMAT) as file:
        file.write(content)


def compile_pattern(pattern):
    """The regular expression for a pattern with "*" and "?"; use it with fullmatch."""
    wildcards = {"*": ".*", "?": "."}
    pattern = re.sub(r"\*+", "*", pattern)
    return re.compile("".join(wildcards.get(char) or re.escape(char) for char in pattern),
                      re.DOTALL)


# ---------------------------------------------------------------- times

# Inside the program a time is the number of seconds since the first year.

def parse_time(text):
    """The time written as YYYY-MM-DD HH:MM:SS; a ValueError if there is no such time."""
    numbers = (text[0:4], text[5:7], text[8:10], text[11:13], text[14:16], text[17:19])
    since_start = datetime(*map(int, numbers)) - datetime.min
    return since_start.days * 86400 + since_start.seconds


def format_time(time):
    return (datetime.min + timedelta(seconds=time)).isoformat(sep=" ")


# ---------------------------------------------------------------- log entries

LEVELS = ["DEBUG", "INFO", "WARN", "ERROR", "FATAL"]

ENTRY = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2})"
    r" (" + "|".join(LEVELS) + r") ([^ :]+): (.*)", re.DOTALL)


@dataclass
class Entry:
    time: int
    level: str
    source: str
    message: str
    path: str       # the log file, also for the rest of its old file
    is_old: bool    # whether the entry comes from the old file
    line: int

    @property
    def place(self):
        return f"{old_path(self.path) if self.is_old else self.path}:{self.line}"

    @property
    def order(self):
        return self.time, self.path, not self.is_old, self.line


def parse_entry(text, path, is_old, line):
    """The entry in a line of a log file, or None if the line has another form."""
    match = ENTRY.fullmatch(text)
    if not match:
        return None
    time, level, source, message = match.groups()
    try:
        seconds = parse_time(time)
    except ValueError:
        return None
    return Entry(seconds, level, source, message, path, is_old, line)


# ---------------------------------------------------------------- log files

def old_path(path):
    """Where log rotation puts the old file."""
    return path + ".1"


def find_logs(arguments, patterns):
    """The paths of all log files named by the arguments, sorted, each once."""
    names = [compile_pattern(pattern) for pattern in patterns]
    found = set()
    for path in map(shortest_path, arguments):
        if os.path.isdir(path):
            for folder, _, filenames in os.walk(path, onerror=raise_error):
                found.update(shortest_path(os.path.join(folder, filename))
                             for filename in filenames
                             if any(name.fullmatch(filename) for name in names))
        elif os.path.exists(path):
            found.add(path)
        else:
            raise Error(f"no such log file: {path}")
    return sorted(found)


def raise_error(error):
    raise error


def continues(path, position):
    """Whether the file is the one, perhaps longer now, that position belongs to."""
    if os.path.getsize(path) < position["bytes"]:
        return False
    with open(path, "rb") as file:
        return file.readline() == (position["first"] + "\n").encode(**TEXT_FORMAT)


def read_lines(path, start, with_incomplete=False):
    """The lines without LF from byte start on, and the number of bytes they take."""
    with open(path, "rb") as file:
        file.seek(start)
        data = file.read()
    if not with_incomplete:
        data = data[:data.rfind(b"\n") + 1]
    lines = data.decode(**TEXT_FORMAT).split("\n")
    if not lines[-1]:
        lines.pop()
    return lines, len(data)


class LogReader:
    """Reads what is new in log files and collects their entries.

    positions is the "files" object of the state; it is brought up to date.
    """

    def __init__(self, positions, from_end):
        self.positions = positions
        self.from_end = from_end
        self.line_count = 0
        self.entries = []

    def read(self, path):
        position = self.positions.get(path)
        if position is None:
            self._read_from_beginning(path, use=not self.from_end)
        elif continues(path, position):
            lines, size = read_lines(path, position["bytes"])
            self._use(lines, path, False, position["lines"])
            position["bytes"] += size
            position["lines"] += len(lines)
        else:
            self._read_rest_of_old_file(path, position)
            self._read_from_beginning(path, use=True)

    def _read_rest_of_old_file(self, path, position):
        old = old_path(path)
        if os.path.isfile(old) and continues(old, position):
            lines, _ = read_lines(old, position["bytes"], with_incomplete=True)
            self._use(lines, path, True, position["lines"])

    def _read_from_beginning(self, path, use):
        lines, size = read_lines(path, 0)
        if use:
            self._use(lines, path, False, 0)
        if lines:
            self.positions[path] = {"bytes": size, "first": lines[0], "lines": len(lines)}
        else:
            self.positions.pop(path, None)

    def _use(self, lines, path, is_old, lines_before):
        self.line_count += len(lines)
        for number, text in enumerate(lines, lines_before + 1):
            entry = parse_entry(text, path, is_old, number)
            if entry:
                self.entries.append(entry)


# ---------------------------------------------------------------- rules

GROUP_KINDS = {
    "all": lambda entry: "all",
    "source": lambda entry: entry.source,
    "level": lambda entry: entry.level,
    "file": lambda entry: entry.path,
}

SMALLEST_NUMBERS = {"count": 1, "within": 1, "pause": 0}

RULE_START = re.compile(r"\[([A-Za-z0-9_-]+)\]")


@dataclass
class Rule:
    name: str
    level: str = LEVELS[0]
    source: re.Pattern = compile_pattern("*")
    contains: list = field(default_factory=list)
    excludes: list = field(default_factory=list)
    count: int = 1
    within: int = 60
    pause: int = 0
    group: str = "all"
    given: set = field(default_factory=set)  # the keys that must not come again

    def set(self, key, value):
        """Set the rule's KEY as written in the rules file."""
        if key in self.given:
            raise Error(f"{key} is given twice")
        if not value:
            raise Error(f"{key} has no value")
        if key == "contains":
            self.contains.append(value)
            return
        if key == "not":
            self.excludes.append(value)
            return
        self.given.add(key)
        if key == "level" and value in LEVELS:
            self.level = value
        elif key == "source":
            self.source = compile_pattern(value)
        elif key == "group" and value in GROUP_KINDS:
            self.group = value
        elif key in SMALLEST_NUMBERS and re.fullmatch("[0-9]+", value):
            number = int(value)
            if number < SMALLEST_NUMBERS[key]:
                raise Error(f"{key} is too small")
            setattr(self, key, number)
        else:
            raise Error(f"unknown key or bad value: {key} = {value}")

    def fits(self, entry):
        return (LEVELS.index(entry.level) >= LEVELS.index(self.level)
                and self.source.fullmatch(entry.source) is not None
                and all(text in entry.message for text in self.contains)
                and not any(text in entry.message for text in self.excludes))

    def group_of(self, entry):
        return GROUP_KINDS[self.group](entry)


def read_rules(path):
    """The rules of a rules file, in its order."""
    with open(path, newline="", **TEXT_FORMAT) as file:
        lines = file.read().split("\n")
    rules = {}
    rule = None
    for number, line in enumerate(lines, 1):
        line = line.strip(" ")
        if not line or line.startswith("#"):
            continue
        try:
            start = RULE_START.fullmatch(line)
            if start:
                rule = Rule(start[1])
                if rule.name in rules:
                    raise Error(f"rule {rule.name} occurs twice")
                rules[rule.name] = rule
                continue
            key, divider, value = line.partition("=")
            if not divider or rule is None:
                raise Error("neither [NAME] nor KEY = VALUE within a rule")
            rule.set(key.strip(" "), value.strip(" "))
        except Error as error:
            raise Error(f"{path}:{number}: {error}") from None
    return list(rules.values())


# ---------------------------------------------------------------- alerts

@dataclass
class HitGroup:
    """The hits of one group of a rule that have not led to an alert yet."""
    hits: list
    last: int | None  # time of the last alert

    @classmethod
    def from_state(cls, data):
        last = data["last"]
        return cls([parse_time(hit) for hit in data["hits"]],
                   None if last is None else parse_time(last))

    def to_state(self):
        return {"hits": [format_time(hit) for hit in self.hits],
                "last": None if self.last is None else format_time(self.last)}

    def add_hit(self, time, rule):
        """Add a hit; return the number of hits if they raise an alert, otherwise 0."""
        if rule.pause and self.last is not None and time < self.last + rule.pause:
            return 0
        self.hits.append(time)
        self.hits = [hit for hit in self.hits if hit > time - rule.within]
        if len(self.hits) < rule.count:
            return 0
        number = len(self.hits)
        self.last = time
        self.hits = []
        return number


@dataclass
class Alert:
    rule: str
    group: str
    hits: int
    entry: Entry

    COLUMNS = ["time", "rule", "group", "hits", "place", "level", "source", "message"]

    def as_line(self):
        entry = self.entry
        return (f"{format_time(entry.time)} {self.rule} {self.group} hits={self.hits} "
                f"{entry.place} {entry.level} {entry.source}: {entry.message}\n")

    def as_csv(self):
        entry = self.entry
        return csv_row([format_time(entry.time), self.rule, self.group, str(self.hits),
                        entry.place, entry.level, entry.source, entry.message])


def csv_row(fields):
    return ",".join('"' + text.replace('"', '""') + '"' if re.search('[,"]', text) else text
                    for text in fields) + "\n"


def find_alerts(entries, rules, rules_state):
    """Pass the entries through the rules.

    Returns the alerts and the new "rules" object of the state, which has only
    the given rules.
    """
    groups = {rule.name: {name: HitGroup.from_state(data)
                          for name, data in rules_state.get(rule.name, {}).items()}
              for rule in rules}
    alerts = []
    for entry in sorted(entries, key=lambda entry: entry.order):
        for rule in rules:
            if not rule.fits(entry):
                continue
            name = rule.group_of(entry)
            group = groups[rule.name].setdefault(name, HitGroup([], None))
            hits = group.add_hit(entry.time, rule)
            if hits:
                alerts.append(Alert(rule.name, name, hits, entry))
    new_state = {rule_name: {name: group.to_state() for name, group in members.items()}
                 for rule_name, members in groups.items() if members}
    return alerts, new_state


def append_alerts(path, alerts, form):
    if form == "csv":
        is_new = not os.path.exists(path) or os.path.getsize(path) == 0
        lines = [csv_row(Alert.COLUMNS)] if is_new else []
        lines += [alert.as_csv() for alert in alerts]
    else:
        lines = [alert.as_line() for alert in alerts]
    write_file(path, "".join(lines), mode="a")


# ---------------------------------------------------------------- state file

def read_state(path):
    if not os.path.lexists(path):
        return {"files": {}, "rules": {}}
    try:
        with open(path, **TEXT_FORMAT) as file:
            state = json.load(file)
    except ValueError as error:
        raise Error(f"{path}: not valid JSON: {error}") from error
    if (not isinstance(state, dict) or state.keys() != {"files", "rules"}
            or not all(isinstance(member, dict) for member in state.values())):
        raise Error(f"{path}: not a state file")
    return state


def write_state(path, state):
    write_file(path, json.dumps(state, indent=2, sort_keys=True) + "\n")


# ---------------------------------------------------------------- commands

# Each command is a function (arguments, options, state_path) that returns its
# output and the exit status.

def command_scan(arguments, options, state_path):
    if len(arguments) < 2:
        raise Error("scan needs RULES and LOG")
    form = options["--format"]
    if form not in (None, "text", "csv"):
        raise Error("--format must be text or csv")
    rules_path, *logs = arguments
    rules = read_rules(shortest_path(rules_path))
    state = read_state(state_path)
    paths = find_logs(logs, options["--name"] or ["*.log"])

    reader = LogReader(state["files"], options["--from-end"])
    for path in paths:
        reader.read(path)
    alerts, state["rules"] = find_alerts(reader.entries, rules, state["rules"])

    check_writable(state_path)
    if alerts and options["--alerts"] is not None:
        alerts_path = shortest_path(options["--alerts"])
        check_writable(alerts_path)
        append_alerts(alerts_path, alerts, form)
    write_state(state_path, state)

    output = "".join(alert.as_line() for alert in alerts)
    output += (f"files: {len(paths)}, lines: {reader.line_count}, "
               f"entries: {len(reader.entries)}, alerts: {len(alerts)}\n")
    return output, 1 if alerts and options["--fail"] else 0


def command_forget(arguments, options, state_path):
    if not arguments and not options["--rules"]:
        raise Error("forget needs a PATH or --rules")
    state = read_state(state_path)
    forgotten = set()
    for argument in arguments:
        wanted = shortest_path(argument)
        found = {path for path in state["files"] if path == wanted or is_below(path, wanted)}
        if not found:
            raise Error(f"not in the state: {argument}")
        forgotten |= found
    for path in forgotten:
        del state["files"][path]
    if options["--rules"]:
        state["rules"] = {}
    check_writable(state_path)
    write_state(state_path, state)
    return f"forgot {len(forgotten)} files\n", 0


def command_status(arguments, options, state_path):
    if arguments:
        raise Error("status has no arguments")
    state = read_state(state_path)
    lines = [f"file {path} lines={position['lines']} bytes={position['bytes']}\n"
             for path, position in sorted(state["files"].items())]
    for rule, groups in sorted(state["rules"].items()):
        for name, group in sorted(groups.items()):
            last = "never" if group["last"] is None else group["last"]
            lines.append(f"rule {rule} {name} hits={len(group['hits'])} last={last}\n")
    return "".join(lines), 0


COMMANDS = {
    "scan": (command_scan, {"--name": LIST, "--alerts": VALUE, "--format": VALUE,
                            "--from-end": FLAG, "--fail": FLAG}),
    "forget": (command_forget, {"--rules": FLAG}),
    "status": (command_status, {}),
}


def run(args):
    if not args or args[0] not in COMMANDS:
        raise Error(USAGE)
    command, kinds = COMMANDS[args[0]]
    arguments, options = parse_arguments(args[1:], {**COMMON_OPTIONS, **kinds})
    state_path = "logwatch.json" if options["--state"] is None else options["--state"]
    return command(arguments, options, shortest_path(state_path))


def main():
    sys.stdout.reconfigure(errors="surrogateescape")
    try:
        output, status = run(sys.argv[1:])
    except (Error, OSError) as error:
        print(f"logwatch.py: {error}", file=sys.stderr)
        return 2
    sys.stdout.write(output)
    return status


if __name__ == "__main__":
    sys.exit(main())
