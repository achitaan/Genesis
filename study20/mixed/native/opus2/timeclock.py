"""From time clock files to payslips.

A point in time is a whole number of minutes since 1970-01-01 00:00, a day a whole number of
days since then, and money a whole number of cents.
"""
import os
import sys

DAY = 1440  # minutes
ID_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_"

SELECTION = ["--from", "--to", "--person", "--max-shift"]
COUNTING = ["--skip-problems", "--round", "--paid-break"]
ALLOWED = {
    "check": SELECTION,
    "merge": ["--out", "--add", "--drop"],
    "hours": SELECTION + COUNTING + ["--by", "--format", "--out"],
    "pay": SELECTION + COUNTING + ["--staff", "--out", "--overtime-after", "--overtime-rate",
                                   "--holiday", "--holiday-rate", "--night", "--night-extra"],
}


class UsageError(Exception):
    """Wrong command line, or a file that cannot be used: exit status 2."""


class ContentError(Exception):
    """Something in the files is wrong; the text is printed, exit status 1."""


class BadValue(Exception):
    """A text does not have the form it should have."""


class Event:
    def __init__(self, time: int, person: str, action: str) -> None:
        self.time = time
        self.person = person
        self.action = action

    def text(self) -> str:
        return f"{format_moment(self.time)} {self.person} {self.action}"


class Problem:
    def __init__(self, time: int, person: str, text: str) -> None:
        self.time = time
        self.person = person
        self.text = text


class Shift:
    def __init__(self, person: str, start: int) -> None:
        self.person = person
        self.start = start
        self.end = start
        self.day = start // DAY
        self.break_starts: list[int] = []
        self.break_ends: list[int] = []
        self.on_break = False
        self.break_time = 0
        self.worked = 0


class Employee:
    def __init__(self, person: str, rate: int, name: str) -> None:
        self.person = person
        self.rate = rate
        self.name = name


class Options:
    def __init__(self) -> None:
        self.command = ""
        self.paths: list[str] = []
        self.first_day = 0
        self.last_day = 1000000
        self.persons: list[str] = []
        self.max_shift = 16
        self.skip_problems = False
        self.round = 1
        self.paid_break = 0
        self.by_week = False
        self.csv = False
        self.out = ""
        self.has_out = False
        self.staff = ""
        self.has_staff = False
        self.add: list[Event] = []
        self.drop: list[Event] = []
        self.overtime_after = 40
        self.overtime_rate = 150
        self.holidays: list[int] = []
        self.holiday_rate = 200
        self.night_start = 0
        self.night_end = 0  # the same as the start: there is no night
        self.night_extra = 25


# --------------------------------------------------------------- small texts

def parse_number(text: str) -> int:
    if text == "":
        raise BadValue()
    for char in text:
        if char < "0" or char > "9":
            raise BadValue()
    return int(text)


def parse_limited(text: str, low: int, high: int) -> int:
    value = parse_number(text)
    if value < low or value > high:
        raise BadValue()
    return value


def is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def month_length(year: int, month: int) -> int:
    if month == 2:
        return 29 if is_leap(year) else 28
    if month == 4 or month == 6 or month == 9 or month == 11:
        return 30
    return 31


def days_before_year(year: int) -> int:
    before = year - 1
    return before * 365 + before // 4 - before // 100 + before // 400 - 719162


def parse_day(text: str) -> int:
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        raise BadValue()
    year = parse_limited(text[0:4], 2000, 2099)
    month = parse_limited(text[5:7], 1, 12)
    day = parse_limited(text[8:10], 1, month_length(year, month))
    total = days_before_year(year) + day - 1
    for earlier in range(1, month):
        total += month_length(year, earlier)
    return total


def format_day(day: int) -> str:
    year = 1970 + day // 366
    while days_before_year(year + 1) <= day:
        year += 1
    rest = day - days_before_year(year)
    month = 1
    while rest >= month_length(year, month):
        rest -= month_length(year, month)
        month += 1
    return f"{year:04d}-{month:02d}-{rest + 1:02d}"


def parse_clock(text: str) -> int:
    if len(text) != 5 or text[2] != ":":
        raise BadValue()
    return parse_limited(text[0:2], 0, 23) * 60 + parse_limited(text[3:5], 0, 59)


def format_clock(time: int) -> str:
    return f"{time % DAY // 60:02d}:{time % 60:02d}"


def format_moment(time: int) -> str:
    return format_day(time // DAY) + " " + format_clock(time)


def format_duration(minutes: int) -> str:
    return f"{minutes // 60}:{minutes % 60:02d}"


def format_money(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"


def parse_person(text: str) -> str:
    if text == "":
        raise BadValue()
    for char in text:
        if char not in ID_CHARS:
            raise BadValue()
    return text


def parse_event(text: str) -> Event:
    words = [word for word in text.replace("\t", " ").split(" ") if word != ""]
    if len(words) != 4 or words[3] not in ["in", "out", "break", "back"]:
        raise BadValue()
    time = parse_day(words[0]) * DAY + parse_clock(words[1])
    return Event(time, parse_person(words[2]), words[3])


def parse_rate(text: str) -> int:
    point = text.find(".")
    if point < 0:
        return parse_number(text) * 100
    cents = text[point + 1:]
    if len(cents) == 1:
        cents += "0"
    if len(cents) != 2:
        raise BadValue()
    return parse_number(text[:point]) * 100 + parse_number(cents)


# -------------------------------------------------------------- command line

def choose(value: str, first: str, second: str) -> bool:
    """True for the second one of two words."""
    if value != first and value != second:
        raise BadValue()
    return value == second


def set_option(options: Options, name: str, value: str) -> None:
    if name == "--from":
        options.first_day = parse_day(value)
    elif name == "--to":
        options.last_day = parse_day(value)
    elif name == "--person":
        options.persons.append(parse_person(value))
    elif name == "--max-shift":
        options.max_shift = parse_limited(value, 1, 48)
    elif name == "--round":
        if value not in ["1", "5", "6", "10", "15", "30"]:
            raise BadValue()
        options.round = int(value)
    elif name == "--paid-break":
        options.paid_break = parse_limited(value, 0, 480)
    elif name == "--by":
        options.by_week = choose(value, "day", "week")
    elif name == "--format":
        options.csv = choose(value, "text", "csv")
    elif name == "--out":
        options.out = value
        options.has_out = True
    elif name == "--staff":
        options.staff = value
        options.has_staff = True
    elif name == "--add":
        options.add.append(parse_event(value))
    elif name == "--drop":
        options.drop.append(parse_event(value))
    elif name == "--overtime-after":
        options.overtime_after = parse_limited(value, 0, 168)
    elif name == "--overtime-rate":
        options.overtime_rate = parse_limited(value, 100, 500)
    elif name == "--holiday":
        options.holidays.append(parse_day(value))
    elif name == "--holiday-rate":
        options.holiday_rate = parse_limited(value, 100, 500)
    elif name == "--night":
        if len(value) != 11 or value[5] != "-":
            raise BadValue()
        options.night_start = parse_clock(value[0:5])
        options.night_end = parse_clock(value[6:11])
        if options.night_start == options.night_end:
            raise BadValue()
    else:
        options.night_extra = parse_limited(value, 0, 500)


def check_out(path: str, is_folder: bool) -> None:
    if path == "":
        raise UsageError("empty --out")
    if is_folder:
        if os.path.exists(path) and not os.path.isdir(path):
            raise UsageError("not a folder: " + path)
    elif os.path.isdir(path) or path.endswith("/"):
        raise UsageError("not a file: " + path)
    above = os.path.dirname(path)
    while above != "" and above != "/":
        if os.path.exists(above) and not os.path.isdir(above):
            raise UsageError("not a folder: " + above)
        above = os.path.dirname(above)


def parse_options(args: list[str]) -> Options:
    options = Options()
    if len(args) == 0 or args[0] not in ALLOWED:
        raise UsageError("the first argument must be check, merge, hours or pay")
    options.command = args[0]
    position = 1
    while position < len(args):
        arg = args[position]
        position += 1
        if not arg.startswith("-"):
            options.paths.append(arg)
            continue
        if arg not in ALLOWED[options.command]:
            raise UsageError("unknown option " + arg)
        if arg == "--skip-problems":
            options.skip_problems = True
            continue
        if position == len(args) or args[position].startswith("-"):
            raise UsageError("missing value of " + arg)
        value = args[position]
        position += 1
        try:
            set_option(options, arg, value)
        except BadValue:
            raise UsageError("wrong value of " + arg)
    check_options(options)
    return options


def check_options(options: Options) -> None:
    if len(options.paths) == 0:
        raise UsageError("no PATH")
    for path in options.paths:
        if not os.path.exists(path):
            raise UsageError("no such file: " + path)
    if options.first_day > options.last_day:
        raise UsageError("--from is later than --to")
    if options.command == "merge" or options.command == "pay":
        if not options.has_out:
            raise UsageError("missing --out")
    if options.has_out:
        check_out(options.out, options.command == "pay")
    if options.command == "pay":
        if not options.has_staff:
            raise UsageError("missing --staff")
        if not os.path.exists(options.staff) or os.path.isdir(options.staff):
            raise UsageError("no such file: " + options.staff)


# --------------------------------------------------------------------- files

def read_lines(path: str) -> list[str]:
    """The lines of a file without space around them."""
    try:
        with open(path, encoding="utf-8") as file:
            text = file.read()
    except (OSError, ValueError):
        raise UsageError("cannot read " + path)
    return [line.strip(" \t") for line in text.split("\n")]


def write_lines(path: str, lines: list[str]) -> None:
    folder = os.path.dirname(path)
    try:
        if folder != "":
            os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            for line in lines:
                file.write(line + "\n")
    except OSError:
        raise UsageError("cannot write " + path)


def clock_files(paths: list[str]) -> list[str]:
    files: list[str] = []
    for path in paths:
        if not os.path.isdir(path):
            files.append(path)
            continue
        folder = path.rstrip("/")
        try:
            names = sorted(os.listdir(path))
        except OSError:
            raise UsageError("cannot read " + path)
        for name in names:
            if name.endswith(".log") and os.path.isfile(folder + "/" + name):
                files.append(folder + "/" + name)
    return files


def read_events(options: Options) -> list[Event]:
    """All events in order, without repeated ones."""
    contents: list[list[str]] = []
    names = clock_files(options.paths)
    for name in names:
        contents.append(read_lines(name))
    events: list[Event] = []
    for i in range(len(names)):
        number = 0
        for line in contents[i]:
            number += 1
            if line == "" or line.startswith("#"):
                continue
            try:
                events.append(parse_event(line))
            except BadValue:
                raise ContentError(f"bad line {names[i]}:{number}")
    events += options.add
    seen: set[str] = set()
    different: list[Event] = []
    for event in events:
        text = event.text()
        if text not in seen:
            seen.add(text)
            different.append(event)
    different.sort(key=lambda e: e.time)
    return different


def read_staff(path: str) -> dict[str, Employee]:
    staff: dict[str, Employee] = {}
    number = 0
    for line in read_lines(path):
        number += 1
        if line == "" or line.startswith("#"):
            continue
        try:
            parts = [part.strip(" \t") for part in line.split(";")]
            if len(parts) != 3 or parts[2] == "" or "," in parts[2]:
                raise BadValue()
            person = parse_person(parts[0])
            if person in staff:
                raise BadValue()
            staff[person] = Employee(person, parse_rate(parts[1]), parts[2])
        except BadValue:
            raise ContentError(f"bad line {path}:{number}")
    return staff


# -------------------------------------------------------- shifts and problems

class Timesheet:
    """The shifts and problems that follow from the events."""

    def __init__(self, events: list[Event], max_shift: int) -> None:
        self.max_shift = max_shift
        self.shifts: list[Shift] = []
        self.problems: list[Problem] = []
        self.open: dict[str, Shift] = {}
        for event in events:
            self.follow(event)
        for shift in self.open.values():
            self.report(shift.start, shift.person, "shift not closed")

    def report(self, time: int, person: str, text: str) -> None:
        self.problems.append(Problem(time, person, text))

    def follow(self, event: Event) -> None:
        person = event.person
        if event.action == "in":
            if person in self.open:
                self.report(self.open[person].start, person, "shift not closed")
            self.open[person] = Shift(person, event.time)
            return
        if person not in self.open:
            self.report(event.time, person, event.action + " without shift")
            return
        shift = self.open[person]
        if event.action == "out":
            if shift.on_break:
                shift.break_ends.append(event.time)
            shift.end = event.time
            if shift.end - shift.start > self.max_shift * 60:
                self.report(shift.start, person, f"shift longer than {self.max_shift} hours")
            self.shifts.append(shift)
            del self.open[person]
        elif event.action == "break":
            if shift.on_break:
                self.report(event.time, person, "break not possible")
            else:
                shift.on_break = True
                shift.break_starts.append(event.time)
        elif shift.on_break:
            shift.on_break = False
            shift.break_ends.append(event.time)
        else:
            self.report(event.time, person, "back not possible")


def is_chosen(options: Options, day: int, person: str) -> bool:
    if day < options.first_day or day > options.last_day:
        return False
    return len(options.persons) == 0 or person in options.persons


def round_time(time: int, step: int) -> int:
    return (2 * time + step) // (2 * step) * step


def count_shift(shift: Shift, options: Options) -> None:
    """Round the times of a shift and find its break time and worked time."""
    shift.start = round_time(shift.start, options.round)
    shift.end = round_time(shift.end, options.round)
    for i in range(len(shift.break_starts)):
        shift.break_starts[i] = round_time(shift.break_starts[i], options.round)
        shift.break_ends[i] = round_time(shift.break_ends[i], options.round)
        shift.break_time += shift.break_ends[i] - shift.break_starts[i]
    paid = min(shift.break_time, options.paid_break)
    shift.worked = shift.end - shift.start - shift.break_time + paid


def counted_shifts(options: Options) -> dict[str, list[Shift]]:
    """The chosen shifts of each person, in the order of time."""
    sheet = Timesheet(read_events(options), options.max_shift)
    problems = 0
    for problem in sheet.problems:
        if is_chosen(options, problem.time // DAY, problem.person):
            problems += 1
    if problems > 0 and not options.skip_problems:
        raise ContentError(f"{problems} problems")
    result: dict[str, list[Shift]] = {}
    for shift in sheet.shifts:
        if is_chosen(options, shift.day, shift.person):
            count_shift(shift, options)
            if shift.person not in result:
                result[shift.person] = []
            result[shift.person].append(shift)
    return result


def monday(day: int) -> int:
    return day - (day + 3) % 7  # 1970-01-01 was a Thursday


# ------------------------------------------------------------------ commands

def run_check(options: Options) -> int:
    sheet = Timesheet(read_events(options), options.max_shift)
    chosen = [p for p in sheet.problems if is_chosen(options, p.time // DAY, p.person)]
    chosen.sort(key=lambda p: (p.time, p.person, p.text))
    for problem in chosen:
        print(f"{format_moment(problem.time)} {problem.person}: {problem.text}")
    print(f"{len(chosen)} problems")
    return 1 if len(chosen) > 0 else 0


def run_merge(options: Options) -> int:
    lines = [event.text() for event in read_events(options)]
    present = set(lines)
    dropped: set[str] = set()
    for event in options.drop:
        text = event.text()
        if text not in present:
            raise ContentError("no event " + text)
        dropped.add(text)
    lines = [line for line in lines if line not in dropped]
    write_lines(options.out, lines)
    print(f"{len(lines)} events")
    return 0


def run_hours(options: Options) -> int:
    shifts = counted_shifts(options)
    lines: list[str] = []
    if options.csv:
        lines.append("person,week,minutes" if options.by_week else "person,day,minutes")
    for person in sorted(shifts):
        sums: dict[int, int] = {}
        total = 0
        for shift in shifts[person]:
            key = monday(shift.day) if options.by_week else shift.day
            sums[key] = sums.get(key, 0) + shift.worked
            total += shift.worked
        if not options.csv:
            lines.append(person)
        for key in sorted(sums):
            if options.csv:
                lines.append(f"{person},{format_day(key)},{sums[key]}")
            else:
                lines.append(f"  {format_day(key)} {format_duration(sums[key])}")
        if not options.csv:
            lines.append("  total " + format_duration(total))
    if options.has_out:
        write_lines(options.out, lines)
    else:
        for line in lines:
            print(line)
    return 0


def night_minutes(start: int, end: int, options: Options) -> int:
    """The minutes from start to end that lie in the night window of any day."""
    length = (options.night_end - options.night_start) % DAY
    total = 0
    for day in range(start // DAY - 1, end // DAY + 1):
        night = day * DAY + options.night_start
        total += max(0, min(end, night + length) - max(start, night))
    return total


class Payslip:
    """What one person gets."""

    def __init__(self, employee: Employee, shifts: list[Shift], options: Options) -> None:
        self.employee = employee
        self.shifts = shifts
        self.gross = 0
        self.lines: list[str] = []
        self.regular = 0
        self.overtime = 0
        self.holiday = 0
        self.night = 0
        self.add_minutes(options)
        self.write(options)

    def add_minutes(self, options: Options) -> None:
        weeks: dict[int, int] = {}
        for shift in self.shifts:
            self.night += night_minutes(shift.start, shift.end, options)
            for i in range(len(shift.break_starts)):
                self.night -= night_minutes(shift.break_starts[i], shift.break_ends[i], options)
            if shift.day in options.holidays:
                self.holiday += shift.worked
            else:
                week = monday(shift.day)
                weeks[week] = weeks.get(week, 0) + shift.worked
        for worked in weeks.values():
            over = max(0, worked - options.overtime_after * 60)
            self.overtime += over
            self.regular += worked - over

    def pay(self, kind: str, minutes: int, percent: int) -> None:
        if minutes == 0:
            return
        cents = (2 * minutes * self.employee.rate * percent + 6000) // 12000
        self.gross += cents
        self.lines.append(
            f"{kind} {format_duration(minutes)} at {percent}% {format_money(cents)}")

    def write(self, options: Options) -> None:
        self.lines.append(f"{self.employee.name} ({self.employee.person})")
        self.lines.append("rate " + format_money(self.employee.rate))
        self.lines.append("")
        for shift in self.shifts:
            self.lines.append(
                f"{format_day(shift.day)} {format_clock(shift.start)}-{format_clock(shift.end)} "
                f"break {format_duration(shift.break_time)} worked {format_duration(shift.worked)}")
        self.lines.append("")
        self.pay("regular", self.regular, 100)
        self.pay("overtime", self.overtime, options.overtime_rate)
        self.pay("holiday", self.holiday, options.holiday_rate)
        self.pay("night", self.night, options.night_extra)
        self.lines.append("gross " + format_money(self.gross))

    def summary(self) -> str:
        return (f"{self.employee.person},{self.employee.name},{self.regular},{self.overtime},"
                f"{self.holiday},{self.night},{format_money(self.gross)}")


def run_pay(options: Options) -> int:
    shifts = counted_shifts(options)
    staff = read_staff(options.staff)
    persons = sorted(shifts)
    for person in persons:
        if person not in staff:
            raise ContentError("not in staff file: " + person)
    summary = ["person,name,regular,overtime,holiday,night,gross"]
    output: list[str] = []
    total = 0
    for person in persons:
        slip = Payslip(staff[person], shifts[person], options)
        write_lines(os.path.join(options.out, person + ".txt"), slip.lines)
        summary.append(slip.summary())
        output.append(person + " " + format_money(slip.gross))
        total += slip.gross
    write_lines(os.path.join(options.out, "summary.csv"), summary)
    output.append("total " + format_money(total))
    print("\n".join(output))
    return 0


def main() -> int:
    try:
        options = parse_options(sys.argv[1:])
        if options.command == "check":
            return run_check(options)
        if options.command == "merge":
            return run_merge(options)
        if options.command == "hours":
            return run_hours(options)
        return run_pay(options)
    except UsageError as error:
        print("timeclock: " + str(error), file=sys.stderr)
        return 2
    except ContentError as error:
        print(str(error))
        return 1


if __name__ == "__main__":
    sys.exit(main())
