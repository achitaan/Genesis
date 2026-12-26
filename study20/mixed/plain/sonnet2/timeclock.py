#!/usr/bin/env python3
"""timeclock - from time clock files to payslips (see timeclock.txt)."""
import datetime
import os
import re
import sys

ID = r"[A-Za-z0-9_]+"
ACTIONS = ("in", "out", "break", "back")
DAY = 1440


class Usage(Exception):
    """Wrong command line or missing file: exit status 2."""


class Refusal(Exception):
    """Wrong contents: one line on stdout and exit status 1."""


# ----- values on the command line -----

def parse_date(text):
    match = re.fullmatch(r"([0-9]{4})-([0-9]{2})-([0-9]{2})", text)
    if not match:
        raise ValueError(text)
    date = datetime.date(*map(int, match.groups()))
    if not 2000 <= date.year <= 2099:
        raise ValueError(text)
    return date


def parse_time(text):
    match = re.fullmatch(r"([0-9]{2}):([0-9]{2})", text)
    if not match or int(match[1]) > 23 or int(match[2]) > 59:
        raise ValueError(text)
    return int(match[1]) * 60 + int(match[2])


def parse_id(text):
    if not re.fullmatch(ID, text):
        raise ValueError(text)
    return text


def number(low, high):
    def parse(text):
        if not re.fullmatch(r"[0-9]+", text):
            raise ValueError(text)
        digits = text.lstrip("0") or "0"
        if len(digits) > 9 or not low <= int(digits) <= high:
            raise ValueError(text)
        return int(digits)
    return parse


def one_of(*choices):
    def parse(text):
        if text not in choices:
            raise ValueError(text)
        return text
    return parse


def parse_night(text):
    first, dash, second = text.partition("-")
    start, end = parse_time(first), parse_time(second)
    if not dash or start == end:
        raise ValueError(text)
    return start, end


def parse_event(text):
    """An event is (date, minute of the day, ID, action)."""
    words = [w for w in re.split(r"[ \t]+", text) if w]
    if len(words) != 4 or words[3] not in ACTIONS:
        raise ValueError(text)
    return (parse_date(words[0]), parse_time(words[1]), parse_id(words[2]),
            words[3])


def parse_path(text):
    if not text:
        raise ValueError(text)
    return text


SELECTION = {"--from": parse_date, "--to": parse_date, "--person": parse_id,
             "--max-shift": number(1, 48)}
COUNTING = {"--skip-problems": None,
            "--round": one_of("1", "5", "6", "10", "15", "30"),
            "--paid-break": number(0, 480)}
OPTIONS = {
    "check": SELECTION,
    "merge": {"--out": parse_path, "--add": parse_event,
              "--drop": parse_event},
    "hours": {**SELECTION, **COUNTING, "--by": one_of("day", "week"),
              "--format": one_of("text", "csv"), "--out": parse_path},
    "pay": {**SELECTION, **COUNTING, "--staff": parse_path,
            "--out": parse_path, "--overtime-after": number(0, 168),
            "--overtime-rate": number(100, 500), "--holiday": parse_date,
            "--holiday-rate": number(100, 500), "--night": parse_night,
            "--night-extra": number(0, 500)},
}
COLLECTED = ("--add", "--drop", "--person", "--holiday")
REQUIRED = {"merge": ("--out",), "pay": ("--staff", "--out")}


def parse_args(argv):
    if not argv or argv[0] not in OPTIONS:
        raise Usage("missing or unknown command")
    command = argv[0]
    allowed = OPTIONS[command]
    raw, paths = {}, []
    rest = iter(argv[1:])
    for arg in rest:
        if not arg.startswith("-"):
            paths.append(arg)
        elif arg not in allowed:
            raise Usage("unknown option " + arg)
        elif allowed[arg] is None:
            raw[arg] = [True]
        else:
            value = next(rest, None)
            if value is None or value.startswith("-"):
                raise Usage("missing value for " + arg)
            raw.setdefault(arg, []).append(value)
    options = {"--max-shift": 16, "--round": "1", "--paid-break": 0,
               "--overtime-after": 40, "--overtime-rate": 150,
               "--holiday-rate": 200, "--night-extra": 25, "--by": "day",
               "--format": "text", "--add": [], "--drop": [],
               "--person": [], "--holiday": []}
    for name, values in raw.items():
        parse = allowed[name]
        try:
            if parse is None:
                options[name] = True
            elif name in COLLECTED:
                options[name] = [parse(v) for v in values]
            else:
                options[name] = parse(values[-1])
        except ValueError:
            raise Usage("wrong value for " + name)
    if not paths:
        raise Usage("no PATH")
    for name in REQUIRED.get(command, ()):
        if name not in options:
            raise Usage("missing " + name)
    if ("--from" in options and "--to" in options
            and options["--from"] > options["--to"]):
        raise Usage("--from is later than --to")
    return command, paths, options


def check_out(path, is_folder):
    """Refuse an --out that cannot be what it is meant to be."""
    if is_folder:
        if os.path.exists(path) and not os.path.isdir(path):
            raise Usage(path + " is a file")
    elif os.path.isdir(path) or path.endswith("/"):
        raise Usage(path + " is a folder")
    parent = os.path.dirname(path.rstrip("/"))
    while parent and parent != os.path.dirname(parent):
        if os.path.exists(parent) and not os.path.isdir(parent):
            raise Usage(parent + " is a file")
        parent = os.path.dirname(parent)


# ----- files -----

def read_lines(path):
    try:
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8", "surrogateescape")
    except OSError as error:
        raise Usage(str(error))
    return text.split("\n")


def clock_files(paths):
    """(name, lines) of every clock file, in reading order."""
    files = []
    for path in paths:
        if os.path.isdir(path):
            try:
                names = sorted(os.listdir(path), key=os.fsencode)
            except OSError as error:
                raise Usage(str(error))
            for name in names:
                full = os.path.join(path, name)
                if name.endswith(".log") and os.path.isfile(full):
                    shown = path.rstrip("/") + "/" + name
                    files.append((shown, read_lines(full)))
        elif os.path.exists(path):
            files.append((path, read_lines(path)))
        else:
            raise Usage("no such file: " + path)
    return files


def content_lines(name, lines, parse):
    """Parse each line that is not blank or a comment."""
    for count, line in enumerate(lines, 1):
        line = line.strip(" \t\r")
        if line and not line.startswith("#"):
            try:
                yield parse(line)
            except ValueError:
                raise Refusal("bad line %s:%d" % (name, count))


def write_file(path, text):
    try:
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(text.encode("utf-8", "surrogateescape"))
    except OSError as error:
        raise Usage(str(error))


def emit(text):
    sys.stdout.buffer.write(text.encode("utf-8", "surrogateescape"))


def lines_to_text(lines):
    return "".join(line + "\n" for line in lines)


# ----- events, shifts and problems -----

def ordered(events):
    """Drop repeated events and order by date and time, else as read."""
    return sorted(dict.fromkeys(events), key=lambda e: (e[0], e[1]))


def hhmm(minutes):
    return "%02d:%02d" % divmod(minutes % DAY, 60)


def duration(minutes):
    return "%d:%02d" % divmod(minutes, 60)


def event_text(event):
    return "%s %s %s %s" % (event[0].isoformat(), hhmm(event[1]), event[2],
                            event[3])


def stamp(date, minute):
    """Minutes on one continuous scale."""
    return date.toordinal() * DAY + minute


class Shift:
    def __init__(self, person, start):
        self.person = person
        self.day = datetime.date.fromordinal(start // DAY)
        self.start = start
        self.end = None
        self.breaks = []      # [begin, end]
        self.pause = None     # begin of the running break


def follow(events, max_hours):
    """Return the closed shifts and the problems (time, ID, text)."""
    shifts, problems, open_shifts = [], [], {}
    for date, minute, person, action in events:
        now = stamp(date, minute)
        shift = open_shifts.get(person)
        if action == "in":
            if shift:
                problems.append((shift.start, person, "shift not closed"))
            open_shifts[person] = Shift(person, now)
        elif not shift:
            problems.append((now, person, action + " without shift"))
        elif action == "out":
            if shift.pause is not None:
                shift.breaks.append((shift.pause, now))
            shift.end = now
            if now - shift.start > max_hours * 60:
                problems.append((shift.start, person,
                                 "shift longer than %d hours" % max_hours))
            shifts.append(shift)
            del open_shifts[person]
        elif action == "break":
            if shift.pause is None:
                shift.pause = now
            else:
                problems.append((now, person, "break not possible"))
        elif shift.pause is None:
            problems.append((now, person, "back not possible"))
        else:
            shift.breaks.append((shift.pause, now))
            shift.pause = None
    problems += [(s.start, p, "shift not closed")
                 for p, s in open_shifts.items()]
    return shifts, sorted(problems)


def select(shifts, problems, options):
    first = options.get("--from", datetime.date.min)
    last = options.get("--to", datetime.date.max)
    persons = set(options["--person"])

    def chosen(day, person):
        return first <= day <= last and (not persons or person in persons)

    return ([s for s in shifts if chosen(s.day, s.person)],
            [p for p in problems
             if chosen(datetime.date.fromordinal(p[0] // DAY), p[1])])


def count_shift(shift, unit, paid_break):
    """Round the times of a shift and work out its break and worked time."""
    def rounded(time):
        return (2 * time + unit) // (2 * unit) * unit

    shift.start, shift.end = rounded(shift.start), rounded(shift.end)
    shift.breaks = [(rounded(a), rounded(b)) for a, b in shift.breaks]
    shift.pause_time = sum(b - a for a, b in shift.breaks)
    shift.worked = (shift.end - shift.start - shift.pause_time
                    + min(shift.pause_time, paid_break))


def week_of(day):
    return day - datetime.timedelta(days=day.weekday())


# ----- commands -----

def merge(files, options):
    events = []
    for name, lines in files:
        events += content_lines(name, lines, parse_event)
    events = dict.fromkeys(ordered(events + options["--add"]))
    for event in options["--drop"]:
        if event not in events:
            raise Refusal("no event " + event_text(event))
        del events[event]
    write_file(options["--out"],
               lines_to_text(event_text(e) for e in events))
    emit("%d events\n" % len(events))
    return 0


def check(problems):
    lines = []
    for time, person, problem in problems:
        date = datetime.date.fromordinal(time // DAY)
        lines.append("%s %s %s: %s" % (date.isoformat(), hhmm(time), person,
                                       problem))
    lines.append("%d problems" % len(problems))
    emit(lines_to_text(lines))
    return 1 if problems else 0


def hours(shifts, options):
    weekly = options["--by"] == "week"
    sums = {}
    for shift in shifts:
        key = week_of(shift.day) if weekly else shift.day
        person = sums.setdefault(shift.person, {})
        person[key] = person.get(key, 0) + shift.worked
    lines = []
    if options["--format"] == "csv":
        lines.append("person,%s,minutes" % options["--by"])
        for person in sorted(sums):
            lines += ["%s,%s,%d" % (person, key.isoformat(), minutes)
                      for key, minutes in sorted(sums[person].items())]
    else:
        for person in sorted(sums):
            lines.append(person)
            lines += ["  %s %s" % (key.isoformat(), duration(minutes))
                      for key, minutes in sorted(sums[person].items())]
            lines.append("  total " + duration(sum(sums[person].values())))
    if "--out" in options:
        write_file(options["--out"], lines_to_text(lines))
    else:
        emit(lines_to_text(lines))
    return 0


def read_staff(name, lines):
    """ID -> (rate in cents, name)."""
    staff = {}

    def parse(line):
        parts = [part.strip(" \t\r") for part in line.split(";")]
        if len(parts) != 3:
            raise ValueError(line)
        person, rate, full_name = parts
        match = re.fullmatch(r"([0-9]+)(?:\.([0-9]{1,2}))?", rate)
        if (not match or parse_id(person) in staff or not full_name
                or "," in full_name):
            raise ValueError(line)
        cents = int(match[1]) * 100 + int((match[2] or "").ljust(2, "0"))
        staff[person] = (cents, full_name)

    for _ in content_lines(name, lines, parse):
        pass
    return staff


def money(cents):
    return "%d.%02d" % divmod(cents, 100)


def night_minutes(shift, window):
    if not window:
        return 0
    start, end = window
    length = (end - start) % DAY
    worked, begin = [], shift.start
    for a, b in shift.breaks:
        worked.append((begin, a))
        begin = b
    worked.append((begin, shift.end))
    total = 0
    for a, b in worked:
        for day in range(a // DAY - 1, b // DAY + 1):
            low = day * DAY + start
            total += max(0, min(b, low + length) - max(a, low))
    return total


def payslip(person, rate, name, shifts, options):
    """Return (slip text, the four sums of minutes, gross pay in cents)."""
    holidays = set(options["--holiday"])
    holiday, night, weeks = 0, 0, {}
    lines = ["%s (%s)" % (name, person), "rate " + money(rate), ""]
    for shift in sorted(shifts, key=lambda s: s.start):
        lines.append("%s %s-%s break %s worked %s"
                     % (shift.day.isoformat(), hhmm(shift.start),
                        hhmm(shift.end), duration(shift.pause_time),
                        duration(shift.worked)))
        night += night_minutes(shift, options.get("--night"))
        if shift.day in holidays:
            holiday += shift.worked
        else:
            week = week_of(shift.day)
            weeks[week] = weeks.get(week, 0) + shift.worked
    limit = options["--overtime-after"] * 60
    overtime = sum(max(0, worked - limit) for worked in weeks.values())
    regular = sum(weeks.values()) - overtime
    lines.append("")
    gross = 0
    for label, minutes, percent in (
            ("regular", regular, 100),
            ("overtime", overtime, options["--overtime-rate"]),
            ("holiday", holiday, options["--holiday-rate"]),
            ("night", night, options["--night-extra"])):
        # minutes / 60 * rate * percent / 100, halves up
        amount = (2 * minutes * rate * percent + 6000) // 12000
        gross += amount
        if minutes:
            lines.append("%s %s at %d%% %s"
                         % (label, duration(minutes), percent, money(amount)))
    lines.append("gross " + money(gross))
    return lines_to_text(lines), (regular, overtime, holiday, night), gross


def pay(shifts, staff_name, staff_lines, options):
    staff = read_staff(staff_name, staff_lines)
    by_person = {}
    for shift in shifts:
        by_person.setdefault(shift.person, []).append(shift)
    for person in sorted(by_person):
        if person not in staff:
            raise Refusal("not in staff file: " + person)
    folder = options["--out"]
    summary = ["person,name,regular,overtime,holiday,night,gross"]
    report, total = [], 0
    for person in sorted(by_person):
        rate, name = staff[person]
        slip, sums, gross = payslip(person, rate, name, by_person[person],
                                    options)
        write_file(os.path.join(folder, person + ".txt"), slip)
        summary.append("%s,%s,%d,%d,%d,%d,%s"
                       % ((person, name) + sums + (money(gross),)))
        report.append("%s %s" % (person, money(gross)))
        total += gross
    write_file(os.path.join(folder, "summary.csv"), lines_to_text(summary))
    report.append("total " + money(total))
    emit(lines_to_text(report))
    return 0


def run(argv):
    command, paths, options = parse_args(argv)
    if "--out" in options:
        check_out(options["--out"], is_folder=command == "pay")
    files = clock_files(paths)
    staff_lines = read_lines(options["--staff"]) if command == "pay" else None
    if command == "merge":
        return merge(files, options)
    events = []
    for name, lines in files:
        events += content_lines(name, lines, parse_event)
    shifts, problems = select(
        *follow(ordered(events), options["--max-shift"]), options)
    if command == "check":
        return check(problems)
    if problems and "--skip-problems" not in options:
        emit("%d problems\n" % len(problems))
        return 1
    for shift in shifts:
        count_shift(shift, int(options["--round"]), options["--paid-break"])
    if command == "hours":
        return hours(shifts, options)
    return pay(shifts, options["--staff"], staff_lines, options)


def main():
    try:
        return run(sys.argv[1:])
    except Usage as error:
        print("timeclock: %s" % error, file=sys.stderr)
        return 2
    except Refusal as refusal:
        emit("%s\n" % refusal)
        return 1


if __name__ == "__main__":
    sys.exit(main())
