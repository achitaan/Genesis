"""A diary of repeating events, driven by commands on standard input."""

import re
import sys
from bisect import bisect_right
from calendar import monthrange
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta

DAY = 24 * 60
EPOCH = datetime(2000, 1, 1)
LAST_DATE = date(2099, 12, 31)
WEEKDAYS = "Mon Tue Wed Thu Fri Sat Sun".split()


class CommandError(Exception):
    pass


def moment(day: date, minute: int = 0) -> int:
    """Minutes since the epoch."""
    return (day - EPOCH.date()).days * DAY + minute


def as_datetime(at: int) -> datetime:
    return EPOCH + timedelta(minutes=at)


@dataclass
class Event:
    minutes: int
    rule: str
    starts: list[int]  # sorted, at most one per date

    def find(self, day: date) -> int:
        """Index of the occurrence starting on the given date."""
        low = moment(day)
        for index, start in enumerate(self.starts):
            if low <= start < low + DAY:
                return index
        raise CommandError("no occurrence")


# Argument parsers

def parse_id(word: str) -> str:
    if not re.fullmatch(r"[a-z]{1,8}", word):
        raise CommandError("bad id")
    return word


def parse_date(word: str) -> date:
    if re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}", word):
        try:
            return date.fromisoformat(word)
        except ValueError:
            pass
    raise CommandError("bad date")


def parse_time(word: str) -> int:
    if match := re.fullmatch(r"([01][0-9]|2[0-3]):([0-5][0-9])", word):
        return int(match[1]) * 60 + int(match[2])
    raise CommandError("bad time")


def parse_number(word: str) -> int:
    if re.fullmatch(r"[0-9]{1,3}", word) and int(word) > 0:
        return int(word)
    raise CommandError("bad number")


def parse_rule(word: str) -> tuple[str, int]:
    if word == "once":
        return "once", 0
    if match := re.fullmatch(r"(daily|weekly|monthly|nth):([0-9]{1,3})", word):
        if int(match[2]) > 0:
            return match[1], int(match[2])
    raise CommandError("bad rule")


def recurrence(first: date, kind: str, step: int) -> Iterator[date]:
    """All dates of a rule, from the first one to the end of 2099."""
    match kind:
        case "once":
            yield first
        case "daily" | "weekly":
            delta = timedelta(days=step if kind == "daily" else 7 * step)
            day = first
            while day <= LAST_DATE:
                yield day
                day += delta
        case "monthly" | "nth":
            ordinal = (first.day - 1) // 7
            month_index = first.year * 12 + first.month - 1
            while month_index < 2100 * 12:
                year, month = divmod(month_index, 12)
                first_weekday, length = monthrange(year, month + 1)
                if kind == "monthly":
                    number = first.day
                else:
                    number = 1 + (first.weekday() - first_weekday) % 7 + 7 * ordinal
                if number <= length:
                    yield date(year, month + 1, number)
                month_index += step


class Diary:
    def __init__(self) -> None:
        self.events: dict[str, Event] = {}

    def event(self, name: str) -> Event:
        if name not in self.events:
            raise CommandError("unknown id")
        return self.events[name]

    def occurrences(self) -> list[tuple[int, str, int]]:
        """Every (start, id, end), ordered by start and then id."""
        return sorted(
            (start, name, start + event.minutes)
            for name, event in self.events.items()
            for start in event.starts
        )

    def add(self, name, day, time, minutes, rule, count) -> None:
        if name in self.events:
            raise CommandError("duplicate id")
        kind, step = rule
        if kind == "once":
            count = 1
        starts = [moment(d, time) for d, _ in zip(recurrence(day, kind, step), range(count))]
        label = kind if kind == "once" else f"{kind}:{step}"
        self.events[name] = Event(minutes, label, starts)
        print(f"added {name} {len(starts)}")

    def drop(self, name) -> None:
        self.event(name)
        del self.events[name]
        print(f"dropped {name}")

    def skip(self, name, day) -> None:
        event = self.event(name)
        del event.starts[event.find(day)]
        print(f"skipped {name} {day}")

    def move(self, name, old, new, time) -> None:
        event = self.event(name)
        index = event.find(old)
        low = moment(new)
        if any(i != index and low <= s < low + DAY for i, s in enumerate(event.starts)):
            raise CommandError("day taken")
        event.starts[index] = low + time
        event.starts.sort()
        print(f"moved {name} {new} {time // 60:02}:{time % 60:02}")

    def day(self, day) -> None:
        low, high = moment(day), moment(day) + DAY
        print(day, WEEKDAYS[day.weekday()])
        found = False
        for start, name, end in self.occurrences():
            if start < high and end > low:
                found = True
                begin = max(start, low) - low
                finish = min(end, high) - low
                print(f"{begin // 60:02}:{begin % 60:02}-{finish // 60:02}:{finish % 60:02} {name}")
        if not found:
            print("free")

    def next(self, day, time, count) -> None:
        low = moment(day, time)
        upcoming = [(s, name) for s, name, _ in self.occurrences() if s >= low]
        for start, name in upcoming[:count]:
            when = as_datetime(start)
            print(f"{when:%Y-%m-%d} {WEEKDAYS[when.weekday()]} {when:%H:%M} {name}")
        if not upcoming:
            print("none")

    def clash(self, first, second) -> None:
        if first == second:
            raise CommandError("same event")
        a, b = self.event(first), self.event(second)
        pairs = 0
        earliest = None
        for start in a.starts:
            # b overlaps when it starts in (start - b.minutes, start + a.minutes)
            left = bisect_right(b.starts, start - b.minutes)
            right = bisect_right(b.starts, start + a.minutes - 1)
            if right > left:
                pairs += right - left
                shared = max(start, b.starts[left])
                earliest = shared if earliest is None else min(earliest, shared)
        if earliest is None:
            print("clashes 0")
        else:
            print(f"clashes {pairs} first {as_datetime(earliest):%Y-%m-%d %H:%M}")

    def gap(self, first, last, length) -> None:
        if last < first:
            raise CommandError("bad range")
        free_from, limit = moment(first), moment(last) + DAY
        for start, _, end in self.occurrences():
            if start - free_from >= length:
                break
            free_from = max(free_from, end)
        if limit - free_from >= length:
            print(f"gap {as_datetime(free_from):%Y-%m-%d %H:%M}")
        else:
            print("no gap")

    def busy(self, first, last) -> None:
        if last < first:
            raise CommandError("bad range")
        low, high = moment(first), moment(last) + DAY
        covered, counted_to = 0, low
        for start, _, end in self.occurrences():
            start, end = max(start, counted_to), min(end, high)
            if end > start:
                covered += end - start
                counted_to = end
        print(f"busy {covered} of {high - low}")

    def list(self) -> None:
        for name, event in sorted(self.events.items()):
            print(name, event.minutes, event.rule, len(event.starts))
        if not self.events:
            print("empty")


COMMANDS = {
    "add": (Diary.add, (parse_id, parse_date, parse_time, parse_number, parse_rule, parse_number)),
    "drop": (Diary.drop, (parse_id,)),
    "skip": (Diary.skip, (parse_id, parse_date)),
    "move": (Diary.move, (parse_id, parse_date, parse_date, parse_time)),
    "day": (Diary.day, (parse_date,)),
    "next": (Diary.next, (parse_date, parse_time, parse_number)),
    "clash": (Diary.clash, (parse_id, parse_id)),
    "gap": (Diary.gap, (parse_date, parse_date, parse_number)),
    "busy": (Diary.busy, (parse_date, parse_date)),
    "list": (Diary.list, ()),
}


def execute(diary: Diary, words: list[str]) -> None:
    name, *args = words
    if name not in COMMANDS:
        raise CommandError("unknown command")
    handler, parsers = COMMANDS[name]
    if len(args) != len(parsers):
        raise CommandError("wrong arguments")
    handler(diary, *(parse(arg) for parse, arg in zip(parsers, args)))


def main() -> None:
    diary = Diary()
    for line in sys.stdin:
        if words := [word for word in line.rstrip("\r\n").split(" ") if word]:
            try:
                execute(diary, words)
            except CommandError as error:
                print(f"error: {error}")


if __name__ == "__main__":
    main()
