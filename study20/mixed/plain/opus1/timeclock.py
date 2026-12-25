"""From time clock files to payslips: check, merge, hours and pay."""
import os
import re
import sys
from collections import defaultdict, namedtuple
from datetime import date

DAY = 24 * 60          # all times are minutes, counted from a day in the past
ACTIONS = ("in", "out", "break", "back")

Event = namedtuple("Event", "time person action")
Problem = namedtuple("Problem", "time person text")
Employee = namedtuple("Employee", "rate name")          # rate in cents
Window = namedtuple("Window", "start length")           # minutes of a day


class UsageError(Exception):
    """Exit status 2, nothing on stdout."""


class ContentError(Exception):
    """Exit status 1 with one line on stdout."""


# ------------------------------------------------- dates, times, events

def parse_date(text):
    """Return the number of a day, or raise ValueError."""
    if not re.fullmatch("20[0-9]{2}-[0-9]{2}-[0-9]{2}", text):
        raise ValueError(text)
    return date.fromisoformat(text).toordinal()


def parse_time(text):
    if not re.fullmatch("([01][0-9]|2[0-3]):[0-5][0-9]", text):
        raise ValueError(text)
    return int(text[:2]) * 60 + int(text[3:])


def parse_id(text):
    if not re.fullmatch("[A-Za-z0-9_]+", text):
        raise ValueError(text)
    return text


def parse_event(text):
    day, time, person, action = re.findall("[^ \t]+", text)
    if action not in ACTIONS:
        raise ValueError(text)
    return Event(parse_date(day) * DAY + parse_time(time), parse_id(person),
                 action)


def day_text(day):
    return date.fromordinal(day).isoformat()


def time_text(time):
    return f"{time % DAY // 60:02}:{time % 60:02}"


def event_text(event):
    return (f"{day_text(event.time // DAY)} {time_text(event.time)}"
            f" {event.person} {event.action}")


def duration(minutes):
    return f"{minutes // 60}:{minutes % 60:02}"


# --------------------------------------------------------- command line

def number(low, high):
    def parse(text):
        if not re.fullmatch("[0-9]+", text) or not low <= int(text) <= high:
            raise ValueError(text)
        return int(text)
    return parse


def choice(*values):
    def parse(text):
        if text not in values:
            raise ValueError(text)
        return text
    return parse


def parse_round(text):
    return int(choice("1", "5", "6", "10", "15", "30")(text))


def parse_window(text):
    start, end = map(parse_time, text.split("-"))
    if start == end:
        raise ValueError(text)
    return Window(start, (end - start) % DAY)


# option: (how its value is read, default); a list collects all values
SELECTION = {
    "--from": (parse_date, None),
    "--to": (parse_date, None),
    "--person": (parse_id, []),
    "--max-shift": (number(1, 48), 16),
}
COUNTING = {
    "--skip-problems": (None, False),
    "--round": (parse_round, 1),
    "--paid-break": (number(0, 480), 0),
}
OPTIONS = {
    "check": SELECTION,
    "merge": {
        "--out": (str, None),
        "--add": (parse_event, []),
        "--drop": (parse_event, []),
    },
    "hours": SELECTION | COUNTING | {
        "--by": (choice("day", "week"), "day"),
        "--format": (choice("text", "csv"), "text"),
        "--out": (str, None),
    },
    "pay": SELECTION | COUNTING | {
        "--staff": (str, None),
        "--out": (str, None),
        "--overtime-after": (number(0, 168), 40),
        "--overtime-rate": (number(100, 500), 150),
        "--holiday": (parse_date, []),
        "--holiday-rate": (number(100, 500), 200),
        "--night": (parse_window, None),
        "--night-extra": (number(0, 500), 25),
    },
}
REQUIRED = {"check": (), "merge": ("--out",), "hours": (),
            "pay": ("--staff", "--out")}


def parse_arguments(args):
    """Return the command, the paths and the values of all its options."""
    if not args or args[0] not in OPTIONS:
        raise UsageError("expected a command: " + ", ".join(OPTIONS))
    command, known = args[0], OPTIONS[args[0]]
    options = {name: [] if default == [] else default
               for name, (_, default) in known.items()}
    paths = []
    rest = iter(args[1:])
    for arg in rest:
        if not arg.startswith("-"):
            paths.append(arg)
            continue
        if arg not in known:
            raise UsageError(f"unknown option {arg}")
        parse, default = known[arg]
        if parse is None:
            options[arg] = True
            continue
        value = next(rest, None)
        if value is None or value.startswith("-"):
            raise UsageError(f"{arg} needs a value")
        try:
            value = parse(value)
        except ValueError:
            raise UsageError(f"{arg}: wrong value {value}") from None
        if default == []:
            options[arg].append(value)
        else:
            options[arg] = value
    if not paths:
        raise UsageError("no PATH")
    for name in REQUIRED[command]:
        if options[name] is None:
            raise UsageError(f"{name} is missing")
    first, last = options.get("--from"), options.get("--to")
    if first and last and first > last:
        raise UsageError("--from is later than --to")
    return command, paths, options


def check_out(path, is_folder):
    """Raise UsageError if the file or folder cannot be made at `path`."""
    if not path or (os.path.exists(path) and os.path.isdir(path) != is_folder):
        raise UsageError(f"--out: cannot write to '{path}'")
    if path.endswith("/") and not is_folder:
        raise UsageError(f"--out: '{path}' is not a file")
    above = os.path.dirname(path.rstrip("/"))
    while above and not os.path.exists(above):
        above = os.path.dirname(above)
    if above and not os.path.isdir(above):
        raise UsageError(f"--out: '{above}' is a file")


# --------------------------------------------------------------- files

def read_lines(path):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as file:
            return file.read().split("\n")
    except (OSError, ValueError) as error:
        raise UsageError(str(error)) from None


def read_clock_files(paths):
    """Return pairs of name and lines."""
    names = []
    for path in paths:
        if os.path.isdir(path):
            folder = path.rstrip("/")
            try:
                inside = sorted(os.listdir(path))
            except OSError as error:
                raise UsageError(str(error)) from None
            names += [f"{folder}/{name}" for name in inside
                      if name.endswith(".log")
                      and os.path.isfile(f"{folder}/{name}")]
        else:
            names.append(path)
    return [(name, read_lines(name)) for name in names]


def write_lines(path, lines):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8", errors="surrogateescape",
              newline="\n") as file:
        file.writelines(line + "\n" for line in lines)


def parse_lines(name, lines, parse):
    """Parse all lines that are neither blank nor comments."""
    results = []
    for count, line in enumerate(lines, 1):
        line = line.strip(" \t")
        if line and not line.startswith("#"):
            try:
                results.append(parse(line))
            except ValueError:
                raise ContentError(f"bad line {name}:{count}") from None
    return results


def parse_staff(name, lines):
    staff = {}

    def parse(line):
        person, rate, full_name = (p.strip(" \t") for p in line.split(";"))
        parse_id(person)
        match = re.fullmatch(r"([0-9]+)(?:\.([0-9]{1,2}))?", rate)
        if person in staff or not match or not full_name or "," in full_name:
            raise ValueError(line)
        cents = int(match[1]) * 100 + int((match[2] or "").ljust(2, "0"))
        staff[person] = Employee(cents, full_name)

    parse_lines(name, lines, parse)
    return staff


# -------------------------------------------------- shifts and problems

def put_together(events):
    """Without identical events and in order of time; sorting is stable."""
    return sorted(dict.fromkeys(events), key=lambda event: event.time)


class Shift:
    def __init__(self, person, start):
        self.person = person
        self.start = start
        self.end = None
        self.breaks = []          # finished ones, pairs of start and end
        self.break_start = None   # of the break that is running

    @property
    def day(self):
        return self.start // DAY

    @property
    def monday(self):
        return self.day - date.fromordinal(self.day).weekday()

    def end_break(self, time):
        self.breaks.append((self.break_start, time))
        self.break_start = None


def follow(events, max_hours):
    """Return the finished shifts and the problems of all persons."""
    shifts, problems = [], []
    open_shifts = {}

    def problem(time, person, text):
        problems.append(Problem(time, person, text))

    for time, person, action in events:
        shift = open_shifts.get(person)
        if action == "in":
            if shift:
                problem(shift.start, person, "shift not closed")
            open_shifts[person] = Shift(person, time)
        elif not shift:
            problem(time, person, f"{action} without shift")
        elif action == "out":
            if shift.break_start is not None:
                shift.end_break(time)
            shift.end = time
            if time - shift.start > max_hours * 60:
                problem(shift.start, person,
                        f"shift longer than {max_hours} hours")
            shifts.append(shift)
            del open_shifts[person]
        elif (action == "break") == (shift.break_start is not None):
            problem(time, person, f"{action} not possible")
        elif action == "break":
            shift.break_start = time
        else:
            shift.end_break(time)
    for person, shift in open_shifts.items():
        problem(shift.start, person, "shift not closed")
    return shifts, sorted(problems)


def select(events, options):
    """Return the chosen shifts and problems."""
    first, last = options["--from"], options["--to"]
    persons = options["--person"]

    def chosen(day, person):
        return ((first is None or first <= day)
                and (last is None or day <= last)
                and (not persons or person in persons))

    shifts, problems = follow(events, options["--max-shift"])
    return ([s for s in shifts if chosen(s.day, s.person)],
            [p for p in problems if chosen(p.time // DAY, p.person)])


# ------------------------------------------------------- counting hours

class Work:
    """A shift with rounded times."""

    def __init__(self, shift, step, paid_break):
        def rounded(time):
            return (2 * time + step) // (2 * step) * step

        self.day = shift.day
        self.monday = shift.monday
        self.start = rounded(shift.start)
        self.end = rounded(shift.end)
        self.breaks = [(rounded(a), rounded(b)) for a, b in shift.breaks]
        self.break_time = sum(b - a for a, b in self.breaks)
        self.worked = (self.end - self.start - self.break_time
                       + min(self.break_time, paid_break))

    def night_minutes(self, window):
        """The minutes in the window of any day, without breaks."""
        total = 0
        for day in range(self.start // DAY - 1, self.end // DAY + 1):
            low = day * DAY + window.start
            high = low + window.length

            def inside(start, end):
                return max(0, min(end, high) - max(start, low))

            total += inside(self.start, self.end)
            total -= sum(inside(*pause) for pause in self.breaks)
        return total


def count_work(events, options):
    """Return the works of each person, by ID in ASCII order."""
    shifts, problems = select(events, options)
    if problems and not options["--skip-problems"]:
        raise ContentError(f"{len(problems)} problems")
    works = defaultdict(list)
    for shift in sorted(shifts, key=lambda s: (s.person, s.start)):
        works[shift.person].append(
            Work(shift, options["--round"], options["--paid-break"]))
    return works


# ----------------------------------------------------------------- pay

def money(cents):
    return f"{cents // 100}.{cents % 100:02}"


class Pay:
    """The four sums of one person and what is paid for them."""

    def __init__(self, employee, works, options):
        weeks = defaultdict(int)
        holiday = 0
        for work in works:
            if work.day in options["--holiday"]:
                holiday += work.worked
            else:
                weeks[work.monday] += work.worked
        limit = options["--overtime-after"] * 60
        overtime = sum(max(0, worked - limit) for worked in weeks.values())
        window = options["--night"]
        night = sum(w.night_minutes(window) for w in works) if window else 0
        self.sums = [       # kind, minutes, percent
            ("regular", sum(weeks.values()) - overtime, 100),
            ("overtime", overtime, options["--overtime-rate"]),
            ("holiday", holiday, options["--holiday-rate"]),
            ("night", night, options["--night-extra"]),
        ]
        self.employee = employee
        self.works = works
        self.amounts = [(minutes * employee.rate * percent + 3000) // 6000
                        for _, minutes, percent in self.sums]
        self.gross = sum(self.amounts)

    def payslip(self, person):
        lines = [f"{self.employee.name} ({person})",
                 f"rate {money(self.employee.rate)}", ""]
        for work in self.works:
            lines.append(
                f"{day_text(work.day)} {time_text(work.start)}"
                f"-{time_text(work.end)} break {duration(work.break_time)}"
                f" worked {duration(work.worked)}")
        lines.append("")
        for (kind, minutes, percent), amount in zip(self.sums, self.amounts):
            if minutes:
                lines.append(f"{kind} {duration(minutes)} at {percent}%"
                             f" {money(amount)}")
        return lines + [f"gross {money(self.gross)}"]

    def summary(self, person):
        minutes = ",".join(str(minutes) for _, minutes, _ in self.sums)
        return f"{person},{self.employee.name},{minutes},{money(self.gross)}"


# ------------------------------------------------------------ commands
# Each gets the events as read and the options, and returns the lines to
# print and the exit status.

def check(events, options):
    _, problems = select(put_together(events), options)
    lines = [f"{day_text(p.time // DAY)} {time_text(p.time)} {p.person}:"
             f" {p.text}" for p in problems]
    return lines + [f"{len(problems)} problems"], 1 if problems else 0


def merge(events, options):
    events = put_together(events + options["--add"])
    present = set(events)
    for event in options["--drop"]:
        if event not in present:
            raise ContentError(f"no event {event_text(event)}")
    present.difference_update(options["--drop"])
    lines = [event_text(event) for event in events if event in present]
    write_lines(options["--out"], lines)
    return [f"{len(lines)} events"], 0


def hours(events, options):
    unit = options["--by"]
    csv = options["--format"] == "csv"
    lines = [f"person,{unit},minutes"] if csv else []
    for person, works in count_work(put_together(events), options).items():
        sums = defaultdict(int)
        for work in works:
            sums[work.day if unit == "day" else work.monday] += work.worked
        if csv:
            lines += [f"{person},{day_text(key)},{minutes}"
                      for key, minutes in sums.items()]
        else:
            lines.append(person)
            lines += [f"  {day_text(key)} {duration(minutes)}"
                      for key, minutes in sums.items()]
            lines.append(f"  total {duration(sum(sums.values()))}")
    if options["--out"] is None:
        return lines, 0
    write_lines(options["--out"], lines)
    return [], 0


def pay(events, options, staff_lines):
    works = count_work(put_together(events), options)
    staff = parse_staff(options["--staff"], staff_lines)
    for person in works:
        if person not in staff:
            raise ContentError(f"not in staff file: {person}")
    pays = {person: Pay(staff[person], works[person], options)
            for person in works}
    folder = options["--out"]
    for person, result in pays.items():
        write_lines(os.path.join(folder, f"{person}.txt"),
                    result.payslip(person))
    write_lines(os.path.join(folder, "summary.csv"),
                ["person,name,regular,overtime,holiday,night,gross"]
                + [result.summary(p) for p, result in pays.items()])
    lines = [f"{person} {money(result.gross)}"
             for person, result in pays.items()]
    total = sum(result.gross for result in pays.values())
    return lines + [f"total {money(total)}"], 0


def run(args):
    command, paths, options = parse_arguments(args)
    files = read_clock_files(paths)
    if options.get("--out") is not None:
        check_out(options["--out"], is_folder=command == "pay")
    if command == "pay":
        staff_lines = read_lines(options["--staff"])
    events = []
    for name, lines in files:
        events += parse_lines(name, lines, parse_event)
    if command == "pay":
        return pay(events, options, staff_lines)
    return {"check": check, "merge": merge, "hours": hours}[command](
        events, options)


def main():
    sys.set_int_max_str_digits(0)
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    try:
        lines, status = run(sys.argv[1:])
    except (UsageError, OSError) as error:
        print(error, file=sys.stderr)
        return 2
    except ContentError as error:
        lines, status = [str(error)], 1
    for line in lines:
        print(line)
    return status


if __name__ == "__main__":
    sys.exit(main())
