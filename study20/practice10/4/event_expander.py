"""Expand recurring events into a dated agenda and report clashes.

Statements, one per line ("#" starts a comment line):

    window FROM TO
    holiday DATE [NAME]
    event "TITLE" from DATE [at HH:MM for MINUTES] RULE [ENDING] [POLICY]
    cancel "TITLE" DATE
    move "TITLE" DATE to DATE [HH:MM]

RULE is one of
    once
    every [N] days
    every [N] weeks [on mon,thu]
    every [N] months [on day D | on 1st|2nd|3rd|4th|last WEEKDAY]
    every [N] years
ENDING is "until DATE" or "count N"; POLICY is "skip-holidays" or
"next-workday" (move off weekends and holidays). Months lacking the wanted
day are skipped. "count" counts dates the rule produces, before any policy,
cancellation or move. Dates given to cancel and move are the rule's own.
Output covers the window, which must be given before the input ends.
"""

from __future__ import annotations

import calendar
import shlex
import sys
from collections import Counter, deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from datetime import date, time, timedelta
from itertools import combinations, count, groupby, islice, takewhile
from operator import attrgetter

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
ORDINALS = {"1st": 0, "2nd": 1, "3rd": 2, "4th": 3, "last": -1}
MAX_WINDOW = timedelta(days=366 * 2)


class ScheduleError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Rule:
    unit: str  # "once", "days", "weeks", "months" or "years"
    interval: int = 1
    weekdays: tuple[int, ...] = ()
    month_day: int | None = None
    nth: tuple[int, int] | None = None  # (ordinal index, weekday)

    def dates(self, start: date) -> Iterator[date]:
        """Yield the rule's dates from start onwards, without end."""
        try:
            match self.unit:
                case "once":
                    yield start
                case "days":
                    for step in count(0, self.interval):
                        yield start + timedelta(days=step)
                case "weeks":
                    yield from self._weekly(start)
                case "months" | "years":
                    yield from self._monthly(start)
        except (OverflowError, ValueError):
            return  # ran past the last representable date

    def _weekly(self, start: date) -> Iterator[date]:
        monday = start - timedelta(days=start.weekday())
        days = self.weekdays or (start.weekday(),)
        for week in count(0, self.interval):
            for weekday in days:
                day = monday + timedelta(weeks=week, days=weekday)
                if day >= start:
                    yield day

    def _monthly(self, start: date) -> Iterator[date]:
        stride = self.interval * (12 if self.unit == "years" else 1)
        for months in count(0, stride):
            years, month0 = divmod(start.month - 1 + months, 12)
            year, month = start.year + years, month0 + 1
            if year > date.max.year:
                return
            day = self._day_in(year, month, start.day)
            if day is not None and day >= start:
                yield day

    def _day_in(self, year: int, month: int, default: int) -> date | None:
        first_weekday, length = calendar.monthrange(year, month)
        if self.nth is None:
            wanted = self.month_day or default
            return date(year, month, wanted) if wanted <= length else None
        ordinal, weekday = self.nth
        matches = range(1 + (weekday - first_weekday) % 7, length + 1, 7)
        return date(year, month, matches[ordinal])


@dataclass(frozen=True, slots=True)
class Event:
    title: str
    start: date
    rule: Rule
    at: time | None = None
    minutes: int = 0
    until: date | None = None
    limit: int | None = None
    policy: str | None = None


@dataclass(frozen=True, slots=True)
class Occurrence:
    day: date
    at: time | None
    minutes: int
    title: str
    note: str = ""

    @property
    def order(self) -> tuple[date, bool, time, str]:
        # All-day entries come first within a day.
        return self.day, self.at is not None, self.at or time.min, self.title

    @property
    def span(self) -> tuple[int, int]:
        """Start and end in minutes after midnight; timed entries only."""
        assert self.at is not None
        begin = self.at.hour * 60 + self.at.minute
        return begin, begin + self.minutes


@dataclass
class Calendar:
    window: tuple[date, date] | None = None
    holidays: dict[date, str] = field(default_factory=dict)
    events: dict[str, Event] = field(default_factory=dict)
    cancelled: set[tuple[str, date]] = field(default_factory=set)
    moved: dict[tuple[str, date], tuple[date, time | None]] = field(
        default_factory=dict
    )

    def occurs(self, event: Event, day: date) -> bool:
        dates = takewhile(lambda d: d <= day, event.rule.dates(event.start))
        if event.limit is not None:
            dates = islice(dates, event.limit)
        if event.until is not None and day > event.until:
            return False
        return day in dates

    def is_workday(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self.holidays

    def expand(self, event: Event) -> Iterator[Occurrence]:
        assert self.window is not None
        first, last = self.window
        dates: Iterator[date] = event.rule.dates(event.start)
        if event.limit is not None:
            dates = islice(dates, event.limit)
        # A shifted date can only move forward, so nothing after `last` matters.
        end = min(last, event.until or last)
        for original in takewhile(lambda d: d <= end, dates):
            key = event.title, original
            if key in self.cancelled or key in self.moved:
                continue
            day, note = original, ""
            if event.policy == "skip-holidays" and day in self.holidays:
                continue
            if event.policy == "next-workday":
                while not self.is_workday(day):
                    day += timedelta(days=1)
                if day != original:
                    note = f"from {original:%a %d %b}"
            if first <= day <= last:
                yield Occurrence(day, event.at, event.minutes, event.title, note)

    def agenda(self) -> list[Occurrence]:
        assert self.window is not None
        first, last = self.window
        found = [occ for event in self.events.values() for occ in self.expand(event)]
        for (title, original), (day, at) in self.moved.items():
            if first <= day <= last and (title, original) not in self.cancelled:
                event = self.events[title]
                base = Occurrence(
                    day, event.at, event.minutes, title,
                    f"moved from {original:%a %d %b}",
                )
                found.append(replace(base, at=at) if at else base)
        return sorted(found, key=attrgetter("order"))


def parse_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ScheduleError(f"bad date {text!r}") from None


def parse_time(text: str) -> time:
    try:
        parsed = time.fromisoformat(text)
    except ValueError:
        raise ScheduleError(f"bad time {text!r}") from None
    if len(text) != 5:
        raise ScheduleError(f"bad time {text!r}")
    return parsed


def parse_number(text: str) -> int:
    if not text.isdecimal() or not 1 <= int(text) <= 10_000:
        raise ScheduleError(f"bad number {text!r}")
    return int(text)


def parse_weekday(text: str) -> int:
    if text not in WEEKDAYS:
        raise ScheduleError(f"bad weekday {text!r}")
    return WEEKDAYS.index(text)


def take(words: deque[str], what: str) -> str:
    if not words:
        raise ScheduleError(f"missing {what}")
    return words.popleft()


def expect(words: deque[str], keyword: str) -> None:
    found = take(words, repr(keyword))
    if found != keyword:
        raise ScheduleError(f"expected {keyword!r}, not {found!r}")


def parse_rule(words: deque[str]) -> Rule:
    head = take(words, "rule")
    if head == "once":
        return Rule("once")
    if head != "every":
        raise ScheduleError(f"expected 'once' or 'every', not {head!r}")
    unit = take(words, "unit")
    interval = 1
    if unit.isdecimal():
        interval = parse_number(unit)
        unit = take(words, "unit")
    if not unit.endswith("s"):
        unit += "s"
    if unit not in ("days", "weeks", "months", "years"):
        raise ScheduleError(f"unknown unit {unit!r}")
    rule = Rule(unit, interval)
    if not words or words[0] != "on":
        return rule
    words.popleft()
    if unit == "weeks":
        names = take(words, "weekdays").split(",")
        return replace(rule, weekdays=tuple(sorted(set(map(parse_weekday, names)))))
    if unit != "months":
        raise ScheduleError(f"'on' cannot follow {unit}")
    which = take(words, "day")
    if which == "day":
        number = parse_number(take(words, "day of month"))
        if number > 31:
            raise ScheduleError(f"no month has day {number}")
        return replace(rule, month_day=number)
    if which not in ORDINALS:
        raise ScheduleError(f"unknown ordinal {which!r}")
    weekday = parse_weekday(take(words, "weekday"))
    return replace(rule, nth=(ORDINALS[which], weekday))


def parse_event(words: deque[str]) -> Event:
    title = take(words, "title")
    expect(words, "from")
    start = parse_date(take(words, "start date"))
    at, minutes = None, 0
    if words and words[0] == "at":
        words.popleft()
        at = parse_time(take(words, "time"))
        expect(words, "for")
        minutes = parse_number(take(words, "duration"))
        if at.hour * 60 + at.minute + minutes > 24 * 60:
            raise ScheduleError("event runs past midnight")
    event = Event(title, start, parse_rule(words), at, minutes)
    while words:
        match words.popleft():
            case "until" if event.until is None and event.limit is None:
                event = replace(event, until=parse_date(take(words, "end date")))
                if event.until < start:
                    raise ScheduleError("ends before it starts")
            case "count" if event.until is None and event.limit is None:
                event = replace(event, limit=parse_number(take(words, "count")))
            case ("skip-holidays" | "next-workday") as policy if not event.policy:
                event = replace(event, policy=policy)
            case other:
                raise ScheduleError(f"unexpected {other!r}")
    return event


def apply(cal: Calendar, words: deque[str]) -> None:
    def existing() -> tuple[str, date]:
        title = take(words, "title")
        if title not in cal.events:
            raise ScheduleError(f"no event {title!r}")
        day = parse_date(take(words, "date"))
        if not cal.occurs(cal.events[title], day):
            raise ScheduleError(f"{title!r} does not fall on {day}")
        return title, day

    def finished() -> None:
        if words:
            raise ScheduleError(f"unexpected {words[0]!r}")

    match take(words, "statement"):
        case "window":
            first = parse_date(take(words, "first date"))
            last = parse_date(take(words, "last date"))
            finished()
            if not timedelta(0) <= last - first <= MAX_WINDOW:
                raise ScheduleError("window must run forwards, at most two years")
            cal.window = first, last
        case "holiday":
            day = parse_date(take(words, "date"))
            cal.holidays[day] = " ".join(words) or "holiday"
        case "event":
            event = parse_event(words)
            if event.title in cal.events:
                raise ScheduleError(f"event {event.title!r} already defined")
            cal.events[event.title] = event
        case "cancel":
            key = existing()
            finished()
            cal.cancelled.add(key)
        case "move":
            key = existing()
            expect(words, "to")
            day = parse_date(take(words, "new date"))
            at = parse_time(words.popleft()) if words else None
            finished()
            if at and cal.events[key[0]].at is None:
                raise ScheduleError("an all-day event cannot take a time")
            cal.moved[key] = day, at
        case other:
            raise ScheduleError(f"unknown statement {other!r}")


def split_line(line: str) -> deque[str]:
    words = line.split()
    # A holiday name is free text, so apostrophes in it are not quotes.
    if words[0] == "holiday":
        return deque(words)
    try:
        return deque(shlex.split(line))
    except ValueError:
        raise ScheduleError("unbalanced quotes") from None


def clashes(entries: Iterable[Occurrence]) -> Iterator[str]:
    timed = (entry for entry in entries if entry.at is not None)
    for day, group in groupby(timed, key=attrgetter("day")):
        for first, second in combinations(group, 2):
            (start_a, end_a), (start_b, end_b) = first.span, second.span
            overlap = min(end_a, end_b) - max(start_a, start_b)
            if overlap > 0:
                yield f"  {day}  {first.title} / {second.title} ({overlap} min)"


def render(cal: Calendar) -> Iterator[str]:
    assert cal.window is not None
    first, last = cal.window
    entries = cal.agenda()
    yield f"Agenda {first} to {last}"
    by_day = {day: list(g) for day, g in groupby(entries, key=attrgetter("day"))}
    holidays = {day for day in cal.holidays if first <= day <= last}
    month = None
    for day in sorted(holidays | by_day.keys()):
        if (day.year, day.month) != month:
            month = day.year, day.month
            yield f"\n{day:%B %Y}"
        name = f"  * {cal.holidays[day]}" if day in cal.holidays else ""
        yield f"  {day:%a %d}{name}"
        for entry in by_day.get(day, []):
            when = f"{entry.at:%H:%M} {entry.minutes:>3}m" if entry.at else "all day   "
            note = f"  ({entry.note})" if entry.note else ""
            yield f"      {when}  {entry.title}{note}"
    yield "\nClashes"
    yield from list(clashes(entries)) or ["  none"]
    totals = Counter(entry.title for entry in entries)
    yield "\nTotals"
    for title in cal.events:
        yield f"  {totals[title]:>3}  {title}"


def main() -> None:
    cal = Calendar()
    for number, line in enumerate(sys.stdin, 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            apply(cal, split_line(line))
        except ScheduleError as error:
            print(f"line {number}: {error}")
    if cal.window is None:
        print("No window given, so there is nothing to show.")
        return
    print("\n".join(render(cal)))


if __name__ == "__main__":
    main()
