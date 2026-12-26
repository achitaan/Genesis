"""Plan cron-style jobs on a simulated clock.

    at YYYY-MM-DD HH:MM              set the clock
    job NAME MIN HOUR DAY MONTH WDAY define a job; fields accept * , - and /STEP
    job NAME @hourly|@daily|...      the same, using a shortcut
    drop NAME                        remove a job
    holiday YYYY-MM-DD               no job runs on this date
    next NAME [COUNT]                upcoming run times of one job
    agenda HOURS                     every run in the coming hours
    clashes HOURS                    minutes in which several jobs start
    explain NAME                     the values each field allows
"""

import calendar
import heapq
import itertools
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

MONTHS = [name.lower() for name in calendar.month_abbr[1:]]
WEEKDAYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"]
SEARCH_YEARS = 9  # long enough to reach any 29 February
MAX_HOURS = 24 * 31

SHORTCUTS = {
    "@hourly": "0 * * * *",
    "@daily": "0 0 * * *",
    "@weekly": "0 0 * * 0",
    "@monthly": "0 0 1 * *",
    "@yearly": "0 0 1 1 *",
}


@dataclass(frozen=True)
class FieldSpec:
    label: str
    low: int
    high: int
    names: tuple[str, ...] = ()

    def number(self, text: str) -> int:
        if text.lower() in self.names:
            return self.low + self.names.index(text.lower())
        if not text.isdecimal():
            raise ValueError(f"{self.label}: '{text}' is not a value")
        value = int(text)
        if not self.low <= value <= self.high:
            raise ValueError(f"{self.label}: {value} is not in {self.low}-{self.high}")
        return value

    def parse(self, text: str) -> frozenset[int]:
        return frozenset(itertools.chain.from_iterable(map(self._part, text.split(","))))

    def _part(self, text: str) -> range:
        span, slash, step_text = text.partition("/")
        if slash and (not step_text.isdecimal() or int(step_text) == 0):
            raise ValueError(f"{self.label}: bad step '{step_text}'")
        step = int(step_text) if slash else 1
        if span == "*":
            low, high = self.low, self.high
        elif "-" in span:
            low, high = map(self.number, span.split("-", 1))
            if low > high:
                raise ValueError(f"{self.label}: range '{span}' runs backwards")
        else:
            low = self.number(span)
            high = self.high if slash else low
        return range(low, high + 1, step)

    def describe(self, values: frozenset[int]) -> str:
        if len(values) == self.high - self.low + 1:
            return "any"
        return ", ".join(
            self.names[value - self.low] if self.names else str(value) for value in sorted(values)
        )


FIELDS = (
    FieldSpec("minute", 0, 59),
    FieldSpec("hour", 0, 23),
    FieldSpec("day", 1, 31),
    FieldSpec("month", 1, 12, tuple(MONTHS)),
    FieldSpec("weekday", 0, 6, tuple(WEEKDAYS)),
)


@dataclass(frozen=True)
class Schedule:
    minutes: frozenset[int]
    hours: frozenset[int]
    days: frozenset[int]
    months: frozenset[int]
    weekdays: frozenset[int]
    either_day: bool  # both day fields restricted: matching one of them is enough

    @classmethod
    def parse(cls, text: str) -> "Schedule":
        if text.startswith("@"):
            if text not in SHORTCUTS:
                raise ValueError(f"unknown shortcut '{text}'")
            text = SHORTCUTS[text]
        parts = text.split()
        if len(parts) != len(FIELDS):
            raise ValueError(f"a schedule has {len(FIELDS)} fields, got {len(parts)}")
        values = [spec.parse(part) for spec, part in zip(FIELDS, parts)]
        either = not parts[2].startswith("*") and not parts[4].startswith("*")
        return cls(*values, either_day=either)

    def allows_date(self, day: date) -> bool:
        if day.month not in self.months:
            return False
        by_day = day.day in self.days
        by_weekday = day.isoweekday() % 7 in self.weekdays
        return (by_day or by_weekday) if self.either_day else (by_day and by_weekday)

    def runs_after(self, start: datetime, holidays: set[date]) -> Iterator[datetime]:
        """Yield run times later than start, in order."""
        times = list(itertools.product(sorted(self.hours), sorted(self.minutes)))
        for offset in range(SEARCH_YEARS * 366):
            day = start.date() + timedelta(days=offset)
            if day in holidays or not self.allows_date(day):
                continue
            for hour, minute in times:
                moment = datetime(day.year, day.month, day.day, hour, minute)
                if moment > start:
                    yield moment

    def explain(self) -> Iterator[str]:
        groups = (self.minutes, self.hours, self.days, self.months, self.weekdays)
        for spec, values in zip(FIELDS, groups):
            yield f"{spec.label:<8} {spec.describe(values)}"
        if self.either_day:
            yield "runs when either the day or the weekday matches"


@dataclass
class Planner:
    now: datetime = datetime(2025, 1, 1)
    jobs: dict[str, Schedule] = field(default_factory=dict)
    holidays: set[date] = field(default_factory=set)

    def job(self, name: str) -> Schedule:
        if name not in self.jobs:
            raise ValueError(f"no job named '{name}'")
        return self.jobs[name]

    def upcoming(self, hours: int) -> Iterator[tuple[datetime, str]]:
        """All runs in the window, merged across jobs in time order."""
        def runs_of(name: str, schedule: Schedule) -> Iterator[tuple[datetime, str]]:
            for moment in schedule.runs_after(self.now, self.holidays):
                yield moment, name

        end = self.now + timedelta(hours=hours)
        merged = heapq.merge(*(runs_of(name, plan) for name, plan in self.jobs.items()))
        return itertools.takewhile(lambda run: run[0] <= end, merged)


def stamp(moment: datetime) -> str:
    weekday = WEEKDAYS[moment.isoweekday() % 7]
    return f"{weekday} {moment:%Y-%m-%d %H:%M}"


def positive(text: str, limit: int) -> int:
    if not text.isdecimal() or not 1 <= int(text) <= limit:
        raise ValueError(f"expected a number from 1 to {limit}, got '{text}'")
    return int(text)


def parse_date(text: str) -> date:
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"'{text}' is not a valid date") from None


def show_next(planner: Planner, name: str, count: int) -> None:
    schedule = planner.job(name)
    print(f"next {count} of {name} after {stamp(planner.now)}")
    runs = list(itertools.islice(schedule.runs_after(planner.now, planner.holidays), count))
    for moment in runs:
        print(f"  {stamp(moment)}")
    if len(runs) < count:
        print(f"  no more runs within {SEARCH_YEARS} years")


def show_agenda(planner: Planner, hours: int) -> None:
    print(f"agenda for {hours} hours from {stamp(planner.now)}")
    empty = True
    for day, runs in itertools.groupby(planner.upcoming(hours), key=lambda run: run[0].date()):
        empty = False
        print(f"  {day}")
        for moment, group in itertools.groupby(runs, key=lambda run: run[0]):
            print(f"    {moment:%H:%M}  {', '.join(name for _, name in group)}")
    if empty:
        print("  nothing scheduled")


def show_clashes(planner: Planner, hours: int) -> None:
    print(f"clashes in {hours} hours from {stamp(planner.now)}")
    total = 0
    for moment, runs in itertools.groupby(planner.upcoming(hours), key=lambda run: run[0]):
        names = [name for _, name in runs]
        if len(names) > 1:
            total += 1
            print(f"  {stamp(moment)}  {' + '.join(names)}")
    print(f"  {total} found")


def execute(planner: Planner, words: list[str]) -> None:
    match words:
        case ["at", day, time]:
            try:
                clock = datetime.strptime(time, "%H:%M").time()
            except ValueError:
                raise ValueError(f"'{time}' is not a valid time") from None
            moment = datetime.combine(parse_date(day), clock)
            if not 1900 <= moment.year <= 2900:
                raise ValueError("the year must be from 1900 to 2900")
            planner.now = moment
        case ["job", name, _, *_]:
            if name in planner.jobs:
                raise ValueError(f"job '{name}' already exists")
            planner.jobs[name] = Schedule.parse(" ".join(words[2:]))
        case ["drop", name]:
            planner.job(name)
            del planner.jobs[name]
        case ["holiday", day]:
            planner.holidays.add(parse_date(day))
        case ["next", name]:
            show_next(planner, name, 1)
        case ["next", name, count]:
            show_next(planner, name, positive(count, 100))
        case ["agenda", hours]:
            show_agenda(planner, positive(hours, MAX_HOURS))
        case ["clashes", hours]:
            show_clashes(planner, positive(hours, MAX_HOURS))
        case ["explain", name]:
            schedule = planner.job(name)
            print(f"job {name}")
            for line in schedule.explain():
                print(f"  {line}")
        case [command, *_]:
            raise ValueError(f"cannot understand '{command}' command")


def main() -> None:
    planner = Planner()
    for number, line in enumerate(sys.stdin, start=1):
        words = line.partition("#")[0].split()
        if not words:
            continue
        try:
            execute(planner, words)
        except ValueError as error:
            print(f"line {number}: error: {error}")


if __name__ == "__main__":
    main()
