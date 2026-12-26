#!/usr/bin/env python3
"""logwatch.py - watch growing log files and raise alerts.

Commands: scan, forget, status. Every error is found before anything is
written; it gives exit status 2.
"""

import json
import os
import re
import sys

LEVELS = ["DEBUG", "INFO", "WARN", "ERROR", "FATAL"]
ENTRY_RE = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}) "
    r"(DEBUG|INFO|WARN|ERROR|FATAL) ([^ :]+): (.*)", re.DOTALL)
RULE_NAME_RE = re.compile(r"\[([A-Za-z0-9_\-]+)\]")
NUMBER_RE = re.compile(r"[0-9]+")
COLUMNS = "time,rule,group,hits,place,level,source,message"


class WatchError(Exception):
    """Any error that ends the program with status 2."""


class Arguments:
    def __init__(self, command):
        self.command = command
        self.positionals = []
        self.names = []
        self.state = "logwatch.json"
        self.alerts = ""
        self.has_alerts = False
        self.format = "text"
        self.from_end = False
        self.fail = False
        self.rules = False


class Rule:
    def __init__(self, name):
        self.name = name
        self.level = -1
        self.source = ""
        self.contains = []
        self.excluded = []
        self.count = 1
        self.within = 60
        self.pause = 0
        self.group = "all"


class Entry:
    def __init__(self, time, seconds, level, source, message):
        self.time = time
        self.seconds = seconds
        self.level = level
        self.source = source
        self.message = message
        # Where it was found; `part` is 0 for the rest of a rotated file.
        self.path = ""
        self.part = 1
        self.line = 0


class Alert:
    def __init__(self, rule, group, hits, entry):
        self.rule = rule
        self.group = group
        self.hits = hits
        self.entry = entry

    def place(self):
        path = self.entry.path
        if self.entry.part == 0:
            path += ".1"
        return path + ":" + str(self.entry.line)

    def text(self):
        entry = self.entry
        return (entry.time + " " + self.rule + " " + self.group + " hits=" + str(self.hits)
                + " " + self.place() + " " + entry.level + " " + entry.source + ": "
                + entry.message)

    def csv(self):
        entry = self.entry
        fields = [entry.time, self.rule, self.group, str(self.hits), self.place(),
                  entry.level, entry.source, entry.message]
        return ",".join([csv_field(field) for field in fields])


class Totals:
    def __init__(self):
        self.files = 0
        self.lines = 0
        self.entries = []


# -------------------------------------------------------------------- files

def read_file(path):
    """Read a file; latin-1 makes one character of every byte."""
    with open(path, "rb") as handle:
        return handle.read().decode("latin-1")


def write_file(path, text, mode):
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)
    with open(path, mode) as handle:
        handle.write(text.encode("latin-1", "replace"))


def check_writable(path):
    if os.path.isdir(path):
        raise WatchError(path + " is a folder")
    above = os.path.dirname(path)
    while above != "" and above != "/":
        if os.path.exists(above) and not os.path.isdir(above):
            raise WatchError(above + " is not a folder")
        above = os.path.dirname(above)


def shortest(path):
    if path == "":
        raise WatchError("empty path")
    short = os.path.normpath(path)
    if short.startswith("//"):
        short = short[1:]
    return short


def pattern_fits(pattern, text):
    pieces = []
    for char in pattern:
        if char == "*":
            pieces.append(".*")
        elif char == "?":
            pieces.append(".")
        else:
            pieces.append(re.escape(char))
    return re.compile("".join(pieces), re.DOTALL).fullmatch(text) is not None


# ---------------------------------------------------------------- arguments

def parse_arguments(argv):
    if len(argv) == 0 or argv[0] not in ["scan", "forget", "status"]:
        raise WatchError("usage: logwatch.py scan|forget|status ...")
    arguments = Arguments(argv[0])
    command = arguments.command
    index = 1
    while index < len(argv) and not argv[index].startswith("--"):
        arguments.positionals.append(argv[index])
        index += 1
    while index < len(argv):
        option = argv[index]
        index += 1
        if command == "scan" and option == "--from-end":
            arguments.from_end = True
        elif command == "scan" and option == "--fail":
            arguments.fail = True
        elif command == "forget" and option == "--rules":
            arguments.rules = True
        elif option == "--state" or (command == "scan" and option in ["--name", "--alerts", "--format"]):
            if index >= len(argv):
                raise WatchError("missing value for " + option)
            value = argv[index]
            index += 1
            if option == "--state":
                arguments.state = value
            elif option == "--name":
                arguments.names.append(value)
            elif option == "--alerts":
                arguments.alerts = value
                arguments.has_alerts = True
            else:
                arguments.format = value
        else:
            raise WatchError("unexpected argument " + option)
    count = len(arguments.positionals)
    if command == "scan" and count < 2:
        raise WatchError("scan needs RULES and LOG")
    if command == "status" and count > 0:
        raise WatchError("status takes no arguments")
    if command == "forget" and count == 0 and not arguments.rules:
        raise WatchError("forget needs a PATH or --rules")
    if arguments.format not in ["text", "csv"]:
        raise WatchError("bad format " + arguments.format)
    return arguments


# -------------------------------------------------------------------- rules

def parse_number(value, minimum):
    if NUMBER_RE.fullmatch(value) is None or int(value) < minimum:
        raise WatchError("bad number " + value)
    return int(value)


def set_key(rule, key, value):
    if key == "contains":
        rule.contains.append(value)
    elif key == "not":
        rule.excluded.append(value)
    elif key == "level":
        if value not in LEVELS:
            raise WatchError("bad level " + value)
        rule.level = LEVELS.index(value)
    elif key == "source":
        rule.source = value
    elif key == "count":
        rule.count = parse_number(value, 1)
    elif key == "within":
        rule.within = parse_number(value, 1)
    elif key == "pause":
        rule.pause = parse_number(value, 0)
    elif key == "group":
        if value not in ["all", "source", "level", "file"]:
            raise WatchError("bad group " + value)
        rule.group = value
    else:
        raise WatchError("unknown key " + key)


def parse_rules(path):
    rules = []
    names = []
    seen = []
    for raw in read_file(path).split("\n"):
        line = raw.strip(" ")
        if line == "" or line.startswith("#"):
            continue
        match = RULE_NAME_RE.fullmatch(line)
        if match is not None:
            name = match.group(1)
            if name in names:
                raise WatchError("rule twice: " + name)
            names.append(name)
            rules.append(Rule(name))
            seen = []
            continue
        key, separator, value = line.partition("=")
        key = key.strip(" ")
        value = value.strip(" ")
        if separator == "" or value == "" or len(rules) == 0:
            raise WatchError("bad line in rules: " + line)
        if key in seen and key != "contains" and key != "not":
            raise WatchError("key twice: " + key)
        seen.append(key)
        set_key(rules[-1], key, value)
    return rules


# ------------------------------------------------------------------ entries

def day_number(year, month, day):
    """Days since a fixed day, for the Gregorian calendar."""
    if month < 3:
        year -= 1
        month += 12
    return (365 * year + year // 4 - year // 100 + year // 400
            + (153 * (month - 3) + 2) // 5 + day)


def seconds_of(time):
    """Seconds of "YYYY-MM-DD HH:MM:SS"."""
    days = day_number(int(time[0:4]), int(time[5:7]), int(time[8:10]))
    return days * 86400 + int(time[11:13]) * 3600 + int(time[14:16]) * 60 + int(time[17:19])


def is_real_time(time):
    year = int(time[0:4])
    month = int(time[5:7])
    day = int(time[8:10])
    if year < 1 or month < 1 or month > 12:
        return False
    lengths = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0):
        lengths[1] = 29
    if day < 1 or day > lengths[month - 1]:
        return False
    return int(time[11:13]) <= 23 and int(time[14:16]) <= 59 and int(time[17:19]) <= 59


def take_lines(lines, path, part, lines_before, totals):
    """Count new lines and keep those that are entries."""
    number = lines_before
    for line in lines:
        number += 1
        totals.lines += 1
        match = ENTRY_RE.fullmatch(line)
        if match is None or not is_real_time(match.group(1)):
            continue
        entry = Entry(match.group(1), seconds_of(match.group(1)), match.group(2),
                      match.group(3), match.group(4))
        entry.path = path
        entry.part = part
        entry.line = number
        totals.entries.append(entry)


def read_log(path, files, from_end, totals):
    """Read what is new in one log file and update its state in `files`."""
    data = read_file(path)
    complete = data.rfind("\n") + 1
    first = data.split("\n")[0]
    start = 0
    lines_before = 0
    skip = False
    if path not in files:
        skip = from_end
    else:
        record = files[path]
        done = record["bytes"]
        if len(data) >= done and complete > 0 and first == record["first"]:
            start = done
            lines_before = record["lines"]
        else:
            read_rotated(path, record, totals)
    lines = data[start:complete].split("\n")[:-1]
    if not skip:
        take_lines(lines, path, 1, lines_before, totals)
    if complete > 0:
        files[path] = {"bytes": complete, "first": first, "lines": lines_before + len(lines)}
    elif path in files:
        del files[path]


def read_rotated(path, record, totals):
    """Read the rest of the file that was rotated away, if it is still there."""
    old = path + ".1"
    if not os.path.isfile(old):
        return
    data = read_file(old)
    if len(data) < record["bytes"] or data.split("\n")[0] != record["first"]:
        return
    lines = data[record["bytes"]:].split("\n")
    if lines[-1] == "":
        lines.pop()
    take_lines(lines, path, 0, record["lines"], totals)


def find_logs(arguments):
    patterns = arguments.names
    if len(patterns) == 0:
        patterns = ["*.log"]
    found = {}
    for argument in arguments.positionals[1:]:
        log = shortest(argument)
        if os.path.isfile(log):
            found[log] = True
        elif os.path.isdir(log):
            for folder, _, names in os.walk(log):
                for name in names:
                    path = os.path.join(folder, name)
                    if os.path.isfile(path) and any([pattern_fits(p, name) for p in patterns]):
                        found[shortest(path)] = True
        else:
            raise WatchError("missing log " + argument)
    return sorted(found)


def entry_order(entry):
    return (entry.seconds, entry.path, entry.part, entry.line)


# ------------------------------------------------------------------- alerts

def is_hit(rule, entry):
    if LEVELS.index(entry.level) < rule.level:
        return False
    if rule.source != "" and not pattern_fits(rule.source, entry.source):
        return False
    for text in rule.contains:
        if text not in entry.message:
            return False
    for text in rule.excluded:
        if text in entry.message:
            return False
    return True


def group_of(rule, entry):
    if rule.group == "source":
        return entry.source
    if rule.group == "level":
        return entry.level
    if rule.group == "file":
        return entry.path
    return "all"


def apply_rules(rules, entries, stored):
    """Feed the entries to the rules; `stored` is the "rules" of the state."""
    alerts = []
    for entry in entries:
        for rule in rules:
            if not is_hit(rule, entry):
                continue
            group = group_of(rule, entry)
            if rule.name not in stored:
                stored[rule.name] = {}
            groups = stored[rule.name]
            if group not in groups:
                groups[group] = {"hits": [], "last": None}
            record = groups[group]
            last = record["last"]
            if rule.pause != 0 and last is not None:
                if entry.seconds < seconds_of(last) + rule.pause:
                    continue
            limit = entry.seconds - rule.within
            hits = [time for time in record["hits"] + [entry.time] if seconds_of(time) > limit]
            if len(hits) >= rule.count:
                alerts.append(Alert(rule.name, group, len(hits), entry))
                groups[group] = {"hits": [], "last": entry.time}
            else:
                groups[group] = {"hits": hits, "last": last}
    return alerts


def csv_field(field):
    if "," in field or '"' in field:
        return '"' + field.replace('"', '""') + '"'
    return field


def alert_file_text(arguments, alerts):
    """What must be added at the end of the alerts file."""
    path = arguments.alerts
    lines = []
    if arguments.format == "csv":
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            lines.append(COLUMNS)
        lines.extend([alert.csv() for alert in alerts])
    else:
        lines.extend([alert.text() for alert in alerts])
    return "".join([line + "\n" for line in lines])


# -------------------------------------------------------------------- state

def load_state(path):
    if not os.path.exists(path):
        return {"files": {}, "rules": {}}
    try:
        state = json.loads(read_file(path))
    except ValueError:
        raise WatchError("bad state file")
    if not isinstance(state, dict) or sorted(state.keys()) != ["files", "rules"]:
        raise WatchError("bad state file")
    if not isinstance(state["files"], dict) or not isinstance(state["rules"], dict):
        raise WatchError("bad state file")
    return state


def state_text(state):
    """The state as JSON, without groups and rules that hold nothing."""
    rules = {}
    for name in state["rules"]:
        groups = {}
        for group, record in state["rules"][name].items():
            if len(record["hits"]) > 0 or record["last"] is not None:
                groups[group] = record
        if len(groups) > 0:
            rules[name] = groups
    result = {"files": state["files"], "rules": rules}
    return json.dumps(result, indent=2, sort_keys=True) + "\n"


# ----------------------------------------------------------------- commands

def command_scan(arguments):
    state = load_state(arguments.state)
    rules = parse_rules(shortest(arguments.positionals[0]))
    logs = find_logs(arguments)
    totals = Totals()
    totals.files = len(logs)
    for path in logs:
        read_log(path, state["files"], arguments.from_end, totals)
    totals.entries.sort(key=entry_order)

    names = [rule.name for rule in rules]
    stored = {}
    for name in state["rules"]:
        if name in names:
            stored[name] = state["rules"][name]
    alerts = apply_rules(rules, totals.entries, stored)
    state["rules"] = stored

    check_writable(arguments.state)
    if arguments.has_alerts and len(alerts) > 0:
        check_writable(arguments.alerts)
        write_file(arguments.alerts, alert_file_text(arguments, alerts), "ab")
    write_file(arguments.state, state_text(state), "wb")

    for alert in alerts:
        print(alert.text())
    print("files: " + str(totals.files) + ", lines: " + str(totals.lines)
          + ", entries: " + str(len(totals.entries)) + ", alerts: " + str(len(alerts)))
    if arguments.fail and len(alerts) > 0:
        return 1
    return 0


def command_forget(arguments):
    state = load_state(arguments.state)
    files = state["files"]
    chosen = {}
    for argument in arguments.positionals:
        path = shortest(argument)
        below = path.rstrip("/") + "/"
        matched = [name for name in files if name == path or name.startswith(below)]
        if len(matched) == 0:
            raise WatchError("no stored file " + argument)
        for name in matched:
            chosen[name] = True
    for name in chosen:
        del files[name]
    if arguments.rules:
        state["rules"] = {}
    check_writable(arguments.state)
    write_file(arguments.state, state_text(state), "wb")
    print("forgot " + str(len(chosen)) + " files")
    return 0


def command_status(arguments):
    state = load_state(arguments.state)
    output = []
    for path in sorted(state["files"]):
        record = state["files"][path]
        output.append("file " + path + " lines=" + str(record["lines"])
                      + " bytes=" + str(record["bytes"]))
    for name in sorted(state["rules"]):
        for group in sorted(state["rules"][name]):
            record = state["rules"][name][group]
            last = record["last"]
            if last is None:
                last = "never"
            output.append("rule " + name + " " + group + " hits=" + str(len(record["hits"]))
                          + " last=" + last)
    for line in output:
        print(line)
    return 0


def run(argv):
    arguments = parse_arguments(argv)
    if arguments.command == "scan":
        return command_scan(arguments)
    if arguments.command == "forget":
        return command_forget(arguments)
    return command_status(arguments)


def main():
    try:
        status = run(sys.argv[1:])
    except (WatchError, OSError, KeyError, TypeError, ValueError) as error:
        sys.stderr.write("logwatch.py: " + str(error) + "\n")
        status = 2
    sys.exit(status)


if __name__ == "__main__":
    main()
