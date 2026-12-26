#!/usr/bin/env python3
"""Watch growing log files and raise alerts.

Usage: logwatch.py {scan|forget|status} ARGUMENTS [options]

A scan reads and evaluates everything first and writes the alerts and the
state only at the end, so an error leaves all files as they were.
"""

import datetime
import json
import os
import posixpath
import re
import sys
from dataclasses import dataclass, field

LEVELS = ("DEBUG", "INFO", "WARN", "ERROR", "FATAL")  # lowest first
GROUP_KINDS = ("all", "source", "level", "file")
CSV_COLUMNS = ("time", "rule", "group", "hits", "place", "level", "source",
               "message")
OLD_SUFFIX = ".1"  # where log rotation puts the previous file

ENTRY_RE = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}) "
    r"(%s) ([^ :]+): (.*)" % "|".join(LEVELS), re.S)
SECTION_RE = re.compile(r"\[([A-Za-z0-9_-]+)\]")


class LogwatchError(Exception):
    """Ends the run with exit status 2 and no changes."""


def decode(data):
    return data.decode("utf-8", "surrogateescape")


def encode(text):
    return text.encode("utf-8", "surrogateescape")


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def shortest(path):
    if not path:
        raise LogwatchError("empty path")
    path = posixpath.normpath(path)
    return path[1:] if path.startswith("//") else path


def wildcard(pattern):
    parts = {"*": ".*", "?": "."}
    return re.compile(
        "".join(parts.get(c, re.escape(c)) for c in pattern), re.S)


def check_writable(path):
    """Fail early if a file cannot be put at this path."""
    if os.path.isdir(path):
        raise LogwatchError("%s is a folder" % path)
    parent = os.path.dirname(path)
    while parent and parent != os.path.dirname(parent):
        if os.path.lexists(parent) and not os.path.isdir(parent):
            raise LogwatchError("%s is not a folder" % parent)
        parent = os.path.dirname(parent)


def write_file(path, data, mode="wb"):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, mode) as handle:
        handle.write(data)


# ----------------------------------------------------------------------- state

def load_state(path):
    if not os.path.exists(path):
        return {"files": {}, "rules": {}}
    try:
        state = json.loads(read_bytes(path))
    except ValueError as error:
        raise LogwatchError("bad state file: %s" % error)
    if (not isinstance(state, dict) or set(state) != {"files", "rules"}
            or not all(isinstance(v, dict) for v in state.values())):
        raise LogwatchError("bad state file %s" % path)
    return state


def save_state(path, state):
    text = json.dumps(state, indent=2, sort_keys=True,
                      separators=(",", ": "))
    write_file(path, encode(text + "\n"))


# ----------------------------------------------------------------------- rules

@dataclass
class Rule:
    name: str
    level: str = LEVELS[0]
    source: re.Pattern = None
    contains: list = field(default_factory=list)
    excludes: list = field(default_factory=list)  # the key "not"
    count: int = 1
    within: int = 60
    pause: int = 0
    group: str = "all"

    def matches(self, entry):
        return (LEVELS.index(entry.level) >= LEVELS.index(self.level)
                and (self.source is None
                     or self.source.fullmatch(entry.source) is not None)
                and all(text in entry.message for text in self.contains)
                and not any(text in entry.message for text in self.excludes))

    def group_of(self, entry):
        return {"all": "all", "source": entry.source,
                "level": entry.level, "file": entry.path}[self.group]


def set_rule_key(rule, key, value):
    """Apply one "KEY = VALUE" line; return False if it is not valid."""
    if key == "contains":
        rule.contains.append(value)
    elif key == "not":
        rule.excludes.append(value)
    elif key == "level" and value in LEVELS:
        rule.level = value
    elif key == "source":
        rule.source = wildcard(value)
    elif key == "group" and value in GROUP_KINDS:
        rule.group = value
    elif key in ("count", "within", "pause") and re.fullmatch("[0-9]+", value):
        number = int(value)
        if number == 0 and key != "pause":
            return False
        setattr(rule, key, number)
    else:
        return False
    return True


def load_rules(path):
    rules, seen = {}, set()
    rule = None
    for number, raw in enumerate(decode(read_bytes(path)).split("\n"), 1):
        line = raw.strip(" ")
        if not line or line.startswith("#"):
            continue
        valid = False
        section = SECTION_RE.fullmatch(line)
        if section:
            name = section.group(1)
            if name not in rules:
                rule = rules[name] = Rule(name)
                seen = set()
                valid = True
        elif rule is not None:
            key, separator, value = (p.strip(" ") for p in line.partition("="))
            repeated = key in seen and key not in ("contains", "not")
            seen.add(key)
            valid = bool(separator and value and not repeated
                         and set_rule_key(rule, key, value))
        if not valid:
            raise LogwatchError("%s:%d: bad line" % (path, number))
    return list(rules.values())


# ------------------------------------------------------------------- log files

@dataclass
class Line:
    path: str      # the log the line belongs to
    from_old: bool  # read from the rotated file path + ".1"
    number: int
    text: str


@dataclass
class Entry:
    time: str
    path: str
    from_old: bool
    number: int
    level: str
    source: str
    message: str

    def sort_key(self):
        return (self.time, self.path, not self.from_old, self.number)

    def place(self):
        suffix = OLD_SUFFIX if self.from_old else ""
        return "%s%s:%d" % (self.path, suffix, self.number)


def parse_time(text):
    """Seconds since year 1, or None if there is no such date and time."""
    try:
        moment = datetime.datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return int((moment - datetime.datetime.min).total_seconds())


def parse_entry(line):
    match = ENTRY_RE.fullmatch(line.text)
    if not match or parse_time(match.group(1)) is None:
        return None
    time, level, source, message = match.groups()
    return Entry(time, line.path, line.from_old, line.number,
                 level, source, message)


def find_logs(arguments, names):
    patterns = [wildcard(name) for name in names or ["*.log"]]
    found = set()

    def raise_error(error):
        raise error

    for argument in arguments:
        path = shortest(argument)
        if os.path.isfile(path):
            found.add(path)
        elif os.path.isdir(path):
            for folder, _, files in os.walk(path, onerror=raise_error):
                for name in files:
                    full = os.path.join(folder, name)
                    if (os.path.isfile(full)
                            and any(p.fullmatch(name) for p in patterns)):
                        found.add(shortest(full))
        else:
            raise LogwatchError("no such log: %s" % argument)
    return sorted(found)


def complete_lines(data):
    """The lines that end with LF, without it."""
    return data.split(b"\n")[:-1]


def has_read_part(data, record):
    """Is data the file that record describes, possibly grown?"""
    return (len(data) >= record["bytes"]
            and data.split(b"\n", 1)[0] == encode(record["first"]))


def read_log(path, record, from_end):
    """Return the new lines of one log and its new record (or None)."""
    data = read_bytes(path)
    offset, count, rest_of_old = 0, 0, []
    if record is not None and has_read_part(data, record):
        offset, count = record["bytes"], record["lines"]
        from_end = False
    elif record is not None:  # the file has been replaced
        old_path = path + OLD_SUFFIX
        if os.path.isfile(old_path):
            old = read_bytes(old_path)
            if has_read_part(old, record):
                rest = old[record["bytes"]:]
                if rest and not rest.endswith(b"\n"):
                    rest += b"\n"
                rest_of_old = [
                    Line(path, True, number, decode(text))
                    for number, text in enumerate(complete_lines(rest),
                                                  record["lines"] + 1)]
        from_end = False

    lines = complete_lines(data[offset:])
    total = count + len(lines)
    new_record = None
    if total:
        new_record = {
            "bytes": data.rfind(b"\n") + 1,
            "first": decode(data.split(b"\n", 1)[0]),
            "lines": total,
        }
    if from_end:  # only possible for a file not seen before
        return [], new_record
    new_lines = [Line(path, False, number, decode(text))
                 for number, text in enumerate(lines, count + 1)]
    return rest_of_old + new_lines, new_record


# ---------------------------------------------------------------------- alerts

@dataclass
class Alert:
    rule: str
    group: str
    hits: int
    entry: Entry

    def fields(self):
        entry = self.entry
        return (entry.time, self.rule, self.group, str(self.hits),
                entry.place(), entry.level, entry.source, entry.message)

    def text(self):
        return "%s %s %s hits=%s %s %s %s: %s" % self.fields()


def add_hit(rule, record, time):
    """Count a hit at time; return the number of hits if it raises an alert."""
    now = parse_time(time)
    if rule.pause and record["last"] is not None:
        if now < parse_time(record["last"]) + rule.pause:
            return None
    record["hits"] = [t for t in record["hits"] + [time]
                      if parse_time(t) > now - rule.within]
    number = len(record["hits"])
    if number < rule.count:
        return None
    record["hits"], record["last"] = [], time
    return number


def evaluate(entries, rules, rule_states):
    alerts = []
    for entry in sorted(entries, key=Entry.sort_key):
        for rule in rules:
            if not rule.matches(entry):
                continue
            group = rule.group_of(entry)
            groups = rule_states.setdefault(rule.name, {})
            record = groups.setdefault(group, {"hits": [], "last": None})
            number = add_hit(rule, record, entry.time)
            if number is not None:
                alerts.append(Alert(rule.name, group, number, entry))
    return alerts


def csv_row(fields):
    quoted = ('"%s"' % f.replace('"', '""') if "," in f or '"' in f else f
              for f in fields)
    return ",".join(quoted)


def append_alerts(path, alerts, style):
    old = read_bytes(path) if os.path.exists(path) else b""
    if style == "csv":
        rows = [csv_row(alert.fields()) for alert in alerts]
        if not old:
            rows.insert(0, csv_row(CSV_COLUMNS))
    else:
        rows = [alert.text() for alert in alerts]
    start = "\n" if old and not old.endswith(b"\n") else ""
    write_file(path, encode(start + "".join(r + "\n" for r in rows)), "ab")


# -------------------------------------------------------------------- commands

def command_scan(args):
    if len(args.positionals) < 2:
        raise LogwatchError("scan needs RULES and a LOG")
    style = args.get("--format", "text")
    if style not in ("text", "csv"):
        raise LogwatchError("bad format %s" % style)
    rules_path, *log_arguments = args.positionals
    rules = load_rules(shortest(rules_path))
    logs = find_logs(log_arguments, args.all("--name"))
    state_path = args.state()
    state = load_state(state_path)

    lines = []
    for path in logs:
        new_lines, record = read_log(
            path, state["files"].get(path), "--from-end" in args.flags)
        lines += new_lines
        if record is None:
            state["files"].pop(path, None)
        else:
            state["files"][path] = record
    entries = [e for e in map(parse_entry, lines) if e is not None]

    names = {rule.name for rule in rules}
    state["rules"] = {name: groups for name, groups in state["rules"].items()
                      if name in names}
    alerts = evaluate(entries, rules, state["rules"])

    alerts_path = args.get("--alerts")
    if alerts_path is not None:
        alerts_path = shortest(alerts_path)
    check_writable(state_path)
    if alerts and alerts_path is not None:
        check_writable(alerts_path)
        append_alerts(alerts_path, alerts, style)
    save_state(state_path, state)

    for alert in alerts:
        print(alert.text())
    print("files: %d, lines: %d, entries: %d, alerts: %d"
          % (len(logs), len(lines), len(entries), len(alerts)))
    return 1 if alerts and "--fail" in args.flags else 0


def files_named(path, stored):
    """The stored files that a PATH of forget stands for."""
    if path in stored:
        return [path]
    if path == ".":
        return [p for p in stored
                if not p.startswith("/") and not p.startswith("../")]
    return [p for p in stored if p.startswith(path.rstrip("/") + "/")]


def command_forget(args):
    if not args.positionals and "--rules" not in args.flags:
        raise LogwatchError("forget needs a PATH or --rules")
    state_path = args.state()
    state = load_state(state_path)
    removed = set()
    for argument in args.positionals:
        matches = files_named(shortest(argument), state["files"])
        if not matches:
            raise LogwatchError("no stored file fits %s" % argument)
        removed.update(matches)
    for path in removed:
        del state["files"][path]
    if "--rules" in args.flags:
        state["rules"] = {}
    check_writable(state_path)
    save_state(state_path, state)
    print("forgot %d files" % len(removed))
    return 0


def command_status(args):
    if args.positionals:
        raise LogwatchError("status takes no arguments")
    state = load_state(args.state())
    for path, record in sorted(state["files"].items()):
        print("file %s lines=%d bytes=%d"
              % (path, record["lines"], record["bytes"]))
    for name, groups in sorted(state["rules"].items()):
        for group, record in sorted(groups.items()):
            last = "never" if record["last"] is None else record["last"]
            print("rule %s %s hits=%d last=%s"
                  % (name, group, len(record["hits"]), last))
    return 0


# ---------------------------------------------------------------- command line

# command: (function, options that take a value, flags)
COMMANDS = {
    "scan": (command_scan, ("--name", "--alerts", "--format"),
             ("--from-end", "--fail")),
    "forget": (command_forget, (), ("--rules",)),
    "status": (command_status, (), ()),
}


@dataclass
class Arguments:
    positionals: list = field(default_factory=list)
    values: dict = field(default_factory=dict)  # option -> list of values
    flags: set = field(default_factory=set)

    def all(self, option):
        return self.values.get(option, [])

    def get(self, option, default=None):
        return self.values[option][-1] if option in self.values else default

    def state(self):
        return shortest(self.get("--state", "logwatch.json"))


def parse_args(argv, options, flags):
    args = Arguments()
    rest = iter(argv)
    in_options = False
    for arg in rest:
        if arg in flags:
            args.flags.add(arg)
        elif arg in options or arg == "--state":
            value = next(rest, None)
            if value is None:
                raise LogwatchError("%s needs a value" % arg)
            args.values.setdefault(arg, []).append(value)
        elif arg.startswith("--") or in_options:
            raise LogwatchError("unexpected argument %s" % arg)
        else:
            args.positionals.append(arg)
            continue
        in_options = True
    return args


def run(argv):
    if not argv or argv[0] not in COMMANDS:
        raise LogwatchError("usage: logwatch.py scan|forget|status ...")
    command, options, flags = COMMANDS[argv[0]]
    return command(parse_args(argv[1:], options, flags))


def main():
    sys.stdout.reconfigure(errors="surrogateescape")
    sys.stderr.reconfigure(errors="backslashreplace")
    try:
        return run(sys.argv[1:])
    except (LogwatchError, OSError, RecursionError) as error:
        print("logwatch.py: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
