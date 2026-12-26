"""Check and correct time clock files, add up hours and write payslips."""

import datetime
import os
import re
import sys

ACTIONS = ("in", "out", "break", "back")
WHOLE = re.compile(r"[0-9]+")
ID = re.compile(r"[A-Za-z0-9_]+")
DATE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
TIME = re.compile(r"([0-9]{2}):([0-9]{2})")
RATE = re.compile(r"([0-9]+)(?:\.([0-9]{1,2}))?")
DAY = 24 * 60


class Usage(Exception):
    """Exit status 2."""


class Refused(Exception):
    """Exit status 1; the message is the only line printed."""


# Values

def parse_date(text):
    """The day number of YYYY-MM-DD, or None."""
    match = DATE.fullmatch(text)
    if not match:
        return None
    year, month, day = map(int, match.groups())
    if not 2000 <= year <= 2099:
        return None
    try:
        return datetime.date(year, month, day).toordinal()
    except ValueError:
        return None


def parse_time(text):
    """Minutes after midnight of HH:MM, or None."""
    match = TIME.fullmatch(text)
    if not match:
        return None
    hours, minutes = map(int, match.groups())
    return hours * 60 + minutes if hours < 24 and minutes < 60 else None


def date_text(day):
    return datetime.date.fromordinal(day).isoformat()


def time_text(minute):
    return "%02d:%02d" % divmod(minute % DAY, 60)


def duration(minutes):
    return "%d:%02d" % divmod(minutes, 60)


def money(cents):
    return "%d.%02d" % divmod(cents, 100)


class Event:
    def __init__(self, words):
        date, time, self.person, self.action = words
        self.day = parse_date(date)
        self.minute = parse_time(time)  # after midnight
        self.text = " ".join(words)

    @property
    def stamp(self):
        return self.day * DAY + self.minute


def split_words(line):
    return [word for word in re.split(r"[ \t]+", line) if word]


def parse_event(words):
    """An Event, or None if the words are not one."""
    if (len(words) != 4 or not ID.fullmatch(words[2])
            or words[3] not in ACTIONS):
        return None
    event = Event(words)
    if event.day is None or event.minute is None:
        return None
    return event


# Command line

def whole(low, high):
    def convert(text):
        if not WHOLE.fullmatch(text):
            return None
        digits = text.lstrip("0") or "0"
        if len(digits) > 6 or not low <= int(digits) <= high:
            return None
        return int(digits)
    return convert


def choice(*allowed):
    return lambda text: text if text in allowed else None


def parse_person(text):
    return text if ID.fullmatch(text) else None


def parse_night(text):
    parts = text.split("-")
    if len(parts) != 2:
        return None
    start, end = parse_time(parts[0]), parse_time(parts[1])
    if start is None or end is None or start == end:
        return None
    return start, end


def parse_round(text):
    return int(text) if text in ("1", "5", "6", "10", "15", "30") else None


SELECTION = {"--from": parse_date, "--to": parse_date, "--person": parse_person,
             "--max-shift": whole(1, 48)}
COUNTING = {"--skip-problems": None, "--round": parse_round,
            "--paid-break": whole(0, 480)}
OPTIONS = {
    "check": SELECTION,
    "merge": {"--out": str, "--add": lambda t: parse_event(split_words(t)),
              "--drop": lambda t: parse_event(split_words(t))},
    "hours": dict(SELECTION, **COUNTING, **{
        "--by": choice("day", "week"), "--format": choice("text", "csv"),
        "--out": str}),
    "pay": dict(SELECTION, **COUNTING, **{
        "--staff": str, "--out": str, "--overtime-after": whole(0, 168),
        "--overtime-rate": whole(100, 500), "--holiday": parse_date,
        "--holiday-rate": whole(100, 500), "--night": parse_night,
        "--night-extra": whole(0, 500)}),
}
COLLECTED = {"--add", "--drop", "--person", "--holiday"}
REQUIRED = {"merge": ["--out"], "pay": ["--staff", "--out"]}
DEFAULTS = {"--max-shift": 16, "--round": 1, "--paid-break": 0,
            "--overtime-after": 40, "--overtime-rate": 150,
            "--holiday-rate": 200, "--night": None, "--night-extra": 25,
            "--by": "day", "--format": "text", "--from": None, "--to": None,
            "--out": None, "--skip-problems": False}


def parse_arguments(argv):
    if not argv or argv[0] not in OPTIONS:
        raise Usage("expected the command check, merge, hours or pay")
    command = argv[0]
    allowed = OPTIONS[command]
    paths, raw = [], {}
    rest = iter(argv[1:])
    for argument in rest:
        if not argument.startswith("-"):
            paths.append(argument)
        elif argument not in allowed:
            raise Usage("unknown option " + argument)
        elif argument == "--skip-problems":
            raw[argument] = True
        else:
            value = next(rest, None)
            if value is None or value.startswith("-"):
                raise Usage(argument + " needs a value")
            if argument in COLLECTED:
                raw.setdefault(argument, []).append(value)
            else:
                raw[argument] = value

    options = dict(DEFAULTS)
    options.update({name: [] for name in COLLECTED})
    for name, value in raw.items():
        convert = allowed[name]
        if convert is None:
            options[name] = True
            continue
        values = value if name in COLLECTED else [value]
        converted = [convert(v) for v in values]
        if any(v is None for v in converted):
            raise Usage("wrong value for " + name)
        options[name] = converted if name in COLLECTED else converted[0]

    if not paths:
        raise Usage("no PATH")
    for name in REQUIRED.get(command, []):
        if name not in raw:
            raise Usage("missing " + name)
    first, last = options["--from"], options["--to"]
    if first is not None and last is not None and first > last:
        raise Usage("--from is later than --to")
    return command, paths, options


# Files

def read_lines(path):
    try:
        if not os.path.isfile(path) and os.path.isdir(path):
            raise Usage(path + " is a folder")
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8", "surrogateescape")
    except (OSError, ValueError) as error:
        raise Usage("cannot read %s: %s" % (path, error))
    return [line[:-1] if line.endswith("\r") else line
            for line in text.split("\n")]


def read_sources(paths):
    """Return (name, lines) of every clock file in reading order."""
    sources = []
    for path in paths:
        if not os.path.isdir(path):
            sources.append((path, read_lines(path)))
            continue
        try:
            entries = sorted(os.listdir(path), key=os.fsencode)
        except OSError as error:
            raise Usage("cannot read %s: %s" % (path, error))
        for entry in entries:
            full = os.path.join(path, entry)
            if entry.endswith(".log") and not os.path.isdir(full):
                name = (path[:-1] if path.endswith("/") else path) + "/" + entry
                sources.append((name, read_lines(full)))
    return sources


def meaningful(lines):
    """(number, line without surrounding space) of the lines that count."""
    for number, line in enumerate(lines, 1):
        line = line.strip(" \t")
        if line and not line.startswith("#"):
            yield number, line


def bad_line(name, number):
    return Refused("bad line %s:%d" % (name, number))


def parse_events(sources):
    events = []
    for name, lines in sources:
        for number, line in meaningful(lines):
            event = parse_event(split_words(line))
            if event is None:
                raise bad_line(name, number)
            events.append(event)
    return events


def put_together(events):
    """Without repetitions, ordered by time (stable)."""
    unique = {}
    for event in events:
        unique.setdefault(event.text, event)
    return sorted(unique.values(), key=lambda e: e.stamp)


def check_target(path, is_folder):
    """Refuse an --out that can never be written."""
    if not path:
        raise Usage("empty --out")
    if is_folder:
        if os.path.exists(path) and not os.path.isdir(path):
            raise Usage(path + " is a file")
    elif os.path.isdir(path) or path.endswith("/"):
        raise Usage(path + " is a folder")
    parent = os.path.dirname(path.rstrip("/"))
    while parent and parent != os.path.dirname(parent):
        if os.path.exists(parent.rstrip("/")):
            if not os.path.isdir(parent):
                raise Usage(parent + " is not a folder")
            break
        parent = os.path.dirname(parent.rstrip("/"))


def write_file(path, text):
    try:
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(text.encode("utf-8", "surrogateescape"))
    except (OSError, ValueError) as error:
        raise Usage("cannot write %s: %s" % (path, error))


def lines_text(lines):
    return "".join(line + "\n" for line in lines)


def emit(lines):
    sys.stdout.buffer.write(
        lines_text(lines).encode("utf-8", "surrogateescape"))


# Shifts and problems

class Shift:
    def __init__(self, event):
        self.person = event.person
        self.day = event.day
        self.start = event.stamp
        self.end = None
        self.breaks = []  # [start, end]; end is None while it runs


def follow(person, events, max_hours):
    """Return the shifts and the problems (stamp, person, text) of a person."""
    shifts, problems = [], []
    current = None

    def problem(stamp, text):
        problems.append((stamp, person, text))

    for event in events:
        stamp, action = event.stamp, event.action
        running = (current is not None and current.breaks
                   and current.breaks[-1][1] is None)
        if action == "in":
            if current is not None:
                problem(current.start, "shift not closed")
            current = Shift(event)
        elif current is None:
            problem(stamp, action + " without shift")
        elif action == "out":
            current.end = stamp
            if running:
                current.breaks[-1][1] = stamp
            if stamp - current.start > max_hours * 60:
                problem(current.start,
                        "shift longer than %d hours" % max_hours)
            shifts.append(current)
            current = None
        elif action == "break":
            if running:
                problem(stamp, "break not possible")
            else:
                current.breaks.append([stamp, None])
        elif running:
            current.breaks[-1][1] = stamp
        else:
            problem(stamp, "back not possible")
    if current is not None:
        problem(current.start, "shift not closed")
    return shifts, problems


def choose(events, options):
    """The chosen shifts, ordered by time, and problems, ordered for check."""
    by_person = {}
    for event in events:
        by_person.setdefault(event.person, []).append(event)
    persons = set(options["--person"])
    first, last = options["--from"], options["--to"]

    def chosen(day):
        return ((first is None or day >= first)
                and (last is None or day <= last))

    shifts, problems = [], []
    for person, own in by_person.items():
        if persons and person not in persons:
            continue
        found, wrong = follow(person, own, options["--max-shift"])
        shifts += [s for s in found if chosen(s.day)]
        problems += [p for p in wrong if chosen(p[0] // DAY)]
    shifts.sort(key=lambda s: s.start)
    problems.sort()
    return shifts, problems


# Counting

class Work:
    """A shift with rounded times and its worked and break minutes."""

    def __init__(self, shift, step, paid_break):
        def rounded(stamp):
            return (2 * stamp + step) // (2 * step) * step

        self.person = shift.person
        self.day = shift.day
        self.start = rounded(shift.start)
        self.end = rounded(shift.end)
        self.breaks = [(rounded(a), rounded(b)) for a, b in shift.breaks]
        self.pause = sum(b - a for a, b in self.breaks)
        self.worked = (self.end - self.start - self.pause
                       + min(self.pause, paid_break))

    def night_minutes(self, window):
        if window is None:
            return 0
        start, end = window
        length = (end - start) % DAY
        total = 0
        at = self.start
        pieces = []
        for a, b in self.breaks:
            pieces.append((at, a))
            at = b
        pieces.append((at, self.end))
        for low, high in pieces:
            for day in range(low // DAY - 1, high // DAY + 1):
                opens = day * DAY + start
                total += max(0, min(high, opens + length) - max(low, opens))
        return total


def monday(day):
    return day - datetime.date.fromordinal(day).weekday()


def by_person(works):
    grouped = {}
    for work in works:
        grouped.setdefault(work.person, []).append(work)
    return sorted(grouped.items())


def hours_lines(works, options):
    week = options["--by"] == "week"
    csv = options["--format"] == "csv"
    lines = ["person,%s,minutes" % options["--by"]] if csv else []
    for person, own in by_person(works):
        sums = {}
        for work in own:
            key = monday(work.day) if week else work.day
            sums[key] = sums.get(key, 0) + work.worked
        if not csv:
            lines.append(person)
        for key, minutes in sorted(sums.items()):
            if csv:
                lines.append("%s,%s,%d" % (person, date_text(key), minutes))
            else:
                lines.append("  %s %s" % (date_text(key), duration(minutes)))
        if not csv:
            lines.append("  total " + duration(sum(sums.values())))
    return lines


# Pay

def read_staff(name, lines):
    """Return {ID: (rate in cents, name)}."""
    staff = {}
    for number, line in meaningful(lines):
        parts = [part.strip(" \t") for part in line.split(";")]
        if len(parts) != 3:
            raise bad_line(name, number)
        person, rate, full_name = parts
        match = RATE.fullmatch(rate)
        if (not ID.fullmatch(person) or person in staff or not match
                or not full_name or "," in full_name):
            raise bad_line(name, number)
        cents = int(match.group(1)) * 100
        cents += int((match.group(2) or "").ljust(2, "0"))
        staff[person] = (cents, full_name)
    return staff


def four_sums(works, options):
    holidays = set(options["--holiday"])
    holiday = night = ordinary = 0
    weeks = {}
    for work in works:
        night += work.night_minutes(options["--night"])
        if work.day in holidays:
            holiday += work.worked
        else:
            ordinary += work.worked
            key = monday(work.day)
            weeks[key] = weeks.get(key, 0) + work.worked
    limit = options["--overtime-after"] * 60
    overtime = sum(max(0, minutes - limit) for minutes in weeks.values())
    return [ordinary - overtime, overtime, holiday, night]


def payslip(person, rate, name, works, options):
    """Return (lines of the payslip, the four sums, gross cents)."""
    sums = four_sums(works, options)
    percents = [100, options["--overtime-rate"], options["--holiday-rate"],
                options["--night-extra"]]
    lines = ["%s (%s)" % (name, person), "rate " + money(rate), ""]
    for work in works:
        lines.append("%s %s-%s break %s worked %s" % (
            date_text(work.day), time_text(work.start), time_text(work.end),
            duration(work.pause), duration(work.worked)))
    lines.append("")
    gross = 0
    for label, minutes, percent in zip(
            ("regular", "overtime", "holiday", "night"), sums, percents):
        # cents = minutes / 60 * rate * percent / 100, halves up
        cents = (2 * minutes * rate * percent + 6000) // 12000
        gross += cents
        if minutes:
            lines.append("%s %s at %d%% %s"
                         % (label, duration(minutes), percent, money(cents)))
    lines.append("gross " + money(gross))
    return lines, sums, gross


def pay(works, staff_lines, options):
    staff = read_staff(options["--staff"], staff_lines)
    grouped = by_person(works)
    for person, _ in grouped:
        if person not in staff:
            raise Refused("not in staff file: " + person)
    folder = options["--out"]
    files = {}
    summary = ["person,name,regular,overtime,holiday,night,gross"]
    printed = []
    total = 0
    for person, own in grouped:
        rate, name = staff[person]
        lines, sums, gross = payslip(person, rate, name, own, options)
        files[os.path.join(folder, person + ".txt")] = lines
        summary.append(",".join(
            [person, name] + [str(s) for s in sums] + [money(gross)]))
        printed.append("%s %s" % (person, money(gross)))
        total += gross
    files[os.path.join(folder, "summary.csv")] = summary
    for path in files:
        if os.path.isdir(path):
            raise Usage(path + " is a folder")
    for path, lines in files.items():
        write_file(path, lines_text(lines))
    emit(printed + ["total " + money(total)])


def run(argv):
    command, paths, options = parse_arguments(argv)
    sources = read_sources(paths)
    staff_lines = read_lines(options["--staff"]) if command == "pay" else None
    out = options["--out"]
    if out is not None:
        check_target(out, command == "pay")

    events = parse_events(sources)
    if command == "merge":
        events = put_together(events + options["--add"])
        kept = {event.text: event for event in events}
        for event in options["--drop"]:
            if kept.pop(event.text, None) is None:
                raise Refused("no event " + event.text)
        write_file(out, lines_text(kept))
        emit(["%d events" % len(kept)])
        return 0

    shifts, problems = choose(put_together(events), options)
    if command == "check":
        lines = ["%s %s %s: %s" % (date_text(stamp // DAY), time_text(stamp),
                                   person, text)
                 for stamp, person, text in problems]
        emit(lines + ["%d problems" % len(problems)])
        return 1 if problems else 0

    if problems and not options["--skip-problems"]:
        raise Refused("%d problems" % len(problems))
    works = [Work(s, options["--round"], options["--paid-break"])
             for s in shifts]
    if command == "pay":
        pay(works, staff_lines, options)
    elif out is None:
        emit(hours_lines(works, options))
    else:
        write_file(out, lines_text(hours_lines(works, options)))
    return 0


def main(argv):
    try:
        return run(argv)
    except Usage as error:
        print("timeclock: %s" % error, file=sys.stderr)
        return 2
    except Refused as error:
        emit([str(error)])
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
