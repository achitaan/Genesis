#!/usr/bin/env python3
"""logwatch.py - watch growing log files and raise alerts.

A run goes through: parse the command line, load everything that is needed
(state, rules, new log lines), work in memory, and only then write. That way an
error (exit status 2) never leaves a partial change behind.
"""

import datetime
import json
import os
import re
import sys
from dataclasses import dataclass, field

LEVELS = ("DEBUG", "INFO", "WARN", "ERROR", "FATAL")
GROUP_KINDS = ("all", "source", "level", "file")
CSV_COLUMNS = ("time", "rule", "group", "hits", "place", "level", "source",
               "message")
ENTRY = re.compile(
    r"(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d) "
    rf"({'|'.join(LEVELS)}) ([^ :]+): (.*)", re.ASCII)
RULE_HEADER = re.compile(r"\[([A-Za-z0-9_-]+)\]")


class Error(Exception):
    """Wrong usage or unusable input."""


# ---------------------------------------------------------------- basics

def read_text(path):
    """The content of a file, one character per byte."""
    try:
        with open(path, "rb") as handle:
            return handle.read().decode("latin-1")
    except OSError as error:
        raise Error(f"cannot read {path}: {error.strerror}") from error


def check_writable_place(path):
    """Fail early if `path` cannot become a file."""
    if os.path.isdir(path):
        raise Error(f"{path} is a folder")
    parent = os.path.dirname(path)
    while parent and not os.path.exists(parent):
        parent = os.path.dirname(parent)
    if parent and not os.path.isdir(parent):
        raise Error(f"{parent} is not a folder")


def write_text(path, content, mode="w"):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, mode, encoding="latin-1", newline="") as handle:
        handle.write(content)


def wildcard(pattern):
    """Compile a PATTERN with "*" and "?"."""
    parts = {"*": ".*", "?": "."}
    return re.compile(
        "".join(parts.get(char, re.escape(char)) for char in pattern),
        re.DOTALL)


# Times are handled as seconds, so that any number of seconds can be added.

def to_seconds(moment):
    delta = moment - datetime.datetime.min
    return delta.days * 86400 + delta.seconds


def format_time(seconds):
    moment = datetime.datetime.min + datetime.timedelta(seconds=seconds)
    return moment.isoformat(" ")


def parse_time(text):
    return to_seconds(datetime.datetime.fromisoformat(text))


# ---------------------------------------------------------------- state

def load_state(path):
    check_writable_place(path)
    if not os.path.exists(path):
        return {"files": {}, "rules": {}}
    try:
        state = json.loads(read_text(path))
    except (ValueError, RecursionError) as error:
        raise Error(f"bad state file {path}: {error}") from error
    if not (isinstance(state, dict) and set(state) == {"files", "rules"}
            and all(isinstance(part, dict) for part in state.values())):
        raise Error(f"bad state file {path}")
    return state


def save_state(path, state):
    write_text(path, json.dumps(state, indent=2, sort_keys=True) + "\n")


# ---------------------------------------------------------------- rules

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

    def matches(self, entry):
        return (
            LEVELS.index(entry.level) >= LEVELS.index(self.level)
            and (self.source is None or self.source.fullmatch(entry.source))
            and all(text in entry.message for text in self.contains)
            and not any(text in entry.message for text in self.excludes))

    def group_of(self, entry):
        if self.group == "all":
            return "all"
        return {"source": entry.source, "level": entry.level,
                "file": entry.path}[self.group]


def set_rule_key(rule, key, value):
    if key == "contains":
        rule.contains.append(value)
    elif key == "not":
        rule.excludes.append(value)
    elif key == "source":
        rule.source = wildcard(value)
    elif key == "level" and value in LEVELS:
        rule.level = value
    elif key == "group" and value in GROUP_KINDS:
        rule.group = value
    elif key in ("count", "within", "pause") and re.fullmatch("[0-9]+", value):
        number = int(value)
        if number < 1 and key != "pause":
            raise Error(f"{key} must be at least 1")
        setattr(rule, key, number)
    else:
        raise Error(f"bad rule line: {key} = {value}")


def load_rules(path):
    rules = {}
    rule = None
    seen = set()  # keys of the current rule
    for line in read_text(path).split("\n"):
        line = line.strip(" ")
        if not line or line.startswith("#"):
            continue
        header = RULE_HEADER.fullmatch(line)
        if header:
            name = header.group(1)
            if name in rules:
                raise Error(f"rule {name} occurs twice")
            rule = rules[name] = Rule(name)
            seen = set()
            continue
        key, divider, value = line.partition("=")
        key, value = key.strip(" "), value.strip(" ")
        if rule is None or not divider or not value:
            raise Error(f"bad rule line: {line}")
        if key in seen and key not in ("contains", "not"):
            raise Error(f"{key} occurs twice in rule {rule.name}")
        seen.add(key)
        set_rule_key(rule, key, value)
    return list(rules.values())


# ---------------------------------------------------------------- log files

@dataclass
class Entry:
    time: int
    path: str       # the log file it belongs to
    part: int       # 0: rest of the replaced file, 1: the file itself
    line: int
    level: str
    source: str
    message: str

    @property
    def order(self):
        return self.time, self.path, self.part, self.line

    @property
    def place(self):
        suffix = ".1" if self.part == 0 else ""
        return f"{self.path}{suffix}:{self.line}"


def parse_entry(text, path, part, number):
    """The entry in a line, or None if the line is not one."""
    match = ENTRY.fullmatch(text)
    if not match:
        return None
    try:
        moment = datetime.datetime(*map(int, match.groups()[:6]))
    except ValueError:
        return None
    return Entry(to_seconds(moment), path, part, number, *match.groups()[6:])


def find_log_files(arguments, name_patterns):
    patterns = [wildcard(p) for p in name_patterns or ["*.log"]]
    found = set()

    def fail(error):
        raise Error(f"cannot read {error.filename}: {error.strerror}")

    for argument in arguments:
        path = os.path.normpath(argument)
        if argument and os.path.isfile(path):
            found.add(path)
        elif argument and os.path.isdir(path):
            for folder, _, names in os.walk(path, onerror=fail):
                for name in names:
                    file = os.path.normpath(os.path.join(folder, name))
                    if (any(p.fullmatch(name) for p in patterns)
                            and os.path.isfile(file)):
                        found.add(file)
        else:
            raise Error(f"no such log: {argument}")
    return sorted(found)


def continues(content, known):
    """Whether `content` is the file that `known` (its state) was read from."""
    first, newline, _ = content.partition("\n")
    return (len(content) >= known["bytes"] and bool(newline)
            and first == known["first"])


def split_complete(content):
    """The complete lines of `content`."""
    return content.split("\n")[:-1]


def read_new_lines(path, known, from_end):
    """Read what is new in one log file.

    Returns the new lines as (part, line number, text) and the file's new
    state, which is None if it has no complete line.
    """
    content = read_text(path)
    lines = split_complete(content)
    state = None
    if lines:
        state = {"bytes": content.rfind("\n") + 1, "first": lines[0],
                 "lines": len(lines)}

    if known is None:
        new = [] if from_end else [(1, n, t) for n, t in enumerate(lines, 1)]
    elif continues(content, known):
        rest = split_complete(content[known["bytes"]:])
        new = [(1, n, t) for n, t in enumerate(rest, known["lines"] + 1)]
        if state:
            state["lines"] = known["lines"] + len(rest)
    else:
        new = read_rotated_rest(path + ".1", known)
        new += [(1, n, t) for n, t in enumerate(lines, 1)]
    return new, state


def read_rotated_rest(path, known):
    if not os.path.isfile(path):
        return []
    content = read_text(path)
    if not continues(content, known):
        return []
    rest = content[known["bytes"]:]
    if rest and not rest.endswith("\n"):
        rest += "\n"
    return [(0, n, t)
            for n, t in enumerate(split_complete(rest), known["lines"] + 1)]


# ---------------------------------------------------------------- alerts

@dataclass
class Alert:
    rule: str
    group: str
    hits: int
    entry: Entry

    def text(self):
        entry = self.entry
        return (f"{format_time(entry.time)} {self.rule} {self.group} "
                f"hits={self.hits} {entry.place} {entry.level} "
                f"{entry.source}: {entry.message}")

    def row(self):
        entry = self.entry
        return (format_time(entry.time), self.rule, self.group, str(self.hits),
                entry.place, entry.level, entry.source, entry.message)


def register_hit(rule, record, time):
    """Count a hit in a group's record; return the hit count of an alert."""
    last = record["last"]
    if rule.pause and last is not None and time < parse_time(last) + rule.pause:
        return None
    hits = [hit for hit in [*record["hits"], format_time(time)]
            if parse_time(hit) > time - rule.within]
    if len(hits) < rule.count:
        record["hits"] = hits
        return None
    record["hits"] = []
    record["last"] = format_time(time)
    return len(hits)


def apply_rules(rules, entries, memory):
    """Feed the entries to the rules; update `memory` and return the alerts."""
    alerts = []
    for entry in sorted(entries, key=lambda e: e.order):
        for rule in rules:
            if not rule.matches(entry):
                continue
            group = rule.group_of(entry)
            record = memory.setdefault(rule.name, {}).setdefault(
                group, {"hits": [], "last": None})
            hits = register_hit(rule, record, entry.time)
            if hits is not None:
                alerts.append(Alert(rule.name, group, hits, entry))
    return alerts


def pruned_memory(memory, rules):
    """Drop rules that are gone, and groups and rules that hold nothing."""
    result = {}
    for rule in rules:
        groups = {
            group: record
            for group, record in memory.get(rule.name, {}).items()
            if record["hits"] or record["last"] is not None
        }
        if groups:
            result[rule.name] = groups
    return result


def csv_line(values):
    def quoted(value):
        if "," in value or '"' in value:
            return '"' + value.replace('"', '""') + '"'
        return value

    return ",".join(map(quoted, values)) + "\n"


def append_alerts(path, alerts, style):
    if style == "text":
        content = "".join(alert.text() + "\n" for alert in alerts)
    else:
        content = "".join(csv_line(alert.row()) for alert in alerts)
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            content = csv_line(CSV_COLUMNS) + content
    write_text(path, content, mode="a")


# ---------------------------------------------------------------- commands

def command_scan(args):
    if args.alerts is not None:
        check_writable_place(args.alerts)
    state = load_state(args.state)
    rules_path, *logs = args.positional
    rules = load_rules(rules_path)
    paths = find_log_files(logs, args.name)

    entries = []
    line_count = 0
    for path in paths:
        new, file_state = read_new_lines(
            path, state["files"].get(path), args.from_end)
        line_count += len(new)
        for part, number, text in new:
            entry = parse_entry(text, path, part, number)
            if entry:
                entries.append(entry)
        if file_state:
            state["files"][path] = file_state
        else:
            state["files"].pop(path, None)

    alerts = apply_rules(rules, entries, state["rules"])
    state["rules"] = pruned_memory(state["rules"], rules)

    if alerts and args.alerts is not None:
        append_alerts(args.alerts, alerts, args.format)
    save_state(args.state, state)
    for alert in alerts:
        print(alert.text())
    print(f"files: {len(paths)}, lines: {line_count}, "
          f"entries: {len(entries)}, alerts: {len(alerts)}")
    return 1 if alerts and args.fail else 0


def is_below(path, folder):
    """Whether the normalised `path` lies below the normalised `folder`."""
    if folder == ".":
        rest = None if os.path.isabs(path) else path
    else:
        prefix = folder.rstrip("/") + "/"
        rest = path[len(prefix):] if path.startswith(prefix) else None
    return bool(rest) and rest != ".." and not rest.startswith("../")


def command_forget(args):
    if not args.positional and not args.rules:
        raise Error("forget needs a PATH or --rules")
    state = load_state(args.state)
    doomed = set()
    for argument in args.positional:
        target = os.path.normpath(argument)
        matches = {path for path in state["files"]
                   if argument and (path == target or is_below(path, target))}
        if not matches:
            raise Error(f"not in the state: {argument}")
        doomed |= matches
    for path in doomed:
        del state["files"][path]
    if args.rules:
        state["rules"] = {}
    save_state(args.state, state)
    print(f"forgot {len(doomed)} files")
    return 0


def command_status(args):
    state = load_state(args.state)
    lines = [f"file {path} lines={info['lines']} bytes={info['bytes']}"
             for path, info in sorted(state["files"].items())]
    for rule, groups in sorted(state["rules"].items()):
        for group, record in sorted(groups.items()):
            last = record["last"] if record["last"] is not None else "never"
            lines.append(
                f"rule {rule} {group} hits={len(record['hits'])} last={last}")
    for line in lines:
        print(line)
    return 0


# ---------------------------------------------------------------- command line

@dataclass
class Arguments:
    positional: list = field(default_factory=list)
    state: str = "logwatch.json"
    name: list = field(default_factory=list)
    alerts: str = None
    format: str = "text"
    from_end: bool = False
    fail: bool = False
    rules: bool = False


FLAGS = {"--from-end", "--fail", "--rules"}

# command: (function, least and most arguments, own options)
COMMANDS = {
    "scan": (command_scan, 2, None,
             {"--name", "--alerts", "--format", "--from-end", "--fail"}),
    "forget": (command_forget, 0, None, {"--rules"}),
    "status": (command_status, 0, 0, set()),
}


def parse_command_line(argv):
    if not argv or argv[0] not in COMMANDS:
        raise Error("usage: logwatch.py scan|forget|status ...")
    function, least, most, options = COMMANDS[argv[0]]
    args = Arguments()
    words = argv[1:]
    while words and not words[0].startswith("--"):
        args.positional.append(words.pop(0))
    if len(args.positional) < least or (
            most is not None and len(args.positional) > most):
        raise Error("wrong number of arguments")
    while words:
        option = words.pop(0)
        if option not in options | {"--state"}:
            raise Error(f"unexpected argument: {option}")
        name = option[2:].replace("-", "_")
        if option in FLAGS:
            setattr(args, name, True)
            continue
        if not words:
            raise Error(f"{option} needs a value")
        value = words.pop(0)
        if option == "--format" and value not in ("text", "csv"):
            raise Error(f"bad format: {value}")
        if option == "--name":
            args.name.append(value)
        else:
            setattr(args, name, value)
    return function, args


def main(argv):
    try:
        function, args = parse_command_line(argv)
        return function(args)
    except (Error, OSError) as error:
        print(f"logwatch.py: {error}", file=sys.stderr)
        return 2
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        print(f"logwatch.py: bad state file: {error!r}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
