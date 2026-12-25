"""Watch growing log files and raise alerts."""
import argparse
import datetime
import json
import os
import re
import sys

LEVELS = ["DEBUG", "INFO", "WARN", "ERROR", "FATAL"]
GROUPS = ["all", "source", "level", "file"]
ENTRY_RE = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2}) ([01][0-9]|2[0-3]):([0-5][0-9]):([0-5][0-9])"
    r" (%s) ([^ :]+): (.*)" % "|".join(LEVELS))
SECTION_RE = re.compile(r"\[([A-Za-z0-9_-]+)\]")
COLUMNS = ["time", "rule", "group", "hits", "place", "level", "source",
           "message"]


class Failure(Exception):
    """An error with exit status 2."""


def read_bytes(path):
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except OSError as error:
        raise Failure("cannot read %s: %s" % (path, error))


def make_folder_for(path):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)


def fits(text, pattern):
    parts = {"*": ".*", "?": "."}
    regex = "".join(parts.get(c, re.escape(c)) for c in pattern)
    return re.fullmatch(regex, text, re.DOTALL) is not None


# ---------------------------------------------------------------- times

def seconds(text):
    """Seconds since the first day for a time in the form of the log."""
    day = datetime.date(int(text[:4]), int(text[5:7]), int(text[8:10]))
    hour, minute, second = (int(part) for part in text[11:].split(":"))
    return day.toordinal() * 86400 + hour * 3600 + minute * 60 + second


# ---------------------------------------------------------------- rules

class Rule:
    def __init__(self, name):
        self.name = name
        self.level = "DEBUG"
        self.source = "*"
        self.contains = []
        self.excluded = []
        self.count = 1
        self.within = 60
        self.pause = 0
        self.group = "all"

    def set(self, key, value):
        if key == "contains":
            self.contains.append(value)
        elif key == "not":
            self.excluded.append(value)
        elif key == "source":
            self.source = value
        elif key in ("level", "group"):
            if value not in (LEVELS if key == "level" else GROUPS):
                raise Failure("bad %s %s" % (key, value))
            setattr(self, key, value)
        elif key in ("count", "within", "pause"):
            if not re.fullmatch("[0-9]+", value):
                raise Failure("bad number %s" % value)
            if int(value) == 0 and key != "pause":
                raise Failure("%s must be at least 1" % key)
            setattr(self, key, int(value))
        else:
            raise Failure("unknown key %s" % key)

    def is_hit(self, entry):
        return (LEVELS.index(entry.level) >= LEVELS.index(self.level)
                and fits(entry.source, self.source)
                and all(text in entry.message for text in self.contains)
                and not any(text in entry.message for text in self.excluded))

    def group_of(self, entry):
        return {"all": "all", "source": entry.source, "level": entry.level,
                "file": entry.path}[self.group]


def load_rules(path):
    rules = []
    used = set()
    text = read_bytes(path).decode("ascii", "replace")
    for number, line in enumerate(text.split("\n"), 1):
        line = line.strip(" ")
        if not line or line.startswith("#"):
            continue
        section = SECTION_RE.fullmatch(line)
        if section:
            name = section.group(1)
            if any(rule.name == name for rule in rules):
                raise Failure("%s:%d: rule %s again" % (path, number, name))
            rules.append(Rule(name))
            used = set()
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(" "), value.strip(" ")
        if not value or not rules:
            raise Failure("%s:%d: bad line" % (path, number))
        if key in used and key not in ("contains", "not"):
            raise Failure("%s:%d: %s again" % (path, number, key))
        used.add(key)
        rules[-1].set(key, value)
    return rules


# ---------------------------------------------------------------- state

def load_state(path):
    if not os.path.exists(path):
        return {"files": {}, "rules": {}}
    try:
        state = json.loads(read_bytes(path))
    except ValueError as error:
        raise Failure("%s: %s" % (path, error))
    if (not isinstance(state, dict) or set(state) != {"files", "rules"}
            or not all(isinstance(part, dict) for part in state.values())):
        raise Failure("%s is not a state file" % path)
    return state


def save_state(path, state):
    make_folder_for(path)
    with open(path, "w", encoding="ascii", newline="") as handle:
        handle.write(json.dumps(state, indent=2, sort_keys=True) + "\n")


# ------------------------------------------------------------ log files

class Entry:
    def __init__(self, path, place, order, fields):
        self.path = path      # the log file, also for lines of an old file
        self.place = place    # PATH:LINE as shown
        self.time, self.level, self.source, self.message = fields
        self.seconds = seconds(self.time)
        self.order = (self.seconds, path) + order


def parse_entry(line):
    """Return (time, level, source, message) or None."""
    match = ENTRY_RE.fullmatch(line)
    if not match:
        return None
    try:
        datetime.date(*(int(part) for part in match.groups()[:3]))
    except ValueError:
        return None
    return (line[:19],) + match.groups()[6:]


def find_logs(arguments, patterns):
    found = set()
    for argument in arguments:
        if os.path.isfile(argument):
            found.add(os.path.normpath(argument))
        elif os.path.isdir(argument):
            for where, _, names in os.walk(argument):
                for name in names:
                    if any(fits(name, pattern) for pattern in patterns):
                        found.add(os.path.normpath(os.path.join(where, name)))
        else:
            raise Failure("%s does not exist" % argument)
    return sorted(found)


def continues(data, known):
    """Is data the file that the state knows, perhaps longer?"""
    first = data.split(b"\n", 1)[0].decode("ascii", "replace")
    return len(data) >= known["bytes"] and first == known["first"]


class LogReader:
    """Reads the new lines of log files and keeps their state up to date."""

    def __init__(self, files, from_end):
        self.files = files
        self.from_end = from_end
        self.entries = []
        self.lines = 0

    def read(self, path):
        data = read_bytes(path)
        known = self.files.pop(path, None)
        start, line = 0, 0
        skip = known is None and self.from_end
        if known is not None and continues(data, known):
            start, line = known["bytes"], known["lines"]
        elif known is not None and os.path.isfile(path + ".1"):
            old = read_bytes(path + ".1")
            if continues(old, known):
                rest = old[known["bytes"]:]
                if rest and not rest.endswith(b"\n"):
                    rest += b"\n"
                self.take(rest, path, path + ".1", known["lines"], 0)
        end = data.rfind(b"\n") + 1
        new = data[start:end]
        if not skip:
            self.take(new, path, path, line, 1)
        if end:
            self.files[path] = {
                "bytes": end,
                "first": data.split(b"\n", 1)[0].decode("ascii", "replace"),
                "lines": line + new.count(b"\n"),
            }

    def take(self, data, path, shown, line, part):
        for text in data.decode("ascii", "replace").split("\n")[:-1]:
            line += 1
            self.lines += 1
            fields = parse_entry(text)
            if fields:
                place = "%s:%d" % (shown, line)
                self.entries.append(Entry(path, place, (part, line), fields))


# --------------------------------------------------------------- alerts

def check_entry(rule, entry, groups):
    """Count a hit; return the number of hits if there is an alert, or 0."""
    group = groups.setdefault(rule.group_of(entry), {"hits": [], "last": None})
    now = entry.seconds
    if (rule.pause and group["last"] is not None
            and now < seconds(group["last"]) + rule.pause):
        return 0
    hits = [time for time in group["hits"] + [entry.time]
            if seconds(time) > now - rule.within]
    if len(hits) < rule.count:
        group["hits"] = hits
        return 0
    group["hits"] = []
    group["last"] = entry.time
    return len(hits)


def find_alerts(rules, entries, state_rules):
    """Return the alerts as lists of texts in the order of COLUMNS."""
    alerts = []
    for entry in sorted(entries, key=lambda entry: entry.order):
        for rule in rules:
            if not rule.is_hit(entry):
                continue
            hits = check_entry(rule, entry, state_rules.setdefault(rule.name, {}))
            if hits:
                alerts.append([entry.time, rule.name, rule.group_of(entry),
                               str(hits), entry.place, entry.level,
                               entry.source, entry.message])
    return alerts


def format_text(alert):
    return "%s %s %s hits=%s %s %s %s: %s" % tuple(alert)


def format_csv(row):
    return ",".join('"%s"' % field.replace('"', '""')
                    if "," in field or '"' in field else field for field in row)


def append_alerts(path, alerts, style):
    if style == "csv":
        lines = [format_csv(alert) for alert in alerts]
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            lines.insert(0, format_csv(COLUMNS))
    else:
        lines = [format_text(alert) for alert in alerts]
    make_folder_for(path)
    with open(path, "a", encoding="ascii", newline="") as handle:
        handle.write("".join(line + "\n" for line in lines))


# ------------------------------------------------------------- commands

def command_scan(options, state):
    rules = load_rules(options.rules)
    logs = find_logs(options.logs, options.name or ["*.log"])
    reader = LogReader(state["files"], options.from_end)
    for path in logs:
        reader.read(path)
    names = {rule.name for rule in rules}
    state["rules"] = {name: groups for name, groups in state["rules"].items()
                      if name in names}
    alerts = find_alerts(rules, reader.entries, state["rules"])
    if options.alerts is not None and alerts:
        append_alerts(options.alerts, alerts, options.format)
    save_state(options.state, state)
    for alert in alerts:
        print(format_text(alert))
    print("files: %d, lines: %d, entries: %d, alerts: %d"
          % (len(logs), reader.lines, len(reader.entries), len(alerts)))
    return 1 if options.fail and alerts else 0


def command_status(options, state):
    for path, known in sorted(state["files"].items()):
        print("file %s lines=%d bytes=%d" % (path, known["lines"], known["bytes"]))
    for name, groups in sorted(state["rules"].items()):
        for group, data in sorted(groups.items()):
            print("rule %s %s hits=%d last=%s"
                  % (name, group, len(data["hits"]), data["last"] or "never"))
    return 0


def command_forget(options, state):
    if not options.paths and not options.rules:
        raise Failure("nothing to forget")
    chosen = set()
    for path in map(os.path.normpath, options.paths):
        fitting = [known for known in state["files"]
                   if known == path or known.startswith(path + "/")]
        if not fitting:
            raise Failure("%s is not in the state" % path)
        chosen.update(fitting)
    for path in chosen:
        del state["files"][path]
    if options.rules:
        state["rules"] = {}
    save_state(options.state, state)
    print("forgot %d files" % len(chosen))
    return 0


# --------------------------------------------------------- command line

def parse_arguments():
    parser = argparse.ArgumentParser(prog="logwatch.py", allow_abbrev=False)
    commands = parser.add_subparsers(required=True)

    def command(name, function):
        sub = commands.add_parser(name, allow_abbrev=False)
        sub.add_argument("--state", default="logwatch.json")
        sub.set_defaults(function=function)
        return sub

    sub = command("scan", command_scan)
    sub.add_argument("rules")
    sub.add_argument("logs", nargs="+")
    sub.add_argument("--name", action="append")
    sub.add_argument("--alerts")
    sub.add_argument("--format", choices=["text", "csv"], default="text")
    sub.add_argument("--from-end", action="store_true")
    sub.add_argument("--fail", action="store_true")

    command("status", command_status)

    sub = command("forget", command_forget)
    sub.add_argument("paths", nargs="*")
    sub.add_argument("--rules", action="store_true")
    return parser.parse_args()


def main():
    options = parse_arguments()
    try:
        return options.function(options, load_state(options.state))
    except Failure as failure:
        print("logwatch.py: %s" % failure, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
