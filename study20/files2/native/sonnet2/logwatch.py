"""Watch growing log files and raise alerts."""
import json
import os
import sys

LEVELS = ["DEBUG", "INFO", "WARN", "ERROR", "FATAL"]
GROUP_KINDS = ["all", "source", "level", "file"]
NAME_CHARACTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
DIGITS = "0123456789"
CSV_COLUMNS = ["time", "rule", "group", "hits", "place", "level", "source", "message"]


class Failure(Exception):
    """Wrong usage or another error that ends the program with status 2."""


# ---------------------------------------------------------------- command line

class Command:
    """The command line, split into arguments and options."""

    def __init__(self, argv):
        if not argv or argv[0] not in ["scan", "forget", "status"]:
            raise Failure("expected a command: scan, forget, status")
        self.name = argv[0]
        self.arguments = []
        self.options = {}
        value_options = ["--state"]
        flag_options = []
        if self.name == "scan":
            value_options = ["--state", "--name", "--alerts", "--format"]
            flag_options = ["--from-end", "--fail"]
        elif self.name == "forget":
            flag_options = ["--rules"]
        position = 1
        while position < len(argv) and not argv[position].startswith("--"):
            self.arguments.append(argv[position])
            position += 1
        while position < len(argv):
            option = argv[position]
            if option in flag_options:
                value = ""
                position += 1
            elif option in value_options:
                if position + 1 >= len(argv):
                    raise Failure("missing value of " + option)
                value = argv[position + 1]
                position += 2
            else:
                raise Failure("unexpected argument " + option)
            if option not in self.options:
                self.options[option] = []
            self.options[option].append(value)

    def flag(self, option):
        return option in self.options

    def values(self, option):
        if option in self.options:
            return self.options[option]
        return []

    def value(self, option, default):
        if option in self.options:
            return self.options[option][-1]
        return default


# ---------------------------------------------------------------- times and patterns

def is_number(text):
    if text == "":
        return False
    for character in text:
        if character not in DIGITS:
            return False
    return True


def is_leap_year(year):
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def month_length(year, month):
    lengths = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    if month == 2 and is_leap_year(year):
        return 29
    return lengths[month - 1]


def parse_time(text):
    """The seconds of "YYYY-MM-DD HH:MM:SS", or -1 if it is no such time."""
    if len(text) != 19:
        return -1
    if text[4] != "-" or text[7] != "-" or text[10] != " " or text[13] != ":" or text[16] != ":":
        return -1
    parts = [text[0:4], text[5:7], text[8:10], text[11:13], text[14:16], text[17:19]]
    for part in parts:
        if not is_number(part):
            return -1
    year = int(parts[0])
    month = int(parts[1])
    day = int(parts[2])
    hour = int(parts[3])
    minute = int(parts[4])
    second = int(parts[5])
    if year < 1 or month < 1 or month > 12 or day < 1 or day > month_length(year, month):
        return -1
    if hour > 23 or minute > 59 or second > 59:
        return -1
    before = year - 1
    days = before * 365 + before // 4 - before // 100 + before // 400
    for earlier in range(1, month):
        days += month_length(year, earlier)
    days += day
    return ((days * 24 + hour) * 60 + minute) * 60 + second


def matches(pattern, text):
    """Whether a pattern with "*" and "?" fits the whole text."""
    p = 0
    t = 0
    star = -1
    resume = 0
    while t < len(text):
        if p < len(pattern) and pattern[p] == "*":
            star = p
            resume = t
            p += 1
        elif p < len(pattern) and (pattern[p] == "?" or pattern[p] == text[t]):
            p += 1
            t += 1
        elif star >= 0:
            p = star + 1
            resume += 1
            t = resume
        else:
            return False
    while p < len(pattern) and pattern[p] == "*":
        p += 1
    return p == len(pattern)


# ---------------------------------------------------------------- files

def read_text(path):
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as handle:
        return handle.read()


def check_writable(path):
    """Fail if a file cannot be created or replaced at this path."""
    if os.path.isdir(path):
        raise Failure("is a folder: " + path)
    folder = os.path.dirname(path)
    while folder != "" and folder != "/":
        if os.path.exists(folder) and not os.path.isdir(folder):
            raise Failure("not a folder: " + folder)
        folder = os.path.dirname(folder)


def make_parent(path):
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)


# ---------------------------------------------------------------- state

class FileState:
    """How far a log file has been read."""

    def __init__(self, size, lines, first):
        self.size = size
        self.lines = lines
        self.first = first


class GroupState:
    """The hit times and the last alert ("" for none) of a rule in one group."""

    def __init__(self):
        self.hits = []
        self.last = ""


class State:
    def __init__(self):
        self.files = {}
        self.rules = {}


def load_state(path):
    state = State()
    if not os.path.exists(path):
        return state
    if not os.path.isfile(path):
        raise Failure("bad state file " + path)
    try:
        data = json.loads(read_text(path))
    except ValueError:
        raise Failure("bad state file " + path)
    if not isinstance(data, dict) or sorted(data) != ["files", "rules"]:
        raise Failure("bad state file " + path)
    files = data["files"]
    rules = data["rules"]
    if not isinstance(files, dict) or not isinstance(rules, dict):
        raise Failure("bad state file " + path)
    for name in files:
        entry = files[name]
        state.files[name] = FileState(int(entry["bytes"]), int(entry["lines"]), str(entry["first"]))
    for rule in rules:
        groups = {}
        for group in rules[rule]:
            entry = rules[rule][group]
            progress = GroupState()
            for time in entry["hits"]:
                progress.hits.append(str(time))
            if entry["last"] is not None:
                progress.last = str(entry["last"])
            groups[group] = progress
        state.rules[rule] = groups
    return state


def json_block(opening, closing, items, indent):
    if not items:
        return opening + closing
    inner = indent + "  "
    body = ",\n".join([inner + item for item in items])
    return opening + "\n" + body + "\n" + indent + closing


def format_files(files):
    members = []
    for path in sorted(files):
        entry = files[path]
        fields = [
            "\"bytes\": " + str(entry.size),
            "\"first\": " + json.dumps(entry.first),
            "\"lines\": " + str(entry.lines),
        ]
        members.append(json.dumps(path) + ": " + json_block("{", "}", fields, "    "))
    return json_block("{", "}", members, "  ")


def format_group(progress):
    hits = [json.dumps(time) for time in progress.hits]
    last = "null"
    if progress.last != "":
        last = json.dumps(progress.last)
    fields = [
        "\"hits\": " + json_block("[", "]", hits, "        "),
        "\"last\": " + last,
    ]
    return json_block("{", "}", fields, "      ")


def format_rules(rules):
    members = []
    for rule in sorted(rules):
        groups = []
        for group in sorted(rules[rule]):
            progress = rules[rule][group]
            if progress.hits or progress.last != "":
                groups.append(json.dumps(group) + ": " + format_group(progress))
        if groups:
            members.append(json.dumps(rule) + ": " + json_block("{", "}", groups, "    "))
    return json_block("{", "}", members, "  ")


def save_state(path, state):
    fields = [
        "\"files\": " + format_files(state.files),
        "\"rules\": " + format_rules(state.rules),
    ]
    make_parent(path)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(json_block("{", "}", fields, "") + "\n")


# ---------------------------------------------------------------- rules

class Entry:
    """A log line of the right form, with its place."""

    def __init__(self, stamp, seconds, level, source, message):
        self.stamp = stamp
        self.seconds = seconds
        self.level = level
        self.source = source
        self.message = message
        self.path = ""
        self.part = 1
        self.line = 0


class Rule:
    def __init__(self, name):
        self.name = name
        self.level = 0
        self.source = "*"
        self.contains = []
        self.excludes = []
        self.count = 1
        self.within = 60
        self.pause = 0
        self.group = "all"

    def is_hit(self, entry):
        if LEVELS.index(entry.level) < self.level:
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

    def group_of(self, entry):
        if self.group == "source":
            return entry.source
        if self.group == "level":
            return entry.level
        if self.group == "file":
            return entry.path
        return "all"


def set_rule_key(rule, key, value):
    if key == "level":
        if value not in LEVELS:
            raise Failure("unknown level " + value)
        rule.level = LEVELS.index(value)
    elif key == "source":
        rule.source = value
    elif key == "contains":
        rule.contains.append(value)
    elif key == "not":
        rule.excludes.append(value)
    elif key == "group":
        if value not in GROUP_KINDS:
            raise Failure("unknown group " + value)
        rule.group = value
    elif key in ["count", "within", "pause"]:
        if not is_number(value):
            raise Failure("not a number: " + value)
        number = int(value)
        if key == "pause":
            rule.pause = number
        elif number < 1:
            raise Failure(key + " must be at least 1")
        elif key == "count":
            rule.count = number
        else:
            rule.within = number
    else:
        raise Failure("unknown key " + key)


def valid_rule_name(name):
    if name == "":
        return False
    for character in name:
        if character not in NAME_CHARACTERS:
            return False
    return True


def read_rules(path):
    if not os.path.isfile(path):
        raise Failure("no rules file " + path)
    rules = []
    names = set()
    seen_keys = set()
    for raw in read_text(path).split("\n"):
        line = raw.strip(" ")
        if line == "" or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1]
            if not valid_rule_name(name) or name in names:
                raise Failure("bad rule name " + line)
            names.add(name)
            seen_keys = set()
            rules.append(Rule(name))
            continue
        divider = line.find("=")
        if divider < 0 or not rules:
            raise Failure("bad line in rules: " + line)
        key = line[:divider].strip(" ")
        value = line[divider + 1:].strip(" ")
        if value == "":
            raise Failure("empty value: " + line)
        if key in seen_keys and key != "contains" and key != "not":
            raise Failure("key given twice: " + key)
        seen_keys.add(key)
        set_rule_key(rules[-1], key, value)
    return rules


# ---------------------------------------------------------------- reading logs

def parse_entry(line):
    """The entry of a log line, or None if the line has another form."""
    stamp = line[:19]
    seconds = parse_time(stamp)
    if seconds < 0 or line[19:20] != " ":
        return None
    rest = line[20:]
    space = rest.find(" ")
    if space < 0:
        return None
    level = rest[:space]
    rest = rest[space + 1:]
    colon = rest.find(":")
    if level not in LEVELS or colon < 1:
        return None
    source = rest[:colon]
    if " " in source or rest[colon + 1:colon + 2] != " ":
        return None
    return Entry(stamp, seconds, level, source, rest[colon + 2:])


class Reading:
    """What one scan has read so far."""

    def __init__(self):
        self.lines = 0
        self.entries = []

    def add(self, lines, path, part, number):
        """Take new lines of a file; number is that of the line before them."""
        for line in lines:
            number += 1
            self.lines += 1
            entry = parse_entry(line)
            if entry is not None:
                entry.path = path
                entry.part = part
                entry.line = number
                self.entries.append(entry)


def read_old_file(path, known, reading):
    """Read the rest of the rotated file, if it is still there."""
    old_path = path + ".1"
    if not os.path.isfile(old_path):
        return
    content = read_text(old_path)
    if len(content) < known.size or content.split("\n")[0] != known.first:
        return
    lines = content[known.size:].split("\n")
    if lines[-1] == "":
        lines.pop()
    reading.add(lines, path, 0, known.lines)


def read_log(path, state, from_end, reading):
    content = read_text(path)
    lines = content.split("\n")
    incomplete = lines.pop()
    first = lines[0] if lines else ""
    size = len(content) - len(incomplete)
    if path not in state.files:
        if not from_end:
            reading.add(lines, path, 1, 0)
    else:
        known = state.files[path]
        if len(content) >= known.size and lines and first == known.first:
            new_lines = content[known.size:size].split("\n")
            new_lines.pop()
            reading.add(new_lines, path, 1, known.lines)
        else:
            read_old_file(path, known, reading)
            reading.add(lines, path, 1, 0)
    if lines:
        state.files[path] = FileState(size, len(lines), first)
    elif path in state.files:
        del state.files[path]


def fits_any(patterns, name):
    for pattern in patterns:
        if matches(pattern, name):
            return True
    return False


def find_logs(arguments, patterns):
    found = set()
    for argument in arguments:
        if os.path.isfile(argument):
            found.add(os.path.normpath(argument))
        elif os.path.isdir(argument):
            for folder, subfolders, names in os.walk(argument):
                for name in names:
                    path = os.path.join(folder, name)
                    if fits_any(patterns, name) and os.path.isfile(path):
                        found.add(os.path.normpath(path))
        else:
            raise Failure("no log " + argument)
    return sorted(found)


# ---------------------------------------------------------------- alerts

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
        return (entry.stamp + " " + self.rule + " " + self.group + " hits=" + str(self.hits)
                + " " + self.place() + " " + entry.level + " " + entry.source + ": " + entry.message)

    def fields(self):
        entry = self.entry
        return [entry.stamp, self.rule, self.group, str(self.hits), self.place(),
                entry.level, entry.source, entry.message]


def apply_rule(rule, entry, state):
    """Count a hit; return the alert that it raises, or None."""
    if rule.name not in state.rules:
        state.rules[rule.name] = {}
    groups = state.rules[rule.name]
    group = rule.group_of(entry)
    if group not in groups:
        groups[group] = GroupState()
    progress = groups[group]
    if rule.pause != 0 and progress.last != "":
        if entry.seconds < parse_time(progress.last) + rule.pause:
            return None
    progress.hits.append(entry.stamp)
    limit = entry.seconds - rule.within
    progress.hits = [time for time in progress.hits if parse_time(time) > limit]
    count = len(progress.hits)
    if count < rule.count:
        return None
    progress.last = entry.stamp
    progress.hits = []
    return Alert(rule.name, group, count, entry)


def entry_order(entry):
    return (entry.seconds, entry.path, entry.part, entry.line)


def raise_alerts(rules, entries, state):
    alerts = []
    for entry in sorted(entries, key=entry_order):
        for rule in rules:
            if rule.is_hit(entry):
                alert = apply_rule(rule, entry, state)
                if alert is not None:
                    alerts.append(alert)
    return alerts


def csv_line(fields):
    quoted = []
    for field in fields:
        if "," in field or "\"" in field:
            field = "\"" + field.replace("\"", "\"\"") + "\""
        quoted.append(field)
    return ",".join(quoted) + "\n"


def write_alerts(path, style, alerts):
    make_parent(path)
    lines = []
    if style == "csv":
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            lines.append(csv_line(CSV_COLUMNS))
        for alert in alerts:
            lines.append(csv_line(alert.fields()))
    else:
        for alert in alerts:
            lines.append(alert.text() + "\n")
    with open(path, "a", encoding="utf-8", newline="") as handle:
        handle.write("".join(lines))


# ---------------------------------------------------------------- commands

def scan(command, state_path):
    if len(command.arguments) < 2:
        raise Failure("scan takes RULES and at least one LOG")
    style = command.value("--format", "text")
    if style not in ["text", "csv"]:
        raise Failure("--format takes text or csv")
    patterns = command.values("--name")
    if not patterns:
        patterns = ["*.log"]
    rules = read_rules(command.arguments[0])
    state = load_state(state_path)
    paths = find_logs(command.arguments[1:], patterns)
    check_writable(state_path)
    alerts_path = command.value("--alerts", "")
    if command.flag("--alerts"):
        if alerts_path == "":
            raise Failure("empty alerts file name")
        check_writable(alerts_path)

    reading = Reading()
    for path in paths:
        read_log(path, state, command.flag("--from-end"), reading)
    current = set([rule.name for rule in rules])
    for name in list(state.rules):
        if name not in current:
            del state.rules[name]
    alerts = raise_alerts(rules, reading.entries, state)

    if alerts and alerts_path != "":
        write_alerts(alerts_path, style, alerts)
    save_state(state_path, state)
    for alert in alerts:
        print(alert.text())
    print("files: " + str(len(paths)) + ", lines: " + str(reading.lines)
          + ", entries: " + str(len(reading.entries)) + ", alerts: " + str(len(alerts)))
    return 1 if alerts and command.flag("--fail") else 0


def stored_below(stored, path):
    """The stored paths that a PATH of forget stands for."""
    if path in stored:
        return [path]
    if path == ".":
        return [name for name in stored if not name.startswith("/") and not name.startswith("../")]
    prefix = path.rstrip("/") + "/"
    return [name for name in stored if name.startswith(prefix)]


def forget(command, state_path):
    if not command.arguments and not command.flag("--rules"):
        raise Failure("forget takes a PATH or --rules")
    state = load_state(state_path)
    stored = list(state.files)
    removed = set()
    for argument in command.arguments:
        found = []
        if argument != "":
            found = stored_below(stored, os.path.normpath(argument))
        if not found:
            raise Failure("not in the state: " + argument)
        removed.update(found)
    check_writable(state_path)
    for name in removed:
        del state.files[name]
    if command.flag("--rules"):
        state.rules = {}
    save_state(state_path, state)
    print("forgot " + str(len(removed)) + " files")
    return 0


def status(command, state_path):
    if command.arguments:
        raise Failure("status takes no arguments")
    state = load_state(state_path)
    for path in sorted(state.files):
        entry = state.files[path]
        print("file " + path + " lines=" + str(entry.lines) + " bytes=" + str(entry.size))
    for rule in sorted(state.rules):
        for group in sorted(state.rules[rule]):
            progress = state.rules[rule][group]
            last = progress.last
            if last == "":
                last = "never"
            print("rule " + rule + " " + group + " hits=" + str(len(progress.hits)) + " last=" + last)
    return 0


def run(argv):
    command = Command(argv)
    state_path = command.value("--state", "logwatch.json")
    if state_path == "":
        raise Failure("empty state file name")
    state_path = os.path.normpath(state_path)
    if command.name == "scan":
        return scan(command, state_path)
    if command.name == "forget":
        return forget(command, state_path)
    return status(command, state_path)


def main():
    try:
        code = run(sys.argv[1:])
    except Failure as failure:
        print("logwatch.py: " + str(failure), file=sys.stderr)
        code = 2
    except OSError as error:
        print("logwatch.py: " + str(error), file=sys.stderr)
        code = 2
    sys.exit(code)


if __name__ == "__main__":
    main()
