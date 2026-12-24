"""Expand recurring events into a month calendar and report clashes and free days.

(Lines: show YYYY-MM, holiday DATE NAME, event "title" START rule..., skip "title" DATE,
move "title" DATE NEWDATE.)
"""

import calendar
import re
import shlex
import sys
from collections import defaultdict
from datetime import date, time, timedelta
from itertools import combinations, count, takewhile

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
ORDINALS = {"first": 0, "second": 1, "third": 2, "fourth": 3, "last": -1}
SLOT = re.compile(r"^(\d\d):(\d\d)-(\d\d):(\d\d)$")


def parse_date(text):
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"'{text}' is not a date") from None


def parse_slot(text):
    found = SLOT.match(text)
    if not found:
        raise ValueError(f"'{text}' is not a time range")
    h1, m1, h2, m2 = map(int, found.groups())
    begin, end = time(h1, m1), time(h2, m2)
    if end <= begin:
        raise ValueError(f"'{text}' ends before it begins")
    return begin, end


def once(start):
    yield start


def every_days(start, step):
    for n in count():
        yield start + timedelta(days=step * n)


def weekly(start, weekdays, interval=1):
    monday = start - timedelta(days=start.weekday())
    for week in count(0, interval):
        for weekday in sorted(weekdays):
            day = monday + timedelta(weeks=week, days=weekday)
            if day >= start:
                yield day


def months_from(start, step=1):
    year, month = start.year, start.month
    while True:
        yield year, month
        carry, month0 = divmod(month - 1 + step, 12)
        year, month = year + carry, month0 + 1


def monthly_on_day(start):
    """Same day number each month; months that are too short are skipped."""
    for year, month in months_from(start):
        if start.day <= calendar.monthrange(year, month)[1]:
            yield date(year, month, start.day)


def monthly_on_weekday(start, which, weekday):
    for year, month in months_from(start):
        matches = [week[weekday] for week in calendar.monthcalendar(year, month) if week[weekday]]
        day = date(year, month, matches[which])
        if day >= start:
            yield day


def yearly(start):
    for year in count(start.year):
        if start.month == 2 and start.day == 29 and not calendar.isleap(year):
            yield date(year, 2, 28)
        else:
            yield date(year, start.month, start.day)


def build_rule(start, words):
    match words:
        case []:
            return lambda: once(start)
        case ["daily"]:
            return lambda: every_days(start, 1)
        case ["every", n, "days"] if n.isdigit() and int(n) > 0:
            return lambda: every_days(start, int(n))
        case ["weekly" | "fortnightly" as kind, *names]:
            wanted = {DAYS.index(d.lower()) for d in names if d.lower() in DAYS}
            if len(wanted) != len(names):
                raise ValueError("unknown weekday in rule")
            gap = 2 if kind == "fortnightly" else 1
            return lambda: weekly(start, wanted or {start.weekday()}, gap)
        case ["monthly"]:
            return lambda: monthly_on_day(start)
        case ["monthly", which, day] if which in ORDINALS and day.lower() in DAYS:
            return lambda: monthly_on_weekday(start, ORDINALS[which], DAYS.index(day.lower()))
        case ["yearly"]:
            return lambda: yearly(start)
    raise ValueError(f"cannot understand rule '{' '.join(words)}'")


class Event:
    def __init__(self, title, start, slot, rule, until, times, workdays):
        self.title = title
        self.start = start
        self.slot = slot
        self.rule = rule
        self.until = until
        self.times = times
        self.workdays = workdays
        self.skipped = set()
        self.moved = {}

    def dates(self, last):
        """All dates up to `last`, before skips and moves are applied."""
        stream = takewhile(lambda d: d <= min(last, self.until or last), self.rule())
        for index, day in enumerate(stream):
            if self.times is not None and index >= self.times:
                return
            yield day

    def occurrences(self, first, last, holidays):
        horizon = max([last, *self.moved])
        for day in self.dates(horizon):
            if day in self.skipped:
                continue
            if day in self.moved:
                day = self.moved[day]
            elif self.workdays and day in holidays:
                continue
            if first <= day <= last:
                yield day


def parse_event(fields):
    if len(fields) < 2:
        raise ValueError("event needs a title and a start date")
    title, start, *rest = fields
    begin = parse_date(start)
    slot = parse_slot(rest.pop(0)) if rest and SLOT.match(rest[0]) else None
    until = times = None
    workdays = False
    rule_words = []
    while rest:
        word = rest.pop(0)
        if word == "until" and rest:
            until = parse_date(rest.pop(0))
        elif word == "times" and rest and rest[0].isdigit():
            times = int(rest.pop(0))
        elif word == "workdays":
            workdays = True
        else:
            rule_words.append(word)
    return Event(title, begin, slot, build_rule(begin, rule_words), until, times, workdays)


def load(lines):
    events, holidays, errors = {}, {}, []
    month = None
    for number, line in enumerate(lines, 1):
        try:
            fields = shlex.split(line, comments=True)
            if not fields:
                continue
            command, args = fields[0], fields[1:]
            if command == "show" and len(args) == 1:
                first = parse_date(args[0] + "-01")
                if not 1900 <= first.year <= 2200:
                    raise ValueError("year out of range")
                month = first
            elif command == "holiday" and len(args) >= 2:
                holidays[parse_date(args[0])] = " ".join(args[1:])
            elif command == "event":
                event = parse_event(args)
                if event.title in events:
                    raise ValueError(f"event '{event.title}' already defined")
                events[event.title] = event
            elif command in ("skip", "move") and len(args) == (2 if command == "skip" else 3):
                if args[0] not in events:
                    raise ValueError(f"no event '{args[0]}'")
                event = events[args[0]]
                day = parse_date(args[1])
                if day not in event.dates(day):
                    raise ValueError(f"'{event.title}' does not happen on {day}")
                if command == "skip":
                    event.skipped.add(day)
                else:
                    event.moved[day] = parse_date(args[2])
            else:
                raise ValueError(f"unknown or incomplete command '{command}'")
        except ValueError as error:
            errors.append(f"line {number}: {error}")
    return month, events, holidays, errors


def draw_month(month, diary, holidays):
    print(f"{calendar.month_name[month.month]} {month.year}".center(35).rstrip())
    print("".join(f"{d.title():>4} " for d in DAYS).rstrip())
    for week in calendar.Calendar().monthdatescalendar(month.year, month.month):
        cells = []
        for day in week:
            if day.month != month.month:
                cells.append("     ")
                continue
            busy = len(diary.get(day, ()))
            mark = "H" if day in holidays else ("." if busy == 0 else str(min(busy, 9)))
            cells.append(f"{day.day:>2}:{mark} ")
        print("".join(cells).rstrip())


def overlapping(entries):
    timed = [(slot, title) for slot, title in entries if slot]
    for (a, first), (b, second) in combinations(timed, 2):
        if a[0] < b[1] and b[0] < a[1]:
            yield first, second


def entry_order(entry):
    slot, title = entry
    return (slot is not None, slot or (), title)


def main():
    month, events, holidays, errors = load(sys.stdin)
    if month is None:
        print("No month to show.")
    else:
        last = month.replace(day=calendar.monthrange(month.year, month.month)[1])
        diary = defaultdict(list)
        hours = defaultdict(float)
        for event in events.values():
            for day in event.occurrences(month, last, holidays):
                diary[day].append((event.slot, event.title))
                if event.slot:
                    begin, end = event.slot
                    hours[event.title] += ((end.hour - begin.hour) * 60 + end.minute - begin.minute) / 60
        draw_month(month, diary, holidays)
        print()
        for day in sorted(set(diary) | {d for d in holidays if month <= d <= last}):
            heading = f"{day:%a %d}"
            if day in holidays:
                heading += f" - {holidays[day]}"
            print(heading)
            for slot, title in sorted(diary.get(day, []), key=entry_order):
                when = f"{slot[0]:%H:%M}-{slot[1]:%H:%M}" if slot else "all day    "
                print(f"    {when}  {title}")
            for first, second in overlapping(sorted(diary.get(day, []), key=entry_order)):
                print(f"    ** clash: {first} / {second}")
        if hours:
            print("\nHours booked:")
            for title, total in sorted(hours.items(), key=lambda p: (-p[1], p[0])):
                print(f"  {title:<24}{total:6.1f}")
        free = [d for d in (month + timedelta(n) for n in range(last.day))
                if d.weekday() < 5 and d not in diary and d not in holidays]
        print("Free weekdays:", ", ".join(str(d.day) for d in free) or "none")
    for error in errors:
        print("!", error)


if __name__ == "__main__":
    main()
