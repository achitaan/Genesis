import os
import sys

DIGITS = "0123456789"
ID_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
ACTIONS = ("in", "out", "break", "back")
MONTH_DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]

SELECTION = ("--from", "--to", "--person", "--max-shift")
COUNTING = ("--skip-problems", "--round", "--paid-break")
ALLOWED = {
    "check": SELECTION,
    "merge": ("--out", "--add", "--drop"),
    "hours": SELECTION + COUNTING + ("--by", "--format", "--out"),
    "pay": SELECTION + COUNTING + ("--staff", "--out", "--overtime-after", "--overtime-rate",
                                   "--holiday", "--holiday-rate", "--night", "--night-extra"),
}


def usage_error(message):
    sys.stderr.write("timeclock: " + message + "\n")
    sys.exit(2)


def all_digits(word):
    if word == "":
        return False
    for c in word:
        if c not in DIGITS:
            return False
    return True


def leap(year):
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def month_length(year, month):
    if month == 2 and leap(year):
        return 29
    return MONTH_DAYS[month - 1]


def parse_date(word):
    """Days since 2000-01-01, or -1 if the word is no date."""
    if len(word) != 10 or word[4] != "-" or word[7] != "-":
        return -1
    if not (all_digits(word[0:4]) and all_digits(word[5:7]) and all_digits(word[8:10])):
        return -1
    year = int(word[0:4])
    month = int(word[5:7])
    day = int(word[8:10])
    if year < 2000 or year > 2099 or month < 1 or month > 12:
        return -1
    if day < 1 or day > month_length(year, month):
        return -1
    total = day - 1
    for y in range(2000, year):
        total += 366 if leap(y) else 365
    for m in range(1, month):
        total += month_length(year, m)
    return total


def format_date(number):
    if number < 0:
        return "1999-12-%02d" % (32 + number)
    year = 2000
    while number >= (366 if leap(year) else 365):
        number -= 366 if leap(year) else 365
        year += 1
    month = 1
    while number >= month_length(year, month):
        number -= month_length(year, month)
        month += 1
    return "%04d-%02d-%02d" % (year, month, number + 1)


def parse_time(word):
    """Minutes after midnight, or -1 if the word is no time."""
    if len(word) != 5 or word[2] != ":":
        return -1
    if not (all_digits(word[0:2]) and all_digits(word[3:5])):
        return -1
    hours = int(word[0:2])
    minutes = int(word[3:5])
    if hours > 23 or minutes > 59:
        return -1
    return hours * 60 + minutes


def format_time(minutes):
    minutes = minutes % 1440
    return "%02d:%02d" % (minutes // 60, minutes % 60)


def duration(minutes):
    return "%d:%02d" % (minutes // 60, minutes % 60)


def money(cents):
    return "%d.%02d" % (cents // 100, cents % 100)


def valid_id(word):
    if word == "":
        return False
    for c in word:
        if c not in ID_CHARS:
            return False
    return True


def split_words(line):
    words = []
    for word in line.replace("\t", " ").split(" "):
        if word != "":
            words.append(word)
    return words


class Event:
    def __init__(self, day, minute, person, action, text):
        self.day = day
        self.minute = minute
        self.person = person
        self.action = action
        self.text = text

    def absolute(self):
        return self.day * 1440 + self.minute


def parse_event(words):
    """The event of four words, or None."""
    if len(words) != 4:
        return None
    day = parse_date(words[0])
    minute = parse_time(words[1])
    if day < 0 or minute < 0 or not valid_id(words[2]) or words[3] not in ACTIONS:
        return None
    return Event(day, minute, words[2], words[3], " ".join(words))


class Options:
    def __init__(self):
        self.command = ""
        self.paths = []
        self.out = ""
        self.staff = ""
        self.adds = []
        self.drops = []
        self.persons = set()
        self.holidays = set()
        self.skip = False
        self.first_day = -1000000
        self.last_day = 1000000
        self.max_shift = 16
        self.round = 1
        self.paid_break = 0
        self.by = "day"
        self.format = "text"
        self.overtime_after = 40
        self.overtime_rate = 150
        self.holiday_rate = 200
        self.night_start = 0
        self.night_end = 0
        self.night = False
        self.night_extra = 25


def whole(word, low, high):
    if not all_digits(word):
        usage_error("not a number: " + word)
    stripped = word.lstrip("0")
    if len(stripped) > 9:
        usage_error("number too large")
    value = 0
    if stripped != "":
        value = int(stripped)
    if value < low or value > high:
        usage_error("number out of range: " + word)
    return value


def date_value(word):
    day = parse_date(word)
    if day < 0:
        usage_error("not a date: " + word)
    return day


def event_value(word):
    event = parse_event(split_words(word))
    if event is None:
        usage_error("not an event: " + word)
    return event


def set_option(options, name, value):
    if name == "--out":
        if value == "":
            usage_error("empty --out")
        options.out = value
    elif name == "--staff":
        options.staff = value
    elif name == "--from":
        options.first_day = date_value(value)
    elif name == "--to":
        options.last_day = date_value(value)
    elif name == "--max-shift":
        options.max_shift = whole(value, 1, 48)
    elif name == "--round":
        if value not in ("1", "5", "6", "10", "15", "30"):
            usage_error("wrong --round")
        options.round = int(value)
    elif name == "--paid-break":
        options.paid_break = whole(value, 0, 480)
    elif name == "--by":
        if value != "day" and value != "week":
            usage_error("wrong --by")
        options.by = value
    elif name == "--format":
        if value != "text" and value != "csv":
            usage_error("wrong --format")
        options.format = value
    elif name == "--overtime-after":
        options.overtime_after = whole(value, 0, 168)
    elif name == "--overtime-rate":
        options.overtime_rate = whole(value, 100, 500)
    elif name == "--holiday-rate":
        options.holiday_rate = whole(value, 100, 500)
    elif name == "--night":
        if len(value) != 11 or value[5] != "-":
            usage_error("wrong --night")
        start = parse_time(value[0:5])
        end = parse_time(value[6:11])
        if start < 0 or end < 0 or start == end:
            usage_error("wrong --night")
        options.night = True
        options.night_start = start
        options.night_end = end
    elif name == "--night-extra":
        options.night_extra = whole(value, 0, 500)


def parse_command_line(words):
    options = Options()
    if len(words) == 0 or words[0] not in ALLOWED:
        usage_error("expected check, merge, hours or pay")
    options.command = words[0]
    single = {}
    i = 1
    while i < len(words):
        word = words[i]
        i += 1
        if not word.startswith("-"):
            options.paths.append(word)
            continue
        if word not in ALLOWED[options.command]:
            usage_error("unknown option " + word)
        if word == "--skip-problems":
            options.skip = True
            continue
        if i >= len(words) or words[i].startswith("-"):
            usage_error("missing value for " + word)
        value = words[i]
        i += 1
        if word == "--add":
            options.adds.append(event_value(value))
        elif word == "--drop":
            options.drops.append(event_value(value))
        elif word == "--person":
            if not valid_id(value):
                usage_error("wrong ID")
            options.persons.add(value)
        elif word == "--holiday":
            options.holidays.add(date_value(value))
        else:
            single[word] = value
    for name in single:
        set_option(options, name, single[name])
    if len(options.paths) == 0:
        usage_error("no PATH")
    if options.command == "merge" and "--out" not in single:
        usage_error("--out is missing")
    if options.command == "pay" and ("--out" not in single or "--staff" not in single):
        usage_error("--out or --staff is missing")
    if options.first_day > options.last_day:
        usage_error("--from is later than --to")
    return options


def check_out(options):
    out = options.out
    if out == "":
        return
    if options.command == "pay":
        if os.path.exists(out) and not os.path.isdir(out):
            usage_error("--out is a file")
    elif os.path.isdir(out) or out.endswith("/"):
        usage_error("--out is a folder")
    parent = os.path.dirname(out.rstrip("/"))
    while parent != "" and parent != "/":
        if os.path.exists(parent):
            if not os.path.isdir(parent):
                usage_error("--out is below a file")
            break
        parent = os.path.dirname(parent)


def read_text(path):
    text = ""
    try:
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8", "surrogateescape")
    except OSError:
        usage_error("cannot read " + path)
    return text


def read_sources(paths):
    """Pairs of a name and its text, for all clock files in reading order."""
    sources = []
    for path in paths:
        if os.path.isdir(path):
            folder = path.rstrip("/")
            names = []
            try:
                names = os.listdir(path)
            except OSError:
                usage_error("cannot read " + path)
            for name in sorted(names):
                full = folder + "/" + name
                if name.endswith(".log") and not os.path.isdir(full):
                    sources.append((full, read_text(full)))
        elif os.path.exists(path):
            sources.append((path, read_text(path)))
        else:
            usage_error("no such file: " + path)
    return sources


def content_lines(text):
    """Numbered lines that are neither blank nor comments."""
    found = []
    number = 0
    for line in text.split("\n"):
        number += 1
        stripped = line.strip(" \t")
        if stripped != "" and not stripped.startswith("#"):
            found.append((number, stripped))
    return found


def bad_line(name, number):
    print("bad line " + name + ":" + str(number))
    sys.exit(1)


def event_key(event):
    return event.absolute()


def put_together(events):
    seen = set()
    kept = []
    for event in events:
        if event.text not in seen:
            seen.add(event.text)
            kept.append(event)
    return sorted(kept, key=event_key)


def read_events(sources):
    events = []
    for source in sources:
        for pair in content_lines(source[1]):
            event = parse_event(split_words(pair[1]))
            if event is None:
                bad_line(source[0], pair[0])
            events.append(event)
    return events


class Shift:
    def __init__(self, person, day, start):
        self.person = person
        self.day = day
        self.start = start  # absolute minutes, as clocked
        self.end = 0
        self.breaks = []    # pairs of absolute minutes
        self.on_break = False
        self.break_start = 0


class Problem:
    def __init__(self, time, person, text):
        self.time = time
        self.person = person
        self.text = text


def follow(events, max_shift):
    """The closed shifts and the problems of all persons."""
    shifts = []
    problems = []
    open_shifts = {}
    for event in events:
        person = event.person
        time = event.absolute()
        shift = open_shifts.get(person)
        action = event.action
        if action == "in":
            if shift is not None:
                problems.append(Problem(shift.start, person, "shift not closed"))
            open_shifts[person] = Shift(person, event.day, time)
        elif shift is None:
            problems.append(Problem(time, person, action + " without shift"))
        elif action == "out":
            if shift.on_break:
                shift.breaks.append((shift.break_start, time))
                shift.on_break = False
            shift.end = time
            if time - shift.start > max_shift * 60:
                problems.append(Problem(shift.start, person,
                                        "shift longer than " + str(max_shift) + " hours"))
            shifts.append(shift)
            del open_shifts[person]
        elif action == "break":
            if shift.on_break:
                problems.append(Problem(time, person, "break not possible"))
            else:
                shift.on_break = True
                shift.break_start = time
        elif shift.on_break:
            shift.breaks.append((shift.break_start, time))
            shift.on_break = False
        else:
            problems.append(Problem(time, person, "back not possible"))
    for person in open_shifts:
        problems.append(Problem(open_shifts[person].start, person, "shift not closed"))
    return shifts, problems


def chosen(options, day, person):
    if day < options.first_day or day > options.last_day:
        return False
    return len(options.persons) == 0 or person in options.persons


def check_command(problems):
    ordered = sorted(problems, key=lambda p: (p.time, p.person, p.text))
    for problem in ordered:
        print(format_date(problem.time // 1440) + " " + format_time(problem.time)
              + " " + problem.person + ": " + problem.text)
    print(str(len(problems)) + " problems")
    if len(problems) > 0:
        sys.exit(1)


def write_lines(path, lines):
    try:
        folder = os.path.dirname(path)
        if folder != "":
            os.makedirs(folder, exist_ok=True)
        with open(path, "wb") as handle:
            text = "".join([line + "\n" for line in lines])
            handle.write(text.encode("utf-8", "surrogateescape"))
    except OSError:
        usage_error("cannot write " + path)


def merge_command(options, events):
    for event in options.adds:
        events.append(event)
    merged = put_together(events)
    present = set([event.text for event in merged])
    for event in options.drops:
        if event.text not in present:
            print("no event " + event.text)
            sys.exit(1)
        present.remove(event.text)
    lines = [event.text for event in merged if event.text in present]
    write_lines(options.out, lines)
    print(str(len(lines)) + " events")


class Counted:
    """A shift with its rounded times and what they add up to."""

    def __init__(self, shift, options):
        self.person = shift.person
        self.day = shift.day
        self.start = rounded(shift.start, options.round)
        self.end = rounded(shift.end, options.round)
        self.breaks = []
        self.break_time = 0
        for pair in shift.breaks:
            first = rounded(pair[0], options.round)
            second = rounded(pair[1], options.round)
            self.breaks.append((first, second))
            self.break_time += second - first
        self.worked = (self.end - self.start - self.break_time
                       + min(self.break_time, options.paid_break))


def rounded(time, step):
    midnight = time - time % 1440
    return midnight + (2 * (time % 1440) + step) // (2 * step) * step


def monday(day):
    return day - (day + 5) % 7


def hours_command(options, shifts):
    totals = {}
    for shift in shifts:
        key = shift.day
        if options.by == "week":
            key = monday(shift.day)
        if shift.person not in totals:
            totals[shift.person] = {}
        days = totals[shift.person]
        days[key] = days.get(key, 0) + shift.worked
    lines = []
    if options.format == "csv":
        lines.append("person," + options.by + ",minutes")
    for person in sorted(totals):
        days = totals[person]
        total = 0
        if options.format == "text":
            lines.append(person)
        for key in sorted(days):
            total += days[key]
            if options.format == "text":
                lines.append("  " + format_date(key) + " " + duration(days[key]))
            else:
                lines.append(person + "," + format_date(key) + "," + str(days[key]))
        if options.format == "text":
            lines.append("  total " + duration(total))
    if options.out != "":
        write_lines(options.out, lines)
    else:
        for line in lines:
            print(line)


class Member:
    def __init__(self, rate, name):
        self.rate = rate  # cents per hour
        self.name = name


def parse_rate(word):
    """Cents, or -1 if the word is no rate."""
    parts = word.split(".")
    if len(parts) > 2 or not all_digits(parts[0]) or len(parts[0]) > 12:
        return -1
    cents = int(parts[0]) * 100
    if len(parts) == 2:
        if not all_digits(parts[1]) or len(parts[1]) > 2:
            return -1
        fraction = parts[1]
        if len(fraction) == 1:
            fraction += "0"
        cents += int(fraction)
    return cents


def read_staff(name, text):
    staff = {}
    for pair in content_lines(text):
        parts = [part.strip(" \t") for part in pair[1].split(";")]
        if len(parts) != 3:
            bad_line(name, pair[0])
        person = parts[0]
        rate = parse_rate(parts[1])
        if not valid_id(person) or person in staff or rate < 0:
            bad_line(name, pair[0])
        if parts[2] == "" or "," in parts[2]:
            bad_line(name, pair[0])
        staff[person] = Member(rate, parts[2])
    return staff


def night_between(options, start, end):
    """The night minutes from start to end."""
    if not options.night:
        return 0
    total = 0
    length = (options.night_end - options.night_start) % 1440
    for day in range(start // 1440 - 1, end // 1440 + 1):
        first = day * 1440 + options.night_start
        overlap = min(end, first + length) - max(start, first)
        if overlap > 0:
            total += overlap
    return total


def amount(minutes, rate, percent):
    return (2 * minutes * rate * percent + 6000) // 12000


def pay_person(options, person, member, shifts):
    """Writes the payslip and returns the four sums and the gross pay."""
    lines = [member.name + " (" + person + ")", "rate " + money(member.rate), ""]
    holiday = 0
    night = 0
    weeks = {}
    for shift in shifts:
        lines.append(format_date(shift.day) + " " + format_time(shift.start) + "-"
                     + format_time(shift.end) + " break " + duration(shift.break_time)
                     + " worked " + duration(shift.worked))
        if shift.day in options.holidays:
            holiday += shift.worked
        else:
            week = monday(shift.day)
            weeks[week] = weeks.get(week, 0) + shift.worked
        night += night_between(options, shift.start, shift.end)
        for pair in shift.breaks:
            night -= night_between(options, pair[0], pair[1])
    lines.append("")
    regular = 0
    overtime = 0
    limit = options.overtime_after * 60
    for week in weeks:
        regular += min(weeks[week], limit)
        overtime += max(weeks[week] - limit, 0)
    gross = 0
    sums = [("regular", regular, 100), ("overtime", overtime, options.overtime_rate),
            ("holiday", holiday, options.holiday_rate), ("night", night, options.night_extra)]
    for entry in sums:
        minutes = entry[1]
        cents = amount(minutes, member.rate, entry[2])
        gross += cents
        if minutes != 0:
            lines.append(entry[0] + " " + duration(minutes) + " at " + str(entry[2])
                         + "% " + money(cents))
    lines.append("gross " + money(gross))
    write_lines(options.out.rstrip("/") + "/" + person + ".txt", lines)
    row = ",".join([person, member.name, str(regular), str(overtime), str(holiday),
                    str(night), money(gross)])
    return row, gross


def pay_command(options, shifts, staff_text):
    staff = read_staff(options.staff, staff_text)
    by_person = {}
    for shift in shifts:
        if shift.person not in by_person:
            by_person[shift.person] = []
        by_person[shift.person].append(shift)
    persons = sorted(by_person)
    for person in persons:
        if person not in staff:
            print("not in staff file: " + person)
            sys.exit(1)
    summary = ["person,name,regular,overtime,holiday,night,gross"]
    printed = []
    total = 0
    for person in persons:
        ordered = sorted(by_person[person], key=lambda s: s.start)
        row, gross = pay_person(options, person, staff[person], ordered)
        summary.append(row)
        printed.append(person + " " + money(gross))
        total += gross
    write_lines(options.out.rstrip("/") + "/summary.csv", summary)
    for line in printed:
        print(line)
    print("total " + money(total))


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    options = parse_command_line(sys.argv[1:])
    sources = read_sources(options.paths)
    staff_text = ""
    if options.command == "pay":
        staff_text = read_text(options.staff)
    check_out(options)
    events = read_events(sources)
    if options.command == "merge":
        merge_command(options, events)
        return
    all_shifts, all_problems = follow(put_together(events), options.max_shift)
    shifts = [s for s in all_shifts if chosen(options, s.day, s.person)]
    problems = [p for p in all_problems if chosen(options, p.time // 1440, p.person)]
    if options.command == "check":
        check_command(problems)
        return
    if len(problems) > 0 and not options.skip:
        print(str(len(problems)) + " problems")
        sys.exit(1)
    counted = [Counted(shift, options) for shift in shifts]
    if options.command == "hours":
        hours_command(options, counted)
    else:
        pay_command(options, counted, staff_text)


main()
