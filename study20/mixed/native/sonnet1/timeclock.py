import os
import sys

DIGITS = "0123456789"
ID_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
ACTIONS = ["in", "out", "break", "back"]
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
    pass


class Failure(Exception):
    """Ends the program with exit status 1 and a single line."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class Event:
    def __init__(self, date: str, time: str, person: str, action: str):
        self.date = date
        self.time = time
        self.person = person
        self.action = action

    def text(self) -> str:
        return self.date + " " + self.time + " " + self.person + " " + self.action


class Shift:
    def __init__(self, person: str, date: str, start: int):
        self.person = person
        self.date = date
        self.start = start
        self.end = 0
        self.breaks: list[tuple[int, int]] = []
        self.break_start = -1
        self.worked = 0
        self.break_time = 0


class Problem:
    def __init__(self, date: str, time: str, person: str, message: str):
        self.date = date
        self.time = time
        self.person = person
        self.message = message


class Options:
    def __init__(self):
        self.command = ""
        self.paths: list[str] = []
        self.out = ""
        self.has_out = False
        self.staff = ""
        self.has_staff = False
        self.adds: list[Event] = []
        self.drops: list[Event] = []
        self.first_day = ""
        self.last_day = ""
        self.persons: set[str] = set()
        self.max_shift = 16
        self.skip = False
        self.round = 1
        self.paid_break = 0
        self.by = "day"
        self.style = "text"
        self.overtime_after = 40
        self.overtime_rate = 150
        self.holidays: set[str] = set()
        self.holiday_rate = 200
        self.night_from = -1
        self.night_to = -1
        self.night_extra = 25


# ---------------------------------------------------------------- dates

def all_in(text: str, allowed: str) -> bool:
    if text == "":
        return False
    for ch in text:
        if ch not in allowed:
            return False
    return True


def month_length(year: int, month: int) -> int:
    if month == 2:
        leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
        return 29 if leap else 28
    if month in [4, 6, 9, 11]:
        return 30
    return 31


def is_date(text: str) -> bool:
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return False
    if not all_in(text[0:4] + text[5:7] + text[8:10], DIGITS):
        return False
    year = int(text[0:4])
    month = int(text[5:7])
    day = int(text[8:10])
    if year < 2000 or year > 2099 or month < 1 or month > 12:
        return False
    return 1 <= day <= month_length(year, month)


def day_number(date: str) -> int:
    """Days since 2000-01-01."""
    year = int(date[0:4])
    month = int(date[5:7])
    total = 0
    for y in range(2000, year):
        total += month_length(y, 2) + 337
    for m in range(1, month):
        total += month_length(year, m)
    return total + int(date[8:10]) - 1


def day_text(number: int) -> str:
    year = 2000
    if number < 0:
        year = 1999
        number += 365
    while number >= month_length(year, 2) + 337:
        number -= month_length(year, 2) + 337
        year += 1
    month = 1
    while number >= month_length(year, month):
        number -= month_length(year, month)
        month += 1
    return str(year) + "-" + str(month).zfill(2) + "-" + str(number + 1).zfill(2)


def monday_of(date: str) -> str:
    number = day_number(date)
    # 2000-01-01 was a Saturday.
    return day_text(number - (number + 5) % 7)


def is_time(text: str) -> bool:
    if len(text) != 5 or text[2] != ":" or not all_in(text[0:2] + text[3:5], DIGITS):
        return False
    return int(text[0:2]) <= 23 and int(text[3:5]) <= 59


def minute_of_day(time: str) -> int:
    return int(time[0:2]) * 60 + int(time[3:5])


def clock_text(minute: int) -> str:
    minute %= 1440
    return str(minute // 60).zfill(2) + ":" + str(minute % 60).zfill(2)


def duration(minutes: int) -> str:
    return str(minutes // 60) + ":" + str(minutes % 60).zfill(2)


def money(cents: int) -> str:
    return str(cents // 100) + "." + str(cents % 100).zfill(2)


# ---------------------------------------------------------------- command line

def split_words(line: str) -> list[str]:
    return [w for w in line.replace("\t", " ").split(" ") if w != ""]


def is_event(words: list[str]) -> bool:
    return (len(words) == 4 and is_date(words[0]) and is_time(words[1])
            and all_in(words[2], ID_CHARS) and words[3] in ACTIONS)


def event_value(value: str) -> Event:
    words = split_words(value)
    if not is_event(words):
        raise UsageError()
    return Event(words[0], words[1], words[2], words[3])


def number_value(value: str, low: int, high: int) -> int:
    if not all_in(value, DIGITS):
        raise UsageError()
    digits = value.lstrip("0")
    if len(digits) > 6:
        raise UsageError()
    number = 0
    if digits != "":
        number = int(digits)
    if number < low or number > high:
        raise UsageError()
    return number


def date_value(value: str) -> str:
    if not is_date(value):
        raise UsageError()
    return value


def choice(value: str, choices: list[str]) -> str:
    if value not in choices:
        raise UsageError()
    return value


def set_option(options: Options, name: str, value: str) -> None:
    if name == "--out":
        options.out = value
        options.has_out = True
    elif name == "--staff":
        options.staff = value
        options.has_staff = True
    elif name == "--add":
        options.adds.append(event_value(value))
    elif name == "--drop":
        options.drops.append(event_value(value))
    elif name == "--from":
        options.first_day = date_value(value)
    elif name == "--to":
        options.last_day = date_value(value)
    elif name == "--person":
        if not all_in(value, ID_CHARS):
            raise UsageError()
        options.persons.add(value)
    elif name == "--max-shift":
        options.max_shift = number_value(value, 1, 48)
    elif name == "--round":
        options.round = int(choice(value, ["1", "5", "6", "10", "15", "30"]))
    elif name == "--paid-break":
        options.paid_break = number_value(value, 0, 480)
    elif name == "--by":
        options.by = choice(value, ["day", "week"])
    elif name == "--format":
        options.style = choice(value, ["text", "csv"])
    elif name == "--overtime-after":
        options.overtime_after = number_value(value, 0, 168)
    elif name == "--overtime-rate":
        options.overtime_rate = number_value(value, 100, 500)
    elif name == "--holiday":
        options.holidays.add(date_value(value))
    elif name == "--holiday-rate":
        options.holiday_rate = number_value(value, 100, 500)
    elif name == "--night":
        if len(value) != 11 or value[5] != "-":
            raise UsageError()
        first = value[0:5]
        second = value[6:11]
        if not is_time(first) or not is_time(second) or first == second:
            raise UsageError()
        options.night_from = minute_of_day(first)
        options.night_to = minute_of_day(second)
    else:
        options.night_extra = number_value(value, 0, 500)


def parse_arguments(arguments: list[str]) -> Options:
    options = Options()
    if len(arguments) == 0 or arguments[0] not in ALLOWED:
        raise UsageError()
    options.command = arguments[0]
    allowed = ALLOWED[options.command]
    position = 1
    while position < len(arguments):
        argument = arguments[position]
        position += 1
        if not argument.startswith("-"):
            options.paths.append(argument)
        elif argument not in allowed:
            raise UsageError()
        elif argument == "--skip-problems":
            options.skip = True
        else:
            if position >= len(arguments) or arguments[position].startswith("-"):
                raise UsageError()
            set_option(options, argument, arguments[position])
            position += 1
    check_request(options)
    return options


def below_file(path: str) -> bool:
    parent = os.path.dirname(path)
    while parent != "" and parent != os.path.dirname(parent):
        if os.path.exists(parent) and not os.path.isdir(parent):
            return True
        parent = os.path.dirname(parent)
    return False


def check_request(options: Options) -> None:
    command = options.command
    if len(options.paths) == 0:
        raise UsageError()
    if (command == "merge" or command == "pay") and not options.has_out:
        raise UsageError()
    if command == "pay" and not options.has_staff:
        raise UsageError()
    if options.first_day != "" and options.last_day != "" and options.first_day > options.last_day:
        raise UsageError()
    for path in options.paths:
        if not os.path.exists(path):
            raise UsageError()
    if options.has_staff and not os.path.isfile(options.staff):
        raise UsageError()
    if options.has_out:
        out = options.out
        if out == "" or below_file(out):
            raise UsageError()
        if command == "pay":
            if os.path.exists(out) and not os.path.isdir(out):
                raise UsageError()
        elif os.path.isdir(out) or out.endswith("/"):
            raise UsageError()


# ---------------------------------------------------------------- reading

def read_lines(path: str) -> list[str]:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read().split("\n")
    except OSError:
        raise UsageError()


def clock_files(paths: list[str]) -> list[str]:
    names: list[str] = []
    for path in paths:
        if not os.path.isdir(path):
            names.append(path)
            continue
        try:
            entries = sorted(os.listdir(path))
        except OSError:
            raise UsageError()
        for entry in entries:
            name = path.rstrip("/") + "/" + entry
            if entry.endswith(".log") and os.path.isfile(name):
                names.append(name)
    return names


def read_events(paths: list[str]) -> list[Event]:
    events: list[Event] = []
    names = clock_files(paths)
    contents = [read_lines(name) for name in names]
    for f in range(len(names)):
        lines = contents[f]
        for index in range(len(lines)):
            words = split_words(lines[index])
            if len(words) == 0 or words[0].startswith("#"):
                continue
            if not is_event(words):
                raise Failure("bad line " + names[f] + ":" + str(index + 1))
            events.append(Event(words[0], words[1], words[2], words[3]))
    return events


def combine(events: list[Event]) -> list[Event]:
    """Without repetitions, ordered by date and time, else as read."""
    seen: set[str] = set()
    keys: list[tuple[str, str, int]] = []
    for index in range(len(events)):
        event = events[index]
        text = event.text()
        if text not in seen:
            seen.add(text)
            keys.append((event.date, event.time, index))
    keys.sort()
    return [events[key[2]] for key in keys]


# ---------------------------------------------------------------- shifts

def absolute(event: Event) -> int:
    return day_number(event.date) * 1440 + minute_of_day(event.time)


def find_shifts(events: list[Event], max_shift: int, problems: list[Problem]) -> list[Shift]:
    open_shifts: dict[str, Shift] = {}
    open_times: dict[str, str] = {}
    shifts: list[Shift] = []
    for event in events:
        person = event.person
        action = event.action
        now = absolute(event)
        if action == "in":
            if person in open_shifts:
                old = open_shifts[person]
                problems.append(Problem(old.date, open_times[person], person, "shift not closed"))
            open_shifts[person] = Shift(person, event.date, now)
            open_times[person] = event.time
            continue
        if person not in open_shifts:
            problems.append(Problem(event.date, event.time, person, action + " without shift"))
            continue
        shift = open_shifts[person]
        if action == "break":
            if shift.break_start >= 0:
                problems.append(Problem(event.date, event.time, person, "break not possible"))
            else:
                shift.break_start = now
        elif action == "back":
            if shift.break_start < 0:
                problems.append(Problem(event.date, event.time, person, "back not possible"))
            else:
                shift.breaks.append((shift.break_start, now))
                shift.break_start = -1
        else:
            if shift.break_start >= 0:
                shift.breaks.append((shift.break_start, now))
                shift.break_start = -1
            shift.end = now
            if now - shift.start > max_shift * 60:
                message = "shift longer than " + str(max_shift) + " hours"
                problems.append(Problem(shift.date, open_times[person], person, message))
            shifts.append(shift)
            del open_shifts[person]
    for person in open_shifts:
        shift = open_shifts[person]
        problems.append(Problem(shift.date, open_times[person], person, "shift not closed"))
    return shifts


def is_chosen(options: Options, date: str, person: str) -> bool:
    if options.first_day != "" and date < options.first_day:
        return False
    if options.last_day != "" and date > options.last_day:
        return False
    return len(options.persons) == 0 or person in options.persons


def rounded(minute: int, step: int) -> int:
    return (2 * minute + step) // (2 * step) * step


def count_shift(shift: Shift, step: int, paid_break: int) -> None:
    shift.start = rounded(shift.start, step)
    shift.end = rounded(shift.end, step)
    shift.breaks = [(rounded(b[0], step), rounded(b[1], step)) for b in shift.breaks]
    shift.break_time = 0
    for pause in shift.breaks:
        shift.break_time += pause[1] - pause[0]
    shift.worked = shift.end - shift.start - shift.break_time + min(shift.break_time, paid_break)


# ---------------------------------------------------------------- output

def write_lines(path: str, lines: list[str]) -> None:
    try:
        folder = os.path.dirname(path)
        if folder != "":
            os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("".join([line + "\n" for line in lines]))
    except OSError:
        raise UsageError()


def merge(options: Options, events: list[Event]) -> int:
    merged = combine(events + options.adds)
    texts = [event.text() for event in merged]
    for drop in options.drops:
        if drop.text() not in texts:
            raise Failure("no event " + drop.text())
        texts.remove(drop.text())
    write_lines(options.out, texts)
    print(str(len(texts)) + " events")
    return 0


def check(problems: list[Problem]) -> int:
    for p in problems:
        print(p.date + " " + p.time + " " + p.person + ": " + p.message)
    print(str(len(problems)) + " problems")
    return 1 if len(problems) > 0 else 0


def by_person(shifts: list[Shift]) -> dict[str, list[Shift]]:
    result: dict[str, list[Shift]] = {}
    for shift in shifts:
        if shift.person not in result:
            result[shift.person] = []
        result[shift.person].append(shift)
    for person in result:
        keys: list[tuple[int, int]] = []
        for index in range(len(result[person])):
            keys.append((result[person][index].start, index))
        keys.sort()
        result[person] = [result[person][key[1]] for key in keys]
    return result


def hours(options: Options, shifts: list[Shift]) -> int:
    persons = by_person(shifts)
    csv = options.style == "csv"
    lines: list[str] = []
    if csv:
        lines.append("person," + options.by + ",minutes")
    for person in sorted(persons):
        sums: dict[str, int] = {}
        total = 0
        for shift in persons[person]:
            key = shift.date
            if options.by == "week":
                key = monday_of(shift.date)
            sums[key] = sums.get(key, 0) + shift.worked
            total += shift.worked
        if not csv:
            lines.append(person)
        for key in sorted(sums):
            if csv:
                lines.append(person + "," + key + "," + str(sums[key]))
            else:
                lines.append("  " + key + " " + duration(sums[key]))
        if not csv:
            lines.append("  total " + duration(total))
    if options.has_out:
        write_lines(options.out, lines)
    else:
        for line in lines:
            print(line)
    return 0


class Employee:
    def __init__(self, rate: int, name: str):
        self.rate = rate
        self.name = name


def rate_cents(text: str) -> int:
    """The rate in cents, or -1 if it is not written correctly."""
    pieces = text.split(".")
    if len(pieces) > 2 or not all_in(pieces[0], DIGITS):
        return -1
    fraction = "00"
    if len(pieces) == 2:
        if len(pieces[1]) > 2 or not all_in(pieces[1], DIGITS):
            return -1
        fraction = (pieces[1] + "0")[0:2]
    return int(pieces[0]) * 100 + int(fraction)


def read_staff(path: str, lines: list[str]) -> dict[str, Employee]:
    staff: dict[str, Employee] = {}
    for index in range(len(lines)):
        line = lines[index].strip(" \t")
        if line == "" or line.startswith("#"):
            continue
        parts = [part.strip(" \t") for part in line.split(";")]
        good = len(parts) == 3 and all_in(parts[0], ID_CHARS) and parts[0] not in staff
        if good:
            good = rate_cents(parts[1]) >= 0 and parts[2] != "" and "," not in parts[2]
        if not good:
            raise Failure("bad line " + path + ":" + str(index + 1))
        staff[parts[0]] = Employee(rate_cents(parts[1]), parts[2])
    return staff


def overlap(a: int, b: int, c: int, d: int) -> int:
    return max(0, min(b, d) - max(a, c))


def night_minutes(options: Options, shift: Shift) -> int:
    if options.night_from < 0:
        return 0
    length = (options.night_to - options.night_from) % 1440
    total = 0
    for day in range(shift.start // 1440 - 1, shift.end // 1440 + 1):
        first = day * 1440 + options.night_from
        last = first + length
        total += overlap(shift.start, shift.end, first, last)
        for pause in shift.breaks:
            total -= overlap(pause[0], pause[1], first, last)
    return total


def amount(minutes: int, rate: int, percent: int) -> int:
    return (2 * minutes * rate * percent + 6000) // 12000


def pay(options: Options, shifts: list[Shift], staff_lines: list[str]) -> int:
    staff = read_staff(options.staff, staff_lines)
    persons = by_person(shifts)
    for person in sorted(persons):
        if person not in staff:
            raise Failure("not in staff file: " + person)
    summary = ["person,name,regular,overtime,holiday,night,gross"]
    slips: list[tuple[str, list[str]]] = []
    printed: list[str] = []
    total = 0
    for person in sorted(persons):
        employee = staff[person]
        lines = [employee.name + " (" + person + ")", "rate " + money(employee.rate), ""]
        holiday = 0
        night = 0
        weeks: dict[str, int] = {}
        for shift in persons[person]:
            lines.append(shift.date + " " + clock_text(shift.start) + "-" + clock_text(shift.end)
                         + " break " + duration(shift.break_time)
                         + " worked " + duration(shift.worked))
            night += night_minutes(options, shift)
            if shift.date in options.holidays:
                holiday += shift.worked
            else:
                week = monday_of(shift.date)
                weeks[week] = weeks.get(week, 0) + shift.worked
        lines.append("")
        regular = 0
        overtime = 0
        for week in weeks:
            extra = max(0, weeks[week] - options.overtime_after * 60)
            overtime += extra
            regular += weeks[week] - extra
        kinds = [("regular", regular, 100), ("overtime", overtime, options.overtime_rate),
                 ("holiday", holiday, options.holiday_rate), ("night", night, options.night_extra)]
        gross = 0
        for kind in kinds:
            cents = amount(kind[1], employee.rate, kind[2])
            gross += cents
            if kind[1] != 0:
                lines.append(kind[0] + " " + duration(kind[1]) + " at " + str(kind[2]) + "% "
                             + money(cents))
        lines.append("gross " + money(gross))
        slips.append((person, lines))
        summary.append(",".join([person, employee.name, str(regular), str(overtime),
                                 str(holiday), str(night), money(gross)]))
        printed.append(person + " " + money(gross))
        total += gross
    folder = options.out.rstrip("/")
    if folder == "":
        folder = "/"
    for slip in slips:
        write_lines(os.path.join(folder, slip[0] + ".txt"), slip[1])
    write_lines(os.path.join(folder, "summary.csv"), summary)
    for line in printed:
        print(line)
    print("total " + money(total))
    return 0


def execute(options: Options) -> int:
    staff_lines: list[str] = []
    if options.has_staff:
        staff_lines = read_lines(options.staff)
    events = read_events(options.paths)
    if options.command == "merge":
        return merge(options, events)
    problems: list[Problem] = []
    shifts = find_shifts(combine(events), options.max_shift, problems)
    keys: list[tuple[str, str, str, str, int]] = []
    for index in range(len(problems)):
        p = problems[index]
        if is_chosen(options, p.date, p.person):
            keys.append((p.date, p.time, p.person, p.message, index))
    keys.sort()
    chosen_problems = [problems[key[4]] for key in keys]
    if options.command == "check":
        return check(chosen_problems)
    if len(chosen_problems) > 0 and not options.skip:
        raise Failure(str(len(chosen_problems)) + " problems")
    chosen = [s for s in shifts if is_chosen(options, s.date, s.person)]
    for shift in chosen:
        count_shift(shift, options.round, options.paid_break)
    if options.command == "hours":
        return hours(options, chosen)
    return pay(options, chosen, staff_lines)


def main() -> int:
    try:
        return execute(parse_arguments(sys.argv[1:]))
    except UsageError:
        sys.stderr.write("usage: timeclock.py check|merge|hours|pay PATH... [options]\n")
        return 2
    except Failure as failure:
        print(failure.message)
        return 1


sys.exit(main())
