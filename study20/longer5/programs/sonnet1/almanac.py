"""A diary of repeating events, driven by commands on standard input."""

import re
import sys
from bisect import bisect_left, bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

DAY = 24 * 60
EPOCH = date(2000, 1, 1).toordinal()
LAST_DATE = date(2099, 12, 31)
LAST_DAY = LAST_DATE.toordinal() - EPOCH
WEEKDAYS = "Mon Tue Wed Thu Fri Sat Sun".split()


class CommandError(Exception):
    pass


@dataclass
class Event:
    minutes: int
    rule: str
    starts: dict[int, int]  # day number -> start, in minutes since the epoch

    def sorted_starts(self) -> list[int]:
        return sorted(self.starts.values())


# Argument parsers. Days are counted from 2000-01-01.

def parse_id(word: str) -> str:
    if not re.fullmatch(r"[a-z]{1,8}", word):
        raise CommandError("bad id")
    return word


def parse_date(word: str) -> int:
    if match := re.fullmatch(r"(20[0-9]{2})-([0-9]{2})-([0-9]{2})", word):
        try:
            return date(*map(int, match.groups())).toordinal() - EPOCH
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
        return word, 0
    if match := re.fullmatch(r"(daily|weekly|monthly|nth):([0-9]{1,3})", word):
        if (every := int(match[2])) > 0:
            return match[1], every
    raise CommandError("bad rule")


# Formatting

def date_of(day: int) -> date:
    return date.fromordinal(day + EPOCH)


def clock(minute: int) -> str:
    return f"{minute // 60:02}:{minute % 60:02}"


def moment(minute: int) -> str:
    day, time = divmod(minute, DAY)
    return f"{date_of(day)} {clock(time)}"


def occurrence_days(first: int, kind: str, every: int, count: int) -> Iterator[int]:
    """Yield the days on which a new event occurs, never going past 2099."""
    match kind:
        case "once":
            yield first
        case "daily" | "weekly":
            step = every * (7 if kind == "weekly" else 1)
            yield from range(first, LAST_DAY + 1, step)[:count]
        case "monthly" | "nth":
            start = date_of(first)
            ordinal = (start.day - 1) // 7
            month = start.year * 12 + start.month - 1
            while count and month < 2100 * 12:
                year, month0 = divmod(month, 12)
                if kind == "monthly":
                    day_of_month = start.day
                else:
                    offset = (start.weekday() - date(year, month0 + 1, 1).weekday()) % 7
                    day_of_month = 1 + offset + 7 * ordinal
                try:
                    found = date(year, month0 + 1, day_of_month)
                except ValueError:
                    pass  # this month lacks the day; it uses up no occurrence
                else:
                    yield found.toordinal() - EPOCH
                    count -= 1
                month += every


class Diary:
    def __init__(self) -> None:
        self.events: dict[str, Event] = {}

    def find(self, name: str) -> Event:
        if name not in self.events:
            raise CommandError("unknown id")
        return self.events[name]

    def occurrences(self) -> Iterator[tuple[int, str, int]]:
        """All occurrences as (start, id, end), in no particular order."""
        for name, event in self.events.items():
            for start in event.starts.values():
                yield start, name, start + event.minutes

    def busy_spans(self, low: int, high: int) -> list[tuple[int, int]]:
        """Disjoint, sorted spans of occupied time within [low, high)."""
        spans: list[tuple[int, int]] = []
        for start, _, end in sorted(self.occurrences()):
            start, end = max(start, low), min(end, high)
            if start >= end:
                continue
            if spans and start <= spans[-1][1]:
                spans[-1] = spans[-1][0], max(spans[-1][1], end)
            else:
                spans.append((start, end))
        return spans

    def add(self, name: str, day: int, time: int, minutes: int,
            rule: tuple[str, int], count: int) -> None:
        if name in self.events:
            raise CommandError("duplicate id")
        kind, every = rule
        starts = {d: d * DAY + time
                  for d in occurrence_days(day, kind, every, count)}
        label = kind if kind == "once" else f"{kind}:{every}"
        self.events[name] = Event(minutes, label, starts)
        print(f"added {name} {len(starts)}")

    def drop(self, name: str) -> None:
        self.find(name)
        del self.events[name]
        print(f"dropped {name}")

    def skip(self, name: str, day: int) -> None:
        if self.find(name).starts.pop(day, None) is None:
            raise CommandError("no occurrence")
        print(f"skipped {name} {date_of(day)}")

    def move(self, name: str, old: int, new: int, time: int) -> None:
        starts = self.find(name).starts
        if old not in starts:
            raise CommandError("no occurrence")
        if new != old and new in starts:
            raise CommandError("day taken")
        del starts[old]
        starts[new] = new * DAY + time
        print(f"moved {name} {date_of(new)} {clock(time)}")

    def day(self, day: int) -> None:
        low, high = day * DAY, (day + 1) * DAY
        print(date_of(day), WEEKDAYS[date_of(day).weekday()])
        found = sorted(o for o in self.occurrences() if o[0] < high and o[2] > low)
        for start, name, end in found:
            print(f"{clock(max(start - low, 0))}-{clock(min(end - low, DAY))} {name}")
        if not found:
            print("free")

    def upcoming(self, day: int, time: int, count: int) -> None:
        since = day * DAY + time
        found = sorted(o for o in self.occurrences() if o[0] >= since)[:count]
        for start, name, _ in found:
            on, at = divmod(start, DAY)
            when = date_of(on)
            print(when, WEEKDAYS[when.weekday()], clock(at), name)
        if not found:
            print("none")

    def clash(self, first: str, second: str) -> None:
        if first == second:
            raise CommandError("same event")
        a, b = self.find(first), self.find(second)
        others = b.sorted_starts()
        pairs = 0
        earliest = None
        for start in a.sorted_starts():
            low = bisect_right(others, start - b.minutes)
            high = bisect_left(others, start + a.minutes)
            if low < high:
                pairs += high - low
                shared = max(start, others[low])
                earliest = shared if earliest is None else min(earliest, shared)
        if earliest is None:
            print("clashes 0")
        else:
            print(f"clashes {pairs} first {moment(earliest)}")

    def gap(self, first: int, last: int, length: int) -> None:
        if last < first:
            raise CommandError("bad range")
        free_from, high = first * DAY, (last + 1) * DAY
        for start, end in [*self.busy_spans(free_from, high), (high, high)]:
            if start - free_from >= length:
                print(f"gap {moment(free_from)}")
                return
            free_from = end
        print("no gap")

    def busy(self, first: int, last: int) -> None:
        if last < first:
            raise CommandError("bad range")
        low, high = first * DAY, (last + 1) * DAY
        covered = sum(end - start for start, end in self.busy_spans(low, high))
        print(f"busy {covered} of {high - low}")

    def summary(self) -> None:
        for name, event in sorted(self.events.items()):
            print(name, event.minutes, event.rule, len(event.starts))
        if not self.events:
            print("empty")


COMMANDS = {
    "add": (Diary.add, (parse_id, parse_date, parse_time, parse_number,
                        parse_rule, parse_number)),
    "drop": (Diary.drop, (parse_id,)),
    "skip": (Diary.skip, (parse_id, parse_date)),
    "move": (Diary.move, (parse_id, parse_date, parse_date, parse_time)),
    "day": (Diary.day, (parse_date,)),
    "next": (Diary.upcoming, (parse_date, parse_time, parse_number)),
    "clash": (Diary.clash, (parse_id, parse_id)),
    "gap": (Diary.gap, (parse_date, parse_date, parse_number)),
    "busy": (Diary.busy, (parse_date, parse_date)),
    "list": (Diary.summary, ()),
}


def execute(diary: Diary, words: list[str]) -> None:
    name, *args = words
    if name not in COMMANDS:
        raise CommandError("unknown command")
    action, parsers = COMMANDS[name]
    if len(args) != len(parsers):
        raise CommandError("wrong arguments")
    action(diary, *(parse(arg) for parse, arg in zip(parsers, args)))


def main() -> None:
    diary = Diary()
    for line in sys.stdin:
        if words := [w for w in line.rstrip("\n").split(" ") if w]:
            try:
                execute(diary, words)
            except CommandError as error:
                print(f"error: {error}")


if __name__ == "__main__":
    main()
