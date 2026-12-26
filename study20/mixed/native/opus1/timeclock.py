"""From time clock files to payslips (see timeclock.txt).

Times are whole minutes since 2000-01-01 00:00, days are whole days since then.
"""
import os
import sys

DAY = 1440
ACTIONS = ["in", "out", "break", "back"]
MONTH_DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]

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
    """Exit status 2, nothing on stdout."""


class ContentError(Exception):
    """An error in the contents of files: the message is all that is printed, status 1."""


# --- Small helpers -----------------------------------------------------------------------

def is_digits(word: str) -> bool:
    if word == "":
        return False
    for ch in word:
        if ch < "0" or ch > "9":
            return False
    return True


def is_id(word: str) -> bool:
    if word == "":
        return False
    for ch in word:
        if not ("a" <= ch <= "z" or "A" <= ch <= "Z" or "0" <= ch <= "9" or ch == "_"):
            return False
    return True


def words_of(line: str) -> list[str]:
    return [w for w in line.replace("\t", " ").split(" ") if w != ""]


def is_skipped(line: str) -> bool:
    text = line.strip(" \t")
    return text == "" or text.startswith("#")


def two(number: int) -> str:
    return str(number).rjust(2, "0")


def duration_text(minutes: int) -> str:
    return str(minutes // 60) + ":" + two(minutes % 60)


def money_text(cents: int) -> str:
    return str(cents // 100) + "." + two(cents % 100)


# --- Dates and times ---------------------------------------------------------------------

def days_in(year: int, month: int) -> int:
    if month == 2 and year % 4 == 0:  # right for 2000 to 2099
        return 29
    return MONTH_DAYS[month - 1]


def parse_day(word: str) -> int:
    """The day of a DATE, or -1."""
    if len(word) != 10 or word[4] != "-" or word[7] != "-":
        return -1
    if not (is_digits(word[0:4]) and is_digits(word[5:7]) and is_digits(word[8:10])):
        return -1
    year = int(word[0:4])
    month = int(word[5:7])
    day = int(word[8:10])
    if year < 2000 or year > 2099 or month < 1 or month > 12:
        return -1
    if day < 1 or day > days_in(year, month):
        return -1
    passed = year - 2000
    total = passed * 365 + (passed + 3) // 4
    for earlier in range(1, month):
        total += days_in(year, earlier)
    return total + day - 1


def day_text(day: int) -> str:
    if day < 0:  # only the Monday before 2000-01-01
        return "1999-12-" + two(32 + day)
    year = 2000
    rest = day
    length = 366
    while rest >= length:
        rest -= length
        year += 1
        length = 366 if year % 4 == 0 else 365
    month = 1
    while rest >= days_in(year, month):
        rest -= days_in(year, month)
        month += 1
    return str(year) + "-" + two(month) + "-" + two(rest + 1)


def monday_of(day: int) -> int:
    return day - (day + 5) % 7  # 2000-01-01 was a Saturday


def parse_time(word: str) -> int:
    """The minute of the day of a TIME, or -1."""
    if len(word) != 5 or word[2] != ":":
        return -1
    if not (is_digits(word[0:2]) and is_digits(word[3:5])):
        return -1
    hour = int(word[0:2])
    minute = int(word[3:5])
    if hour > 23 or minute > 59:
        return -1
    return hour * 60 + minute


def time_text(time: int) -> str:
    return two(time % DAY // 60) + ":" + two(time % 60)


# --- Events ------------------------------------------------------------------------------

class Event:
    def __init__(self, time: int, person: str, action: str) -> None:
        self.time = time
        self.person = person
        self.action = action

    def text(self) -> str:
        return (day_text(self.time // DAY) + " " + time_text(self.time) + " " + self.person + " "
                + self.action)


def parse_event(text: str) -> Event:
    """The event of a line; its time is -1 if the line is wrong."""
    wrong = Event(-1, "", "")
    words = words_of(text)
    if len(words) != 4:
        return wrong
    day = parse_day(words[0])
    minute = parse_time(words[1])
    if day < 0 or minute < 0 or not is_id(words[2]) or words[3] not in ACTIONS:
        return wrong
    return Event(day * DAY + minute, words[2], words[3])


# --- Command line ------------------------------------------------------------------------

class Options:
    def __init__(self, command: str) -> None:
        self.command = command
        self.paths: list[str] = []
        self.first_day = 0
        self.last_day = 40000
        self.persons: list[str] = []
        self.max_shift = 16
        self.skip_problems = False
        self.round = 1
        self.paid_break = 0
        self.by = "day"
        self.format = "text"
        self.out = ""
        self.staff = ""
        self.add: list[Event] = []
        self.drop: list[Event] = []
        self.overtime_after = 40
        self.overtime_rate = 150
        self.holidays: set[int] = set()
        self.holiday_rate = 200
        self.night_from = 0  # no night if both are equal
        self.night_to = 0
        self.night_extra = 25


def number_value(value: str, low: int, high: int) -> int:
    if not is_digits(value):
        raise UsageError("not a number: " + value)
    digits = value.lstrip("0")
    if len(digits) > 6:
        raise UsageError("number too large: " + value)
    number = 0 if digits == "" else int(digits)
    if number < low or number > high:
        raise UsageError("number out of range: " + value)
    return number


def day_value(value: str) -> int:
    day = parse_day(value)
    if day < 0:
        raise UsageError("not a date: " + value)
    return day


def event_value(value: str) -> Event:
    event = parse_event(value)
    if event.time < 0:
        raise UsageError("not an event: " + value)
    return event


def choice_value(value: str, choices: list[str]) -> str:
    if value not in choices:
        raise UsageError("impossible value: " + value)
    return value


def set_night(options: Options, value: str) -> None:
    if len(value) != 11 or value[5] != "-":
        raise UsageError("not a night: " + value)
    start = parse_time(value[0:5])
    end = parse_time(value[6:11])
    if start < 0 or end < 0 or start == end:
        raise UsageError("not a night: " + value)
    options.night_from = start
    options.night_to = end


def set_option(options: Options, name: str, value: str) -> None:
    if name == "--from":
        options.first_day = day_value(value)
    elif name == "--to":
        options.last_day = day_value(value)
    elif name == "--person":
        if not is_id(value):
            raise UsageError("not an ID: " + value)
        options.persons.append(value)
    elif name == "--max-shift":
        options.max_shift = number_value(value, 1, 48)
    elif name == "--round":
        options.round = int(choice_value(value, ["1", "5", "6", "10", "15", "30"]))
    elif name == "--paid-break":
        options.paid_break = number_value(value, 0, 480)
    elif name == "--by":
        options.by = choice_value(value, ["day", "week"])
    elif name == "--format":
        options.format = choice_value(value, ["text", "csv"])
    elif name == "--out" or name == "--staff":
        if value == "":
            raise UsageError("empty file name")
        if name == "--out":
            options.out = value
        else:
            options.staff = value
    elif name == "--add":
        options.add.append(event_value(value))
    elif name == "--drop":
        options.drop.append(event_value(value))
    elif name == "--overtime-after":
        options.overtime_after = number_value(value, 0, 168)
    elif name == "--overtime-rate":
        options.overtime_rate = number_value(value, 100, 500)
    elif name == "--holiday":
        options.holidays.add(day_value(value))
    elif name == "--holiday-rate":
        options.holiday_rate = number_value(value, 100, 500)
    elif name == "--night":
        set_night(options, value)
    else:
        options.night_extra = number_value(value, 0, 500)


def check_out(path: str, is_folder: bool) -> None:
    """--out must be a possible place for a file or for a folder."""
    if is_folder:
        if os.path.exists(path) and not os.path.isdir(path):
            raise UsageError("not a folder: " + path)
    elif os.path.isdir(path) or path.endswith("/"):
        raise UsageError("is a folder: " + path)
    parent = os.path.dirname(path.rstrip("/"))
    while parent != "":
        if os.path.exists(parent) and not os.path.isdir(parent):
            raise UsageError("not a folder: " + parent)
        above = os.path.dirname(parent.rstrip("/"))
        if above == parent:
            break
        parent = above


def parse_options(args: list[str]) -> Options:
    if len(args) == 0 or args[0] not in ALLOWED:
        raise UsageError("the command is check, merge, hours or pay")
    options = Options(args[0])
    allowed = ALLOWED[args[0]]
    at = 1
    while at < len(args):
        arg = args[at]
        at += 1
        if not arg.startswith("-"):
            options.paths.append(arg)
            continue
        if arg not in allowed:
            raise UsageError("unknown option: " + arg)
        if arg == "--skip-problems":
            options.skip_problems = True
            continue
        if at >= len(args) or args[at].startswith("-"):
            raise UsageError("missing value of " + arg)
        set_option(options, arg, args[at])
        at += 1

    if len(options.paths) == 0:
        raise UsageError("no PATH")
    if options.out == "" and (options.command == "merge" or options.command == "pay"):
        raise UsageError("--out is missing")
    if options.command == "pay" and not os.path.isfile(options.staff):
        raise UsageError("no staff file")
    if options.first_day > options.last_day:
        raise UsageError("--from is later than --to")
    for path in options.paths:
        if not os.path.exists(path):
            raise UsageError("does not exist: " + path)
    if options.out != "":
        check_out(options.out, options.command == "pay")
    return options


# --- Files -------------------------------------------------------------------------------

def read_text(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except (OSError, ValueError):
        raise UsageError("cannot read " + path)


def write_text(path: str, lines: list[str]) -> None:
    text = "".join([line + "\n" for line in lines])
    folder = os.path.dirname(path)
    try:
        if folder != "":
            os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
    except OSError:
        raise UsageError("cannot write " + path)


def print_lines(lines: list[str]) -> None:
    sys.stdout.write("".join([line + "\n" for line in lines]))


def clock_files(paths: list[str]) -> list[str]:
    names: list[str] = []
    for path in paths:
        if not os.path.isdir(path):
            names.append(path)
            continue
        folder = path.rstrip("/") + "/"
        try:
            inside = sorted(os.listdir(path))
        except OSError:
            raise UsageError("cannot read " + path)
        for name in inside:
            if name.endswith(".log") and not os.path.isdir(folder + name):
                names.append(folder + name)
    return names


def read_events(options: Options) -> list[Event]:
    """All events with those of --add, each only once, ordered by time."""
    names = clock_files(options.paths)
    texts = [read_text(name) for name in names]
    events: list[Event] = []
    for index, text in enumerate(texts):
        for number, line in enumerate(text.split("\n")):
            if is_skipped(line):
                continue
            event = parse_event(line)
            if event.time < 0:
                raise ContentError("bad line " + names[index] + ":" + str(number + 1))
            events.append(event)
    for event in options.add:
        events.append(event)

    seen: set[str] = set()
    different: list[Event] = []
    for event in events:
        text = event.text()
        if text not in seen:
            seen.add(text)
            different.append(event)
    different.sort(key=lambda e: e.time)
    return different


class Employee:
    def __init__(self, name: str, rate: int) -> None:
        self.name = name
        self.rate = rate  # cents per hour


def parse_rate(text: str) -> int:
    """RATE in cents, or -1."""
    whole = text
    cents = "00"
    point = text.find(".")
    if point >= 0:
        whole = text[:point]
        cents = text[point + 1:]
        if len(cents) == 1:
            cents += "0"
    if len(cents) != 2 or not is_digits(whole) or not is_digits(cents):
        return -1
    return int(whole) * 100 + int(cents)


def parse_staff(name: str, text: str) -> dict[str, Employee]:
    staff: dict[str, Employee] = {}
    for number, line in enumerate(text.split("\n")):
        if is_skipped(line):
            continue
        parts = [part.strip(" \t") for part in line.split(";")]
        good = len(parts) == 3
        if good:
            rate = parse_rate(parts[1])
            if (not is_id(parts[0]) or parts[0] in staff or rate < 0 or parts[2] == ""
                    or "," in parts[2]):
                good = False
            else:
                staff[parts[0]] = Employee(parts[2], rate)
        if not good:
            raise ContentError("bad line " + name + ":" + str(number + 1))
    return staff


# --- Shifts and problems -----------------------------------------------------------------

class Pause:
    def __init__(self, start: int, end: int) -> None:
        self.start = start
        self.end = end


class Shift:
    def __init__(self, person: str, start: int) -> None:
        self.person = person
        self.day = start // DAY
        self.start = start
        self.end = start
        self.pauses: list[Pause] = []
        self.pause_start = -1  # of a break that is still running

    def end_pause(self, time: int) -> None:
        self.pauses.append(Pause(self.pause_start, time))
        self.pause_start = -1

    def pause_time(self) -> int:
        total = 0
        for pause in self.pauses:
            total += pause.end - pause.start
        return total


class Problem:
    def __init__(self, time: int, person: str, text: str) -> None:
        self.time = time
        self.person = person
        self.text = text


class Worksheet:
    """The shifts and problems that follow from the events."""

    def __init__(self) -> None:
        self.shifts: list[Shift] = []
        self.problems: list[Problem] = []

    def report(self, time: int, person: str, text: str) -> None:
        self.problems.append(Problem(time, person, text))

    def follow(self, events: list[Event], max_shift: int) -> None:
        running: dict[str, Shift] = {}
        for event in events:
            person = event.person
            if event.action == "in":
                if person in running:
                    self.report(running[person].start, person, "shift not closed")
                running[person] = Shift(person, event.time)
            elif person not in running:
                self.report(event.time, person, event.action + " without shift")
            elif event.action == "out":
                shift = running[person]
                del running[person]
                self.close(shift, event.time, max_shift)
            else:
                shift = running[person]
                begins = event.action == "break"
                if begins == (shift.pause_start >= 0):
                    self.report(event.time, person, event.action + " not possible")
                elif begins:
                    shift.pause_start = event.time
                else:
                    shift.end_pause(event.time)
        for person in running:
            self.report(running[person].start, person, "shift not closed")

    def close(self, shift: Shift, time: int, max_shift: int) -> None:
        if shift.pause_start >= 0:
            shift.end_pause(time)
        shift.end = time
        self.shifts.append(shift)
        if time - shift.start > max_shift * 60:
            self.report(shift.start, shift.person,
                        "shift longer than " + str(max_shift) + " hours")

    def choose(self, options: Options) -> None:
        self.shifts = [s for s in self.shifts if is_chosen(options, s.day, s.person)]
        self.problems = [p for p in self.problems if is_chosen(options, p.time // DAY, p.person)]
        self.shifts.sort(key=lambda s: s.start)
        self.problems.sort(key=lambda p: p.text)
        self.problems.sort(key=lambda p: p.person)
        self.problems.sort(key=lambda p: p.time)


def is_chosen(options: Options, day: int, person: str) -> bool:
    if day < options.first_day or day > options.last_day:
        return False
    return len(options.persons) == 0 or person in options.persons


def make_worksheet(options: Options) -> Worksheet:
    sheet = Worksheet()
    sheet.follow(read_events(options), options.max_shift)
    sheet.choose(options)
    return sheet


# --- Counting ----------------------------------------------------------------------------

def rounded(time: int, step: int) -> int:
    return (2 * time + step) // (2 * step) * step


def shifts_to_count(options: Options) -> list[Shift]:
    """The chosen shifts with rounded times."""
    sheet = make_worksheet(options)
    if len(sheet.problems) > 0 and not options.skip_problems:
        raise ContentError(str(len(sheet.problems)) + " problems")
    for shift in sheet.shifts:
        shift.start = rounded(shift.start, options.round)
        shift.end = rounded(shift.end, options.round)
        for pause in shift.pauses:
            pause.start = rounded(pause.start, options.round)
            pause.end = rounded(pause.end, options.round)
    return sheet.shifts


def worked_time(shift: Shift, paid_break: int) -> int:
    pause = shift.pause_time()
    return shift.end - shift.start - pause + min(pause, paid_break)


def shifts_by_person(shifts: list[Shift]) -> dict[str, list[Shift]]:
    """The persons are in ASCII order."""
    found: dict[str, list[Shift]] = {}
    for person in sorted({s.person for s in shifts}):
        found[person] = []
    for shift in shifts:
        found[shift.person].append(shift)
    return found


def night_until(time: int, options: Options) -> int:
    """The night minutes from the beginning of all days up to the time."""
    start = options.night_from
    end = options.night_to
    minute = time % DAY
    if start < end:
        return time // DAY * (end - start) + max(0, min(minute, end) - start)
    if start == end:
        return 0
    return time // DAY * (DAY - start + end) + min(minute, end) + max(0, minute - start)


def night_time(shift: Shift, options: Options) -> int:
    total = night_until(shift.end, options) - night_until(shift.start, options)
    for pause in shift.pauses:
        total -= night_until(pause.end, options) - night_until(pause.start, options)
    return total


# --- Commands ----------------------------------------------------------------------------

def check_command(options: Options) -> int:
    problems = make_worksheet(options).problems
    lines: list[str] = []
    for problem in problems:
        lines.append(day_text(problem.time // DAY) + " " + time_text(problem.time) + " "
                     + problem.person + ": " + problem.text)
    lines.append(str(len(problems)) + " problems")
    print_lines(lines)
    return 1 if len(problems) > 0 else 0


def merge_command(options: Options) -> int:
    lines = [event.text() for event in read_events(options)]
    there = set(lines)
    dropped: set[str] = set()
    for event in options.drop:
        text = event.text()
        if text not in there:
            raise ContentError("no event " + text)
        dropped.add(text)
    lines = [line for line in lines if line not in dropped]
    write_text(options.out, lines)
    print_lines([str(len(lines)) + " events"])
    return 0


def hours_command(options: Options) -> int:
    persons = shifts_by_person(shifts_to_count(options))
    lines: list[str] = []
    if options.format == "csv":
        lines.append("person," + options.by + ",minutes")
    for person in persons:
        sums: dict[int, int] = {}
        total = 0
        for shift in persons[person]:
            key = shift.day
            if options.by == "week":
                key = monday_of(key)
            worked = worked_time(shift, options.paid_break)
            sums[key] = sums.get(key, 0) + worked
            total += worked
        if options.format == "csv":
            for key in sorted(sums.keys()):
                lines.append(person + "," + day_text(key) + "," + str(sums[key]))
            continue
        lines.append(person)
        for key in sorted(sums.keys()):
            lines.append("  " + day_text(key) + " " + duration_text(sums[key]))
        lines.append("  total " + duration_text(total))
    if options.out != "":
        write_text(options.out, lines)
    else:
        print_lines(lines)
    return 0


class Payment:
    """One of the four sums of minutes with what is paid for it."""

    def __init__(self, name: str, minutes: int, percent: int, rate: int) -> None:
        self.name = name
        self.minutes = minutes
        self.percent = percent
        self.cents = (2 * minutes * rate * percent + 6000) // 12000


def payments_for(shifts: list[Shift], rate: int, options: Options) -> list[Payment]:
    holiday = 0
    night = 0
    ordinary = 0
    weeks: dict[int, int] = {}
    for shift in shifts:
        worked = worked_time(shift, options.paid_break)
        night += night_time(shift, options)
        if shift.day in options.holidays:
            holiday += worked
        else:
            week = monday_of(shift.day)
            weeks[week] = weeks.get(week, 0) + worked
            ordinary += worked
    overtime = 0
    for week in weeks:
        overtime += max(0, weeks[week] - options.overtime_after * 60)
    return [Payment("regular", ordinary - overtime, 100, rate),
            Payment("overtime", overtime, options.overtime_rate, rate),
            Payment("holiday", holiday, options.holiday_rate, rate),
            Payment("night", night, options.night_extra, rate)]


def payslip(person: str, employee: Employee, shifts: list[Shift], payments: list[Payment],
            gross: int, options: Options) -> list[str]:
    lines = [employee.name + " (" + person + ")", "rate " + money_text(employee.rate), ""]
    for shift in shifts:
        lines.append(day_text(shift.day) + " " + time_text(shift.start) + "-"
                     + time_text(shift.end) + " break " + duration_text(shift.pause_time())
                     + " worked " + duration_text(worked_time(shift, options.paid_break)))
    lines.append("")
    for payment in payments:
        if payment.minutes != 0:
            lines.append(payment.name + " " + duration_text(payment.minutes) + " at "
                         + str(payment.percent) + "% " + money_text(payment.cents))
    lines.append("gross " + money_text(gross))
    return lines


def pay_command(options: Options) -> int:
    staff_text = read_text(options.staff)
    persons = shifts_by_person(shifts_to_count(options))
    staff = parse_staff(options.staff, staff_text)
    for person in persons:
        if person not in staff:
            raise ContentError("not in staff file: " + person)

    folder = options.out.rstrip("/") + "/"
    summary = ["person,name,regular,overtime,holiday,night,gross"]
    lines: list[str] = []
    total = 0
    for person in persons:
        employee = staff[person]
        shifts = persons[person]
        payments = payments_for(shifts, employee.rate, options)
        gross = 0
        cells = [person, employee.name]
        for payment in payments:
            gross += payment.cents
            cells.append(str(payment.minutes))
        cells.append(money_text(gross))
        write_text(folder + person + ".txt",
                   payslip(person, employee, shifts, payments, gross, options))
        summary.append(",".join(cells))
        lines.append(person + " " + money_text(gross))
        total += gross
    write_text(folder + "summary.csv", summary)
    lines.append("total " + money_text(total))
    print_lines(lines)
    return 0


def run_program(args: list[str]) -> int:
    options = parse_options(args)
    if options.command == "check":
        return check_command(options)
    if options.command == "merge":
        return merge_command(options)
    if options.command == "hours":
        return hours_command(options)
    return pay_command(options)


def main() -> int:
    try:
        return run_program(sys.argv[1:])
    except UsageError as error:
        sys.stderr.write("timeclock: " + str(error) + "\n")
        return 2
    except ContentError as error:
        print(str(error))
        return 1


if __name__ == "__main__":
    sys.exit(main())
