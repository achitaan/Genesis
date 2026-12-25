"""Check, merge and add up time clock files, and write payslips."""

import datetime
import os
import re
import sys
from collections import defaultdict

DAY = 1440  # minutes
ACTIONS = ("in", "out", "break", "back")


class UsageError(Exception):
    """Wrong command line or unusable file: exit status 2, nothing on stdout."""


class Stop(Exception):
    """An error in the contents: its text is the only output, exit status 1."""


# ---- values ----
# A day is the ordinal of a date, a moment is day * DAY + the minutes after midnight.

def parse_date(text):
    match = re.fullmatch("(20[0-9]{2})-([0-9]{2})-([0-9]{2})", text)
    if not match:
        raise ValueError(text)
    return datetime.date(*map(int, match.groups())).toordinal()


def parse_time(text):
    match = re.fullmatch("([01][0-9]|2[0-3]):([0-5][0-9])", text)
    if not match:
        raise ValueError(text)
    return int(match[1]) * 60 + int(match[2])


def parse_id(text):
    if not re.fullmatch("[A-Za-z0-9_]+", text):
        raise ValueError(text)
    return text


def date_text(day):
    return datetime.date.fromordinal(day).isoformat()


def time_text(moment):
    return "%02d:%02d" % (moment % DAY // 60, moment % 60)


def moment_text(moment):
    return date_text(moment // DAY) + " " + time_text(moment)


def duration_text(minutes):
    return "%d:%02d" % (minutes // 60, minutes % 60)


def money_text(cents):
    return "%d.%02d" % (cents // 100, cents % 100)


def round_half_up(numerator, denominator):
    return (2 * numerator + denominator) // (2 * denominator)


def parse_event(text):
    """An event as a tuple (moment, ID, action)."""
    words = re.findall("[^ \t]+", text)
    if len(words) != 4 or words[3] not in ACTIONS:
        raise ValueError(text)
    return (parse_date(words[0]) * DAY + parse_time(words[1]), parse_id(words[2]), words[3])


def event_text(event):
    return "%s %s %s" % (moment_text(event[0]), event[1], event[2])


# ---- command line ----

def number(low, high):
    def parse(text):
        if not re.fullmatch("[0-9]+", text) or not low <= int(text) <= high:
            raise ValueError(text)
        return int(text)
    return parse


def choice(*words):
    def parse(text):
        if text not in words:
            raise ValueError(text)
        return text
    return parse


def parse_night(text):
    start, end = map(parse_time, text.split("-"))
    if start == end:
        raise ValueError(text)
    return start, end


def parse_file(text):
    if not text:
        raise ValueError("empty file name")
    return text


SELECTION = {"--from": (parse_date, None), "--to": (parse_date, None), "--person": (parse_id, []),
             "--max-shift": (number(1, 48), 16)}
COUNTING = {"--skip-problems": (None, False),
            "--round": (lambda text: int(choice("1", "5", "6", "10", "15", "30")(text)), 1),
            "--paid-break": (number(0, 480), 0)}
OUT = {"--out": (parse_file, None)}
# For each command its options: name -> (parser of the value, default). A default that is a list
# means that all values are collected; an option without a parser has no value.
OPTIONS = {
    "check": SELECTION,
    "merge": OUT | {"--add": (parse_event, []), "--drop": (parse_event, [])},
    "hours": SELECTION | COUNTING | OUT | {"--by": (choice("day", "week"), "day"),
                                           "--format": (choice("text", "csv"), "text")},
    "pay": SELECTION | COUNTING | OUT | {
        "--staff": (parse_file, None), "--overtime-after": (number(0, 168), 40),
        "--overtime-rate": (number(100, 500), 150), "--holiday": (parse_date, []),
        "--holiday-rate": (number(100, 500), 200), "--night": (parse_night, None),
        "--night-extra": (number(0, 500), 25)},
}
REQUIRED = {"check": [], "merge": ["--out"], "hours": [], "pay": ["--staff", "--out"]}


def parse_arguments(args):
    """Return (command, paths, options), all checked."""
    if not args or args[0] not in OPTIONS:
        raise UsageError("the first argument must be check, merge, hours or pay")
    command = args[0]
    known = OPTIONS[command]
    options = {name: list(default) if isinstance(default, list) else default
               for name, (_, default) in known.items()}
    paths = []
    rest = iter(args[1:])
    for arg in rest:
        if not arg.startswith("-"):
            paths.append(arg)
            continue
        if arg not in known:
            raise UsageError("unknown option " + arg)
        parser = known[arg][0]
        if parser is None:
            options[arg] = True
            continue
        text = next(rest, "-")
        if text.startswith("-"):
            raise UsageError("no value for " + arg)
        try:
            value = parser(text)
        except ValueError:
            raise UsageError("wrong value for %s: %s" % (arg, text)) from None
        if isinstance(options[arg], list):
            options[arg].append(value)
        else:
            options[arg] = value
    if not paths:
        raise UsageError("no PATH")
    for name in REQUIRED[command]:
        if options[name] is None:
            raise UsageError(name + " is missing")
    if None not in (options.get("--from"), options.get("--to")):
        if options["--from"] > options["--to"]:
            raise UsageError("--from is later than --to")
    for path in paths:
        if not os.path.exists(path):
            raise UsageError("no such file or folder: " + path)
    if command == "pay" and (not os.path.exists(options["--staff"])
                             or os.path.isdir(options["--staff"])):
        raise UsageError("no such file: " + options["--staff"])
    if options.get("--out") is not None:
        check_out(options["--out"], command == "pay")
    return command, paths, options


def check_out(out, is_folder):
    if is_folder:
        out = out.rstrip("/") or "/"
        wrong = os.path.exists(out) and not os.path.isdir(out)
    else:
        wrong = os.path.isdir(out) or out.endswith("/")
    if wrong:
        raise UsageError("cannot write " + out)
    parent = os.path.dirname(out)
    while parent and not os.path.isdir(parent):
        if os.path.exists(parent):
            raise UsageError("cannot write below the file " + parent)
        parent = os.path.dirname(parent.rstrip("/"))


# ---- files ----

def read_lines(name):
    """The lines of a file that are not blank or comments, as pairs (number, text)."""
    with open(name, encoding="utf-8", errors="surrogateescape", newline="") as file:
        lines = file.read().replace("\r\n", "\n").split("\n")
    stripped = ((index, line.strip(" \t")) for index, line in enumerate(lines, 1))
    return [(index, line) for index, line in stripped if line and not line.startswith("#")]


def clock_files(paths):
    """The names of all clock files in reading order."""
    for path in paths:
        if os.path.isdir(path):
            folder = path.rstrip("/") + "/"
            for name in sorted(os.listdir(path), key=os.fsencode):
                if name.endswith(".log") and os.path.isfile(folder + name):
                    yield folder + name
        else:
            yield path


def read_events(paths, added=()):
    """All events in order of time, each only once."""
    contents = [(name, read_lines(name)) for name in clock_files(paths)]
    events = {}  # a dict as an ordered set
    for name, lines in contents:
        for index, line in lines:
            try:
                events[parse_event(line)] = True
            except ValueError:
                raise Stop("bad line %s:%d" % (name, index)) from None
    events.update(dict.fromkeys(added, True))
    return sorted(events, key=lambda event: event[0])


def read_staff(name):
    """The staff as a dict ID -> (cents per hour, name)."""
    staff = {}
    for index, line in read_lines(name):
        parts = [part.strip(" \t") for part in line.split(";")]
        if (len(parts) != 3 or not re.fullmatch("[A-Za-z0-9_]+", parts[0]) or parts[0] in staff
                or not re.fullmatch(r"[0-9]+(\.[0-9]{1,2})?", parts[1])
                or not parts[2] or "," in parts[2]):
            raise Stop("bad line %s:%d" % (name, index))
        whole, _, fraction = parts[1].partition(".")
        staff[parts[0]] = (int(whole) * 100 + int(fraction.ljust(2, "0")), parts[2])
    return staff


def write_file(name, lines):
    folder = os.path.dirname(name)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(name, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as file:
        file.writelines(line + "\n" for line in lines)


# ---- shifts ----

class Shift:
    def __init__(self, person, start):
        self.person = person
        self.start = start
        self.end = None
        self.day = start // DAY
        self.breaks = []         # pairs [start, end]
        self.on_break = False

    def end_break(self, moment):
        self.breaks[-1][1] = moment
        self.on_break = False

    def count(self, step, paid_break):
        """Round the times to multiples of step minutes and compute break_time and worked."""
        def rounded(moment):
            return round_half_up(moment, step) * step
        self.start = rounded(self.start)
        self.end = rounded(self.end)
        self.breaks = [[rounded(start), rounded(end)] for start, end in self.breaks]
        self.break_time = sum(end - start for start, end in self.breaks)
        self.worked = (self.end - self.start - self.break_time
                       + min(self.break_time, paid_break))

    def night_minutes(self, window):
        """The minutes without breaks that lie in the night window of any day."""
        first, last = window
        length = (last - first) % DAY
        edges = [self.start] + [moment for pause in self.breaks for moment in pause] + [self.end]
        total = 0
        for start, end in zip(edges[::2], edges[1::2]):
            for day in range(start // DAY - 1, end // DAY + 1):
                night = day * DAY + first
                total += max(0, min(end, night + length) - max(start, night))
        return total


def follow(events, max_shift):
    """Return the shifts and the problems, triples (moment, ID, text)."""
    shifts = []
    problems = []
    open_shifts = {}
    for moment, person, action in events:
        shift = open_shifts.get(person)
        if action == "in":
            if shift:
                problems.append((shift.start, person, "shift not closed"))
            open_shifts[person] = Shift(person, moment)
        elif not shift:
            problems.append((moment, person, action + " without shift"))
        elif action == "out":
            if shift.on_break:
                shift.end_break(moment)
            shift.end = moment
            if moment - shift.start > max_shift * 60:
                problems.append((shift.start, person, "shift longer than %d hours" % max_shift))
            shifts.append(shift)
            del open_shifts[person]
        elif shift.on_break == (action == "break"):
            problems.append((moment, person, action + " not possible"))
        elif action == "break":
            shift.breaks.append([moment, None])
            shift.on_break = True
        else:
            shift.end_break(moment)
    for shift in open_shifts.values():
        problems.append((shift.start, shift.person, "shift not closed"))
    return shifts, problems


def select(paths, options):
    """The chosen shifts in order of time, and the chosen problems in the order of check."""
    def chosen(day, person):
        return ((options["--from"] is None or day >= options["--from"])
                and (options["--to"] is None or day <= options["--to"])
                and (not options["--person"] or person in options["--person"]))
    shifts, problems = follow(read_events(paths), options["--max-shift"])
    shifts = [shift for shift in shifts if chosen(shift.day, shift.person)]
    shifts.sort(key=lambda shift: shift.start)
    return shifts, sorted(p for p in problems if chosen(p[0] // DAY, p[1]))


def counted_shifts(paths, options):
    """The chosen shifts by person in ASCII order, with their times counted."""
    shifts, problems = select(paths, options)
    if problems and not options["--skip-problems"]:
        raise Stop("%d problems" % len(problems))
    by_person = defaultdict(list)
    for shift in shifts:
        shift.count(options["--round"], options["--paid-break"])
        by_person[shift.person].append(shift)
    return dict(sorted(by_person.items()))


def monday(day):
    return day - (day - 1) % 7  # ordinal 1 was a Monday


# ---- commands: each returns the lines to print and the exit status ----

def check(paths, options):
    problems = select(paths, options)[1]
    lines = ["%s %s: %s" % (moment_text(moment), person, text)
             for moment, person, text in problems]
    return lines + ["%d problems" % len(problems)], 1 if problems else 0


def merge(paths, options):
    events = read_events(paths, options["--add"])
    present = set(events)
    for event in options["--drop"]:
        if event not in present:
            raise Stop("no event " + event_text(event))
    kept = [event for event in events if event not in options["--drop"]]
    write_file(options["--out"], map(event_text, kept))
    return ["%d events" % len(kept)], 0


def hours(paths, options):
    by_week = options["--by"] == "week"
    csv = options["--format"] == "csv"
    lines = ["person,%s,minutes" % options["--by"]] if csv else []
    for person, shifts in counted_shifts(paths, options).items():
        sums = defaultdict(int)
        for shift in shifts:
            sums[monday(shift.day) if by_week else shift.day] += shift.worked
        if csv:
            lines += ["%s,%s,%d" % (person, date_text(day), sums[day]) for day in sorted(sums)]
        else:
            lines.append(person)
            lines += ["  %s %s" % (date_text(day), duration_text(sums[day]))
                      for day in sorted(sums)]
            lines.append("  total " + duration_text(sum(sums.values())))
    if options["--out"] is None:
        return lines, 0
    write_file(options["--out"], lines)
    return [], 0


def pay_sums(shifts, options):
    """The minutes of regular, overtime, holiday and night."""
    holiday = 0
    weeks = defaultdict(int)
    for shift in shifts:
        if shift.day in options["--holiday"]:
            holiday += shift.worked
        else:
            weeks[monday(shift.day)] += shift.worked
    overtime = sum(max(0, worked - options["--overtime-after"] * 60)
                   for worked in weeks.values())
    night = 0
    if options["--night"]:
        night = sum(shift.night_minutes(options["--night"]) for shift in shifts)
    return [sum(weeks.values()) - overtime, overtime, holiday, night]


def pay(paths, options):
    by_person = counted_shifts(paths, options)
    staff = read_staff(options["--staff"])
    for person in by_person:
        if person not in staff:
            raise Stop("not in staff file: " + person)
    percents = [100, options["--overtime-rate"], options["--holiday-rate"],
                options["--night-extra"]]
    files = {}
    summary = ["person,name,regular,overtime,holiday,night,gross"]
    printed = []
    total = 0
    for person, shifts in by_person.items():
        rate, name = staff[person]
        sums = pay_sums(shifts, options)
        amounts = [round_half_up(minutes * rate * percent, 6000)
                   for minutes, percent in zip(sums, percents)]
        gross = sum(amounts)
        total += gross
        slip = ["%s (%s)" % (name, person), "rate " + money_text(rate), ""]
        slip += ["%s %s-%s break %s worked %s"
                 % (date_text(shift.day), time_text(shift.start), time_text(shift.end),
                    duration_text(shift.break_time), duration_text(shift.worked))
                 for shift in shifts]
        slip.append("")
        for word, minutes, percent, amount in zip(("regular", "overtime", "holiday", "night"),
                                                  sums, percents, amounts):
            if minutes:
                slip.append("%s %s at %d%% %s"
                            % (word, duration_text(minutes), percent, money_text(amount)))
        slip.append("gross " + money_text(gross))
        files[person + ".txt"] = slip
        summary.append(",".join([person, name, *map(str, sums), money_text(gross)]))
        printed.append("%s %s" % (person, money_text(gross)))
    files["summary.csv"] = summary
    for name, lines in files.items():
        write_file(os.path.join(options["--out"], name), lines)
    return printed + ["total " + money_text(total)], 0


COMMANDS = {"check": check, "merge": merge, "hours": hours, "pay": pay}


def main(args):
    sys.set_int_max_str_digits(0)
    try:
        command, paths, options = parse_arguments(args)
        lines, status = COMMANDS[command](paths, options)
    except (UsageError, OSError) as error:
        print("timeclock: %s" % error, file=sys.stderr)
        return 2
    except Stop as stop:
        lines, status = [str(stop)], 1
    text = "".join(line + "\n" for line in lines)
    sys.stdout.buffer.write(text.encode("utf-8", "surrogateescape"))
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
