"""Keep a diary of repeating events, driven by commands on standard input."""

import heapq
import re
import sys
from bisect import bisect_left, bisect_right
from calendar import monthrange
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from itertools import count, islice

LAST_YEAR = 2099
MINUTE = timedelta(minutes=1)
DAY = timedelta(days=1)


class CommandError(Exception):
    """A command that fails; the message is what the user sees."""


@dataclass(frozen=True)
class Rule:
    kind: str
    interval: int = 1

    def __str__(self) -> str:
        return self.kind if self.kind == "once" else f"{self.kind}:{self.interval}"

    def starts(self, first: datetime) -> Iterator[datetime]:
        """Yield every start from `first` to the end of the last year."""
        match self.kind:
            case "once":
                yield first
            case "daily":
                yield from self._every(first, timedelta(days=self.interval))
            case "weekly":
                yield from self._every(first, timedelta(weeks=self.interval))
            case _:
                yield from self._in_months(first)

    @staticmethod
    def _every(first: datetime, step: timedelta) -> Iterator[datetime]:
        current = first
        while current.year <= LAST_YEAR:
            yield current
            current += step

    def _in_months(self, first: datetime) -> Iterator[datetime]:
        ordinal = (first.day - 1) // 7
        for months in count(first.year * 12 + first.month - 1, self.interval):
            year, month = months // 12, months % 12 + 1
            if year > LAST_YEAR:
                return
            opening_weekday, length = monthrange(year, month)
            if self.kind == "monthly":
                day = first.day
            else:
                day = 1 + (first.weekday() - opening_weekday) % 7 + 7 * ordinal
            if day <= length:
                yield first.replace(year=year, month=month, day=day)


@dataclass
class Event:
    minutes: int
    rule: Rule
    starts: dict[date, datetime]  # at most one occurrence starts on any date

    @property
    def duration(self) -> timedelta:
        return self.minutes * MINUTE


def midnight(day: date) -> datetime:
    return datetime.combine(day, time())


def day_heading(day: date) -> str:
    return f"{day:%Y-%m-%d %a}"


class Diary:
    def __init__(self) -> None:
        self.events: dict[str, Event] = {}

    def add(self, name: str, day: date, at: time, minutes: int, rule: Rule, times: int) -> str:
        if name in self.events:
            raise CommandError("duplicate id")
        starts = islice(rule.starts(datetime.combine(day, at)), times)
        event = Event(minutes, rule, {start.date(): start for start in starts})
        self.events[name] = event
        return f"added {name} {len(event.starts)}"

    def drop(self, name: str) -> str:
        self._event(name)
        del self.events[name]
        return f"dropped {name}"

    def skip(self, name: str, day: date) -> str:
        event = self._event_starting(name, day)
        del event.starts[day]
        return f"skipped {name} {day}"

    def move(self, name: str, old: date, new: date, at: time) -> str:
        event = self._event_starting(name, old)
        if new != old and new in event.starts:
            raise CommandError("day taken")
        del event.starts[old]
        event.starts[new] = datetime.combine(new, at)
        return f"moved {name} {new} {at:%H:%M}"

    def day(self, day: date) -> str:
        opening = midnight(day)
        closing = opening + DAY
        lines = [day_heading(day)]
        for start, end, name in self._between(opening, closing):
            shown_start = f"{max(start, opening):%H:%M}"
            shown_end = "24:00" if end >= closing else f"{end:%H:%M}"
            lines.append(f"{shown_start}-{shown_end} {name}")
        if len(lines) == 1:
            lines.append("free")
        return "\n".join(lines)

    def next(self, day: date, at: time, limit: int) -> str:
        earliest = datetime.combine(day, at)
        upcoming = (
            (start, name)
            for name, event in self.events.items()
            for start in event.starts.values()
            if start >= earliest
        )
        lines = [
            f"{day_heading(start)} {start:%H:%M} {name}"
            for start, name in heapq.nsmallest(limit, upcoming)
        ]
        return "\n".join(lines) or "none"

    def clash(self, name1: str, name2: str) -> str:
        if name1 == name2:
            raise CommandError("same event")
        one, two = self._event(name1), self._event(name2)
        others = sorted(two.starts.values())
        pairs = 0
        shared = []
        for start in one.starts.values():
            low = bisect_right(others, start - two.duration)
            high = bisect_left(others, start + one.duration)
            if low < high:
                pairs += high - low
                shared.append(max(start, others[low]))
        if not pairs:
            return "clashes 0"
        return f"clashes {pairs} first {min(shared):%Y-%m-%d %H:%M}"

    def gap(self, first: date, last: date, minutes: int) -> str:
        opening, closing = self._span(first, last)
        needed = minutes * MINUTE
        free_from = opening
        for start, end, _ in self._between(opening, closing):
            if start - free_from >= needed:
                break
            free_from = max(free_from, end)
        if closing - free_from < needed:
            return "no gap"
        return f"gap {free_from:%Y-%m-%d %H:%M}"

    def busy(self, first: date, last: date) -> str:
        opening, closing = self._span(first, last)
        covered = timedelta()
        counted_to = opening
        for start, end, _ in self._between(opening, closing):
            end = min(end, closing)
            if end > counted_to:
                covered += end - max(start, counted_to)
                counted_to = end
        return f"busy {covered // MINUTE} of {(closing - opening) // MINUTE}"

    def listing(self) -> str:
        lines = [
            f"{name} {event.minutes} {event.rule} {len(event.starts)}"
            for name, event in sorted(self.events.items())
        ]
        return "\n".join(lines) or "empty"

    def _event(self, name: str) -> Event:
        try:
            return self.events[name]
        except KeyError:
            raise CommandError("unknown id") from None

    def _event_starting(self, name: str, day: date) -> Event:
        event = self._event(name)
        if day not in event.starts:
            raise CommandError("no occurrence")
        return event

    @staticmethod
    def _span(first: date, last: date) -> tuple[datetime, datetime]:
        if last < first:
            raise CommandError("bad range")
        return midnight(first), midnight(last) + DAY

    def _between(self, opening: datetime, closing: datetime) -> list[tuple[datetime, datetime, str]]:
        """Return (start, end, id) of occurrences touching the span, in order."""
        return sorted(
            (start, start + event.duration, name)
            for name, event in self.events.items()
            for start in event.starts.values()
            if start < closing and start + event.duration > opening
        )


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
    "list": (Diary.listing, ()),
}


def execute(diary: Diary, command: str, words: list[str]) -> str:
    if command not in COMMANDS:
        raise CommandError("unknown command")
    action, parsers = COMMANDS[command]
    if len(words) != len(parsers):
        raise CommandError("wrong arguments")
    return action(diary, *(parse(word) for parse, word in zip(parsers, words)))


def main() -> None:
    diary = Diary()
    for line in sys.stdin:
        if not (words := line.split()):
            continue
        try:
            print(execute(diary, words[0], words[1:]))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
