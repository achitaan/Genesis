"""A diary of repeating events, driven by commands on standard input."""

import re
import sys
from bisect import bisect_left, bisect_right
from calendar import monthrange
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from itertools import islice

FIRST_YEAR, LAST_YEAR = 2000, 2099
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
DAY = timedelta(days=1)
MINUTE = timedelta(minutes=1)


class CommandError(Exception):
    """A command that cannot be carried out; the text is the message to print."""


@dataclass(frozen=True)
class Rule:
    kind: str
    step: int = 0

    def __str__(self) -> str:
        return self.kind if self.kind == "once" else f"{self.kind}:{self.step}"

    def dates(self, first: date) -> Iterator[date]:
        """Yield every date on which an event starting on `first` recurs."""
        match self.kind:
            case "once":
                yield first
            case "daily":
                yield from self._every(first, timedelta(days=self.step))
            case "weekly":
                yield from self._every(first, timedelta(weeks=self.step))
            case _:
                yield from self._monthly(first)

    @staticmethod
    def _every(first: date, interval: timedelta) -> Iterator[date]:
        current = first
        while current.year <= LAST_YEAR:
            yield current
            current += interval

    def _monthly(self, first: date) -> Iterator[date]:
        week = (first.day - 1) // 7
        month_index = first.year * 12 + first.month - 1
        end = (LAST_YEAR + 1) * 12
        for index in range(month_index, end, self.step):
            year, month = index // 12, index % 12 + 1
            first_weekday, length = monthrange(year, month)
            if self.kind == "monthly":
                day = first.day
            else:
                day = 1 + (first.weekday() - first_weekday) % 7 + 7 * week
            if day <= length:
                yield date(year, month, day)


@dataclass
class Event:
    minutes: int
    rule: Rule
    starts: dict[date, datetime]  # an event starts at most once a day

    @property
    def duration(self) -> timedelta:
        return self.minutes * MINUTE


# Argument parsers


def parse_id(word: str) -> str:
    if not re.fullmatch(r"[a-z]{1,8}", word):
        raise CommandError("bad id")
    return word


def parse_date(word: str) -> date:
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", word):
        try:
            value = date.fromisoformat(word)
        except ValueError:
            pass
        else:
            if FIRST_YEAR <= value.year <= LAST_YEAR:
                return value
    raise CommandError("bad date")


def parse_time(word: str) -> time:
    if not re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", word):
        raise CommandError("bad time")
    return time.fromisoformat(word)


def parse_number(word: str) -> int:
    if not re.fullmatch(r"[0-9]{1,3}", word) or int(word) == 0:
        raise CommandError("bad number")
    return int(word)


def parse_rule(word: str) -> Rule:
    if word == "once":
        return Rule("once")
    found = re.fullmatch(r"(daily|weekly|monthly|nth):([0-9]{1,3})", word)
    if not found or int(found[2]) == 0:
        raise CommandError("bad rule")
    return Rule(found[1], int(found[2]))


# Formatting and date helpers


def midnight(day: date) -> datetime:
    return datetime.combine(day, time())


def date_range(first: date, last: date) -> tuple[datetime, datetime]:
    """Return the half-open span of time covering the dates, inclusive."""
    if last < first:
        raise CommandError("bad range")
    return midnight(first), midnight(last) + DAY


def with_weekday(day: date) -> str:
    return f"{day} {WEEKDAYS[day.weekday()]}"


class Diary:
    def __init__(self) -> None:
        self.events: dict[str, Event] = {}

    def _event(self, name: str) -> Event:
        try:
            return self.events[name]
        except KeyError:
            raise CommandError("unknown id") from None

    def _event_on(self, name: str, day: date) -> Event:
        event = self._event(name)
        if day not in event.starts:
            raise CommandError("no occurrence")
        return event

    def _overlapping(
        self, start: datetime, end: datetime
    ) -> list[tuple[datetime, str, datetime]]:
        """Return (start, id, end) of occurrences sharing a minute with the span."""
        return sorted(
            (begin, name, begin + event.duration)
            for name, event in self.events.items()
            for begin in event.starts.values()
            if begin < end and begin + event.duration > start
        )

    def _free_spans(
        self, start: datetime, end: datetime
    ) -> Iterator[tuple[datetime, datetime]]:
        """Yield the maximal unoccupied spans between start and end, in order."""
        free_from = start
        for begin, _, finish in self._overlapping(start, end):
            if begin > free_from:
                yield free_from, begin
            free_from = max(free_from, finish)
        if free_from < end:
            yield free_from, end

    # Commands

    def add(
        self, name: str, day: date, at: time, minutes: int, rule: Rule, count: int
    ) -> str:
        if name in self.events:
            raise CommandError("duplicate id")
        starts = {
            when: datetime.combine(when, at) for when in islice(rule.dates(day), count)
        }
        self.events[name] = Event(minutes, rule, starts)
        return f"added {name} {len(starts)}"

    def drop(self, name: str) -> str:
        self._event(name)
        del self.events[name]
        return f"dropped {name}"

    def skip(self, name: str, day: date) -> str:
        del self._event_on(name, day).starts[day]
        return f"skipped {name} {day}"

    def move(self, name: str, old: date, new: date, at: time) -> str:
        starts = self._event_on(name, old).starts
        if new != old and new in starts:
            raise CommandError("day taken")
        del starts[old]
        starts[new] = datetime.combine(new, at)
        return f"moved {name} {new} {at:%H:%M}"

    def day(self, day: date) -> str:
        start, end = date_range(day, day)
        lines = [with_weekday(day)]
        for begin, name, finish in self._overlapping(start, end):
            shown_end = "24:00" if finish >= end else f"{finish:%H:%M}"
            lines.append(f"{max(begin, start):%H:%M}-{shown_end} {name}")
        if len(lines) == 1:
            lines.append("free")
        return "\n".join(lines)

    def next(self, day: date, at: time, count: int) -> str:
        earliest = datetime.combine(day, at)
        upcoming = sorted(
            (start, name)
            for name, event in self.events.items()
            for start in event.starts.values()
            if start >= earliest
        )
        lines = [
            f"{with_weekday(start.date())} {start:%H:%M} {name}"
            for start, name in upcoming[:count]
        ]
        return "\n".join(lines) or "none"

    def clash(self, name1: str, name2: str) -> str:
        if name1 == name2:
            raise CommandError("same event")
        event1, event2 = self._event(name1), self._event(name2)
        starts2 = sorted(event2.starts.values())
        total = 0
        shared: list[datetime] = []
        for start in event1.starts.values():
            low = bisect_right(starts2, start - event2.duration)
            high = bisect_left(starts2, start + event1.duration)
            if low < high:
                total += high - low
                shared.append(max(start, starts2[low]))
        if not shared:
            return "clashes 0"
        return f"clashes {total} first {min(shared):%Y-%m-%d %H:%M}"

    def gap(self, first: date, last: date, minutes: int) -> str:
        for start, end in self._free_spans(*date_range(first, last)):
            if end - start >= minutes * MINUTE:
                return f"gap {start:%Y-%m-%d %H:%M}"
        return "no gap"

    def busy(self, first: date, last: date) -> str:
        start, end = date_range(first, last)
        free = sum((b - a for a, b in self._free_spans(start, end)), timedelta())
        total = end - start
        return f"busy {(total - free) // MINUTE} of {total // MINUTE}"

    def list(self) -> str:
        lines = [
            f"{name} {event.minutes} {event.rule} {len(event.starts)}"
            for name, event in sorted(self.events.items())
        ]
        return "\n".join(lines) or "empty"


COMMANDS = {
    "add": (
        Diary.add,
        (parse_id, parse_date, parse_time, parse_number, parse_rule, parse_number),
    ),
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


def execute(diary: Diary, words: list[str]) -> str:
    command, *arguments = words
    if command not in COMMANDS:
        raise CommandError("unknown command")
    action, parsers = COMMANDS[command]
    if len(arguments) != len(parsers):
        raise CommandError("wrong arguments")
    return action(diary, *(parse(word) for parse, word in zip(parsers, arguments)))


def main() -> None:
    diary = Diary()
    for line in sys.stdin:
        words = [word for word in line.rstrip("\n").split(" ") if word]
        if not words:
            continue
        try:
            print(execute(diary, words))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
