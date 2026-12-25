"""Turn time clock files into working hours and payslips."""
import os
import re
import sys
from collections import defaultdict
from datetime import date, timedelta

ACTIONS = ("in", "out", "break", "back")
DAY = 24 * 60


class UsageError(Exception):
    """Exit status 2, nothing on stdout."""


class DataError(Exception):
    """Exit status 1 with one line on stdout."""


# Reading values

def parse_date(text):
    match = re.fullmatch(r"(20[0-9]{2})-([0-9]{2})-([0-9]{2})", text)
    if not match:
        raise ValueError(text)
    return date(*map(int, match.groups()))


def parse_time(text):
    match = re.fullmatch(r"([01][0-9]|2[0-3]):([0-5][0-9])", text)
    if not match:
        raise ValueError(text)
    return int(match[1]) * 60 + int(match[2])


def parse_person(text):
    if not re.fullmatch(r"[A-Za-z0-9_]+", text):
        raise ValueError(text)
    return text


def parse_event(text):
    """An event as (minute, person, action); minutes count from the year 1."""
    day, time, person, action = text.split()
    if action not in ACTIONS:
        raise ValueError(text)
    return (parse_date(day).toordinal() * DAY + parse_time(time), parse_person(person), action)


def whole(low, high):
    def parse(text):
        if not re.fullmatch("[0-9]+", text) or not low <= int(text) <= high:
            raise ValueError(text)
        return int(text)
    return parse


def one_of(*words):
    def parse(text):
        if text not in words:
            raise ValueError(text)
        return text
    return parse


def parse_window(text):
    start, end = map(parse_time, text.split("-"))
    if start == end:
        raise ValueError(text)
    return start, end


# Showing values

def show_day(minute):
    return date.fromordinal(minute // DAY).isoformat()


def show_clock(minute):
    return f"{minute // 60 % 24:02d}:{minute % 60:02d}"


def show_length(minutes):
    return f"{minutes // 60}:{minutes % 60:02d}"


def show_money(cents):
    return f"{cents // 100}.{cents % 100:02d}"


def show_event(event):
    minute, person, action = event
    return f"{show_day(minute)} {show_clock(minute)} {person} {action}"


def round_div(a, b):
    return (2 * a + b) // (2 * b)


# Files

def event_files(paths):
    names = []
    for path in paths:
        if os.path.isdir(path):
            folder = path.rstrip("/")
            names += [f"{folder}/{name}" for name in sorted(os.listdir(path))
                      if name.endswith(".log") and os.path.isfile(f"{folder}/{name}")]
        else:
            names.append(path)
    return names


def read_lines(name, parse):
    """Parse the lines of a file; blank lines and comments are skipped."""
    items = []
    for number, line in enumerate(load(name).split("\n"), 1):
        text = line.strip()
        if text and not text.startswith("#"):
            try:
                items.append(parse(text))
            except ValueError:
                raise DataError(f"bad line {name}:{number}") from None
    return items


def load(name):
    try:
        with open(name, encoding="ascii") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError) as error:
        raise UsageError(error) from None


def read_events(paths):
    """All events of the files, sorted by time, without repeated ones."""
    try:
        names = event_files(paths)
    except OSError as error:
        raise UsageError(error) from None
    for name in names:
        if not os.path.isfile(name):
            raise UsageError(f"no file {name}")
    events = [event for name in names for event in read_lines(name, parse_event)]
    return sort_events(events)


def sort_events(events):
    return sorted(dict.fromkeys(events), key=lambda event: event[0])


def read_staff(name):
    staff = {}

    def parse(text):
        person, rate, full_name = (part.strip() for part in text.split(";"))
        match = re.fullmatch(r"([0-9]+)(?:\.([0-9]{1,2}))?", rate)
        if parse_person(person) in staff or not match or not full_name or "," in full_name:
            raise ValueError(text)
        staff[person] = (int(match[1]) * 100 + int((match[2] or "").ljust(2, "0")), full_name)
    read_lines(name, parse)
    return staff


def check_target(path, is_folder):
    """The path must be free or of the right kind, below real folders."""
    if os.path.exists(path) and os.path.isdir(path) != is_folder:
        raise UsageError(f"cannot write {path}")
    parent = os.path.dirname(path.rstrip("/"))
    while parent.strip("/"):
        if os.path.exists(parent) and not os.path.isdir(parent):
            raise UsageError(f"cannot write {path}")
        parent = os.path.dirname(parent)


def write_file(path, lines):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="ascii") as handle:
        handle.write("".join(line + "\n" for line in lines))


# Shifts

class Shift:
    def __init__(self, person, start):
        self.person = person
        self.start = start
        self.end = None
        self.breaks = []        # [from, to] pairs; `to` is None while on break

    def on_break(self):
        return bool(self.breaks) and self.breaks[-1][1] is None

    def close(self, minute):
        if self.on_break():
            self.breaks[-1][1] = minute
        self.end = minute

    def round_times(self, step):
        def nearest(minute):
            return round_div(minute, step) * step
        self.start, self.end = nearest(self.start), nearest(self.end)
        self.breaks = [(nearest(a), nearest(b)) for a, b in self.breaks]

    def work(self):
        """The stretches of work between the breaks."""
        edges = [self.start, *(minute for pair in self.breaks for minute in pair), self.end]
        return list(zip(edges[::2], edges[1::2]))

    def break_minutes(self):
        return sum(b - a for a, b in self.breaks)


def build_shifts(events, max_shift):
    """The closed shifts and the problems as (minute, person, text)."""
    shifts, problems, running = [], [], {}
    for minute, person, action in events:
        shift = running.get(person)
        if action == "in":
            if shift:
                problems.append((shift.start, person, "shift not closed"))
            running[person] = Shift(person, minute)
        elif shift is None:
            problems.append((minute, person, f"{action} without shift"))
        elif action == "out":
            shift.close(minute)
            del running[person]
            shifts.append(shift)
            if minute - shift.start > max_shift * 60:
                problems.append((shift.start, person, f"shift longer than {max_shift} hours"))
        elif action == "break" and not shift.on_break():
            shift.breaks.append([minute, None])
        elif action == "back" and shift.on_break():
            shift.breaks[-1][1] = minute
        else:
            problems.append((minute, person, f"{action} not possible"))
    problems += [(s.start, s.person, "shift not closed") for s in running.values()]
    return shifts, sorted(problems)


def select(options):
    """Shifts and problems within the chosen dates and persons."""
    def wanted(minute, person):
        day = date.fromordinal(minute // DAY)
        return ((not options["--person"] or person in options["--person"])
                and (options["--from"] is None or day >= options["--from"])
                and (options["--to"] is None or day <= options["--to"]))
    shifts, problems = build_shifts(read_events(options["paths"]), options["--max-shift"])
    return ([shift for shift in shifts if wanted(shift.start, shift.person)],
            [problem for problem in problems if wanted(problem[0], problem[1])])


class DayWork:
    """A shift counted: its day, worked minutes and minutes in the night window."""

    def __init__(self, shift, options):
        self.day = date.fromordinal(shift.start // DAY)
        shift.round_times(options["--round"])
        self.start, self.end = shift.start, shift.end
        self.break_minutes = shift.break_minutes()
        stretches = shift.work()
        self.worked = (sum(b - a for a, b in stretches)
                       + min(self.break_minutes, options["--paid-break"]))
        window = options.get("--night")
        self.night = sum(night_minutes(a, b, *window) for a, b in stretches) if window else 0

    def week(self):
        return self.day - timedelta(days=self.day.weekday())


def night_minutes(start, end, night_from, night_to):
    if night_to < night_from:
        night_to += DAY
    base = (start // DAY - 1) * DAY
    total = 0
    while base + night_from < end:
        total += max(0, min(end, base + night_to) - max(start, base + night_from))
        base += DAY
    return total


def counted_work(options):
    """The work of each person, by ID, in order of time."""
    shifts, problems = select(options)
    if problems and not options["--skip-problems"]:
        raise DataError(f"{len(problems)} problems")
    work = defaultdict(list)
    for shift in sorted(shifts, key=lambda s: (s.person, s.start)):
        work[shift.person].append(DayWork(shift, options))
    return work


# Commands

def command_check(options):
    _, problems = select(options)
    for minute, person, text in problems:
        print(f"{show_day(minute)} {show_clock(minute)} {person}: {text}")
    print(f"{len(problems)} problems")
    return 1 if problems else 0


def command_merge(options):
    events = sort_events(read_events(options["paths"]) + options["--add"])
    for event in options["--drop"]:
        if event not in events:
            raise DataError(f"no event {show_event(event)}")
    dropped = set(options["--drop"])
    kept = [event for event in events if event not in dropped]
    write_file(options["--out"], map(show_event, kept))
    print(f"{len(kept)} events")
    return 0


def command_hours(options):
    by = options["--by"]
    sums = {}
    for person, works in counted_work(options).items():
        sums[person] = defaultdict(int)
        for work in works:
            sums[person][work.day if by == "day" else work.week()] += work.worked
    if options["--format"] == "csv":
        lines = [f"person,{by},minutes"]
        for person, days in sums.items():
            lines += [f"{person},{day},{minutes}" for day, minutes in days.items()]
    else:
        lines = []
        for person, days in sums.items():
            lines += [person, *(f"  {day} {show_length(m)}" for day, m in days.items()),
                      f"  total {show_length(sum(days.values()))}"]
    if options["--out"] is None:
        print("".join(line + "\n" for line in lines), end="")
    else:
        write_file(options["--out"], lines)
    return 0


class Payslip:
    def __init__(self, person, staff_entry, works, options):
        self.person = person
        self.rate, self.name = staff_entry
        self.works = works
        weeks = defaultdict(int)
        holiday = 0
        for work in works:
            if work.day in options["--holiday"]:
                holiday += work.worked
            else:
                weeks[work.week()] += work.worked
        limit = options["--overtime-after"] * 60
        overtime = sum(max(0, minutes - limit) for minutes in weeks.values())
        self.parts = [
            ("regular", sum(weeks.values()) - overtime, 100),
            ("overtime", overtime, options["--overtime-rate"]),
            ("holiday", holiday, options["--holiday-rate"]),
            ("night", sum(work.night for work in works), options["--night-extra"]),
        ]
        self.gross = sum(self.pay(minutes, percent) for _, minutes, percent in self.parts)

    def pay(self, minutes, percent):
        return round_div(minutes * self.rate * percent, 60 * 100)

    def lines(self):
        lines = [f"{self.name} ({self.person})", f"rate {show_money(self.rate)}", ""]
        lines += [f"{work.day} {show_clock(work.start)}-{show_clock(work.end)} "
                  f"break {show_length(work.break_minutes)} worked {show_length(work.worked)}"
                  for work in self.works]
        lines.append("")
        lines += [f"{title} {show_length(minutes)} at {percent}% {show_money(self.pay(minutes, percent))}"
                  for title, minutes, percent in self.parts if minutes]
        return lines + [f"gross {show_money(self.gross)}"]

    def summary(self):
        minutes = ",".join(str(part[1]) for part in self.parts)
        return f"{self.person},{self.name},{minutes},{show_money(self.gross)}"


def command_pay(options):
    work = counted_work(options)
    staff = read_staff(options["--staff"])
    for person in work:
        if person not in staff:
            raise DataError(f"not in staff file: {person}")
    slips = [Payslip(person, staff[person], works, options) for person, works in work.items()]
    folder = options["--out"].rstrip("/")
    for slip in slips:
        write_file(f"{folder}/{slip.person}.txt", slip.lines())
    write_file(f"{folder}/summary.csv",
               ["person,name,regular,overtime,holiday,night,gross"]
               + [slip.summary() for slip in slips])
    for slip in slips:
        print(f"{slip.person} {show_money(slip.gross)}")
    print(f"total {show_money(sum(slip.gross for slip in slips))}")
    return 0


# Command line: each option has a default and a way to read its value.
# A list as default collects repeated values; False marks a flag.

SELECTION = {
    "--from": (None, parse_date), "--to": (None, parse_date),
    "--person": ([], parse_person), "--max-shift": (16, whole(1, 48)),
}
COUNTING = {
    **SELECTION, "--skip-problems": (False, None),
    "--round": (1, lambda text: int(one_of("1", "5", "6", "10", "15", "30")(text))),
    "--paid-break": (0, whole(0, 480)),
}
COMMANDS = {
    "check": (command_check, SELECTION),
    "merge": (command_merge, {
        "--out": (None, str), "--add": ([], parse_event), "--drop": ([], parse_event)}),
    "hours": (command_hours, {
        **COUNTING, "--out": (None, str), "--by": ("day", one_of("day", "week")),
        "--format": ("text", one_of("text", "csv"))}),
    "pay": (command_pay, {
        **COUNTING, "--staff": (None, str), "--out": (None, str),
        "--overtime-after": (40, whole(0, 168)), "--overtime-rate": (150, whole(100, 500)),
        "--holiday": ([], parse_date), "--holiday-rate": (200, whole(100, 500)),
        "--night": (None, parse_window), "--night-extra": (25, whole(0, 500))}),
}
REQUIRED = {"merge": ["--out"], "pay": ["--staff", "--out"]}


def parse_arguments(argv):
    if not argv or argv[0] not in COMMANDS:
        raise UsageError("unknown command")
    command, allowed = COMMANDS[argv[0]]
    options = {name: list(default) if isinstance(default, list) else default
               for name, (default, _) in allowed.items()}
    options["paths"] = []
    rest = iter(argv[1:])
    for arg in rest:
        if not arg.startswith("-"):
            options["paths"].append(arg)
        elif arg not in allowed:
            raise UsageError(f"unknown option {arg}")
        elif allowed[arg][0] is False:
            options[arg] = True
        else:
            store_value(options, arg, next(rest, "-"), allowed[arg][1])
    if not options["paths"] or any(options[name] is None for name in REQUIRED.get(argv[0], [])):
        raise UsageError("something is missing")
    if options.get("--from") and options.get("--to") and options["--from"] > options["--to"]:
        raise UsageError("--from is after --to")
    if options.get("--out") is not None:
        check_target(options["--out"], argv[0] == "pay")
    if options.get("--staff") is not None:
        load(options["--staff"])
    return command, options


def store_value(options, name, text, parse):
    if text.startswith("-"):
        raise UsageError(f"{name} needs a value")
    try:
        value = parse(text)
    except ValueError:
        raise UsageError(f"bad value for {name}") from None
    if isinstance(options[name], list):
        options[name].append(value)
    else:
        options[name] = value


def main(argv):
    try:
        command, options = parse_arguments(argv)
        return command(options)
    except UsageError as error:
        print(error, file=sys.stderr)
        return 2
    except DataError as error:
        print(error)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
