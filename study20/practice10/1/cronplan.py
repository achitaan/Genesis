"""Cron planner.

Reads cron job definitions and planning questions from stdin and answers them
against a simulated calendar.

Commands:
    job NAME "MIN HOUR DOM MON DOW" [duration=30m] [host=NAME] [after=NAME]
    blackout FROM TO            suppress runs that would start in [FROM, TO)
    clock WHEN                  set the simulated current time
    next NAME COUNT             the next runs after the clock
    agenda FROM TO              every run in [FROM, TO), in time order
    clashes FROM TO             overlapping runs on the same host
    explain NAME                describe a schedule in words
    load DATE                   busy minutes per host and hour for one day

Times are written YYYY-MM-DDTHH:MM.  Fields accept *, lists, ranges and steps,
and month and weekday names.  The shorthands @hourly, @daily, @weekly and
@monthly are accepted in place of the five fields.  A job with after=OTHER
must not start while OTHER runs; such starts are flagged in the agenda.
"""

import calendar
import heapq
import re
import shlex
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from datetime import date, datetime, time, timedelta
from itertools import islice, takewhile
from typing import NamedTuple

MINUTE = timedelta(minutes=1)
DAY = timedelta(days=1)
HORIZON_DAYS = 366 * 5
MAX_WINDOW = timedelta(days=62)

SHORTHANDS = {
    "@hourly": "0 * * * *",
    "@daily": "0 0 * * *",
    "@weekly": "0 0 * * sun",
    "@monthly": "0 0 1 * *",
}
MONTH_NAMES = {name.lower(): i for i, name in enumerate(calendar.month_abbr) if name}
# Cron counts weekdays from Sunday, the calendar module from Monday.
DAY_NAMES = {name.lower(): (i + 1) % 7 for i, name in enumerate(calendar.day_abbr)}


class PlanError(ValueError):
    """Bad input, reported with its line number."""


class FieldSpec(NamedTuple):
    label: str
    low: int
    high: int
    names: dict[str, int]


FIELD_SPECS = (
    FieldSpec("minute", 0, 59, {}),
    FieldSpec("hour", 0, 23, {}),
    FieldSpec("day", 1, 31, {}),
    FieldSpec("month", 1, 12, MONTH_NAMES),
    FieldSpec("weekday", 0, 7, DAY_NAMES),
)


class Field(NamedTuple):
    """The values one cron field accepts."""

    text: str
    values: frozenset[int]

    @property
    def is_wildcard(self) -> bool:
        return self.text.startswith("*")


def parse_field(text: str, spec: FieldSpec) -> Field:
    values: set[int] = set()
    for part in text.lower().split(","):
        values.update(expand_part(part, spec))
    if spec.label == "weekday" and 7 in values:
        values = values - {7} | {0}
    return Field(text, frozenset(values))


def expand_part(part: str, spec: FieldSpec) -> range:
    body, slash, step_text = part.partition("/")
    step = 1
    if slash:
        if not step_text.isdecimal() or int(step_text) == 0:
            raise PlanError(f"bad step '{step_text}' in {spec.label} field")
        step = int(step_text)
    if body == "*":
        high = 6 if spec.label == "weekday" else spec.high
        return range(spec.low, high + 1, step)
    first, dash, last = body.partition("-")
    low = parse_field_value(first, spec)
    if dash:
        high = parse_field_value(last, spec)
    else:
        high = spec.high if slash else low
    if low > high:
        raise PlanError(f"empty range '{body}' in {spec.label} field")
    return range(low, high + 1, step)


def parse_field_value(text: str, spec: FieldSpec) -> int:
    if text in spec.names:
        return spec.names[text]
    if not text.isdecimal():
        raise PlanError(f"bad value '{text}' in {spec.label} field")
    value = int(text)
    if not spec.low <= value <= spec.high:
        raise PlanError(
            f"{spec.label} {value} is outside {spec.low}-{spec.high}"
        )
    return value


class Schedule(NamedTuple):
    minute: Field
    hour: Field
    day: Field
    month: Field
    weekday: Field

    @classmethod
    def parse(cls, text: str) -> "Schedule":
        fields = SHORTHANDS.get(text, text).split()
        if len(fields) != len(FIELD_SPECS):
            raise PlanError(f"expected 5 schedule fields, got {len(fields)}")
        return cls(*map(parse_field, fields, FIELD_SPECS))

    def matches_date(self, day: date) -> bool:
        if day.month not in self.month.values:
            return False
        day_ok = day.day in self.day.values
        weekday_ok = day.isoweekday() % 7 in self.weekday.values
        # Classic cron: when both day fields are restricted, either may match.
        if self.day.is_wildcard or self.weekday.is_wildcard:
            return day_ok and weekday_ok
        return day_ok or weekday_ok

    def runs_from(self, start: datetime) -> Iterator[datetime]:
        """Yield start times at or after the given moment, up to the horizon."""
        for offset in range(HORIZON_DAYS):
            day = start.date() + offset * DAY
            if not self.matches_date(day):
                continue
            for hour in sorted(self.hour.values):
                for minute in sorted(self.minute.values):
                    moment = datetime.combine(day, time(hour, minute))
                    if moment >= start:
                        yield moment

    def describe(self) -> str:
        phrases = [self._describe_time()]
        restrictions = []
        if not self.day.is_wildcard:
            restrictions.append("on day " + join_numbers(self.day.values))
        if not self.weekday.is_wildcard:
            names = [calendar.day_name[(n - 1) % 7] for n in sorted(self.weekday.values)]
            restrictions.append("on " + ", ".join(names))
        phrases.append(" or ".join(restrictions) or "every day")
        if len(self.month.values) < 12:
            names = [calendar.month_name[n] for n in sorted(self.month.values)]
            phrases.append("in " + ", ".join(names))
        return " ".join(phrases)

    def _describe_time(self) -> str:
        if len(self.minute.values) * len(self.hour.values) <= 4:
            times = [
                f"{hour:02}:{minute:02}"
                for hour in sorted(self.hour.values)
                for minute in sorted(self.minute.values)
            ]
            return "at " + ", ".join(times)
        minutes = f"at minute {join_numbers(self.minute.values)}"
        if len(self.minute.values) == 60:
            minutes = "every minute"
        if len(self.hour.values) == 24:
            return f"{minutes} of every hour"
        return f"{minutes} of hour {join_numbers(self.hour.values)}"


def join_numbers(values: Iterable[int]) -> str:
    """Render numbers as a compact list, folding runs of three or more."""
    groups: list[list[int]] = []
    for value in sorted(values):
        if groups and value == groups[-1][-1] + 1:
            groups[-1].append(value)
        else:
            groups.append([value])
    parts: list[str] = []
    for group in groups:
        if len(group) >= 3:
            parts.append(f"{group[0]}-{group[-1]}")
        else:
            parts.extend(map(str, group))
    return ",".join(parts)


class Job(NamedTuple):
    name: str
    schedule: Schedule
    duration: timedelta
    host: str
    after: str | None


class Run(NamedTuple):
    start: datetime
    name: str
    end: datetime
    host: str


class Window(NamedTuple):
    start: datetime
    end: datetime

    def __contains__(self, moment: object) -> bool:
        return isinstance(moment, datetime) and self.start <= moment < self.end


class Planner:
    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}
        self.blackouts: list[Window] = []
        self.now = datetime(2024, 1, 1)

    def add_job(self, job: Job) -> None:
        if job.name in self.jobs:
            raise PlanError(f"job {job.name} is already defined")
        if job.after is not None:
            self.job(job.after)
        self.jobs[job.name] = job

    def job(self, name: str) -> Job:
        try:
            return self.jobs[name]
        except KeyError:
            raise PlanError(f"no job named {name}") from None

    def runs(self, job: Job, start: datetime) -> Iterator[Run]:
        for moment in job.schedule.runs_from(start):
            if not any(moment in window for window in self.blackouts):
                yield Run(moment, job.name, moment + job.duration, job.host)

    def runs_between(self, window: Window) -> list[Run]:
        streams = (self.runs(job, window.start) for job in self.jobs.values())
        merged = heapq.merge(*(
            takewhile(lambda run: run.start < window.end, stream) for stream in streams
        ))
        return list(merged)

    def is_blocked(self, run: Run) -> bool:
        """Whether the job this one must follow is still running at its start."""
        after = self.jobs[run.name].after
        if after is None:
            return False
        earlier = self.jobs[after]
        candidates = self.runs(earlier, run.start - earlier.duration + MINUTE)
        first = next(candidates, None)
        return first is not None and first.start <= run.start

    def clashes(self, window: Window) -> Iterator[tuple[Run, Run]]:
        active: list[Run] = []
        for run in self.runs_between(window):
            active = [other for other in active if other.end > run.start]
            yield from ((other, run) for other in active if other.host == run.host)
            active.append(run)

    def hourly_load(self, day: date) -> dict[str, Counter[int]]:
        """Busy minutes per host and hour; overlapping runs add up."""
        midnight = datetime.combine(day, time())
        longest = max((job.duration for job in self.jobs.values()), default=DAY)
        load: dict[str, Counter[int]] = {}
        for run in self.runs_between(Window(midnight - longest, midnight + DAY)):
            hours = load.setdefault(run.host, Counter())
            moment = max(run.start, midnight)
            while moment < min(run.end, midnight + DAY):
                next_hour = moment.replace(minute=0) + timedelta(hours=1)
                stop = min(next_hour, run.end)
                hours[moment.hour] += (stop - moment) // MINUTE
                moment = stop
        return load


def parse_moment(text: str) -> datetime:
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M")
    except ValueError:
        raise PlanError(f"bad time '{text}'") from None


def parse_window(first: str, last: str) -> Window:
    window = Window(parse_moment(first), parse_moment(last))
    if window.end <= window.start:
        raise PlanError("window ends before it starts")
    if window.end - window.start > MAX_WINDOW:
        raise PlanError(f"window is longer than {MAX_WINDOW.days} days")
    return window


def parse_duration(text: str) -> timedelta:
    match = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?", text)
    if match is None or not text:
        raise PlanError(f"bad duration '{text}'")
    duration = timedelta(hours=int(match[1] or 0), minutes=int(match[2] or 0))
    if not MINUTE <= duration <= DAY:
        raise PlanError("duration must be between 1m and 24h")
    return duration


def show_moment(moment: datetime) -> str:
    return moment.strftime("%a %Y-%m-%d %H:%M")


def do_job(planner: Planner, name: str, schedule: str, *options: str) -> None:
    settings = {"duration": "10m", "host": "main", "after": ""}
    for option in options:
        key, equals, value = option.partition("=")
        if key not in settings or not equals or not value:
            raise PlanError(f"bad option '{option}'")
        settings[key] = value
    planner.add_job(Job(
        name,
        Schedule.parse(schedule),
        parse_duration(settings["duration"]),
        settings["host"],
        settings["after"] or None,
    ))


def do_blackout(planner: Planner, first: str, last: str) -> None:
    planner.blackouts.append(parse_window(first, last))


def do_clock(planner: Planner, when: str) -> None:
    planner.now = parse_moment(when)


def do_next(planner: Planner, name: str, count: str) -> None:
    if not count.isdecimal() or not 1 <= int(count) <= 50:
        raise PlanError(f"bad count '{count}'")
    runs = list(islice(planner.runs(planner.job(name), planner.now + MINUTE), int(count)))
    print(f"next {name} after {show_moment(planner.now)}")
    for run in runs:
        print(f"  {show_moment(run.start)}  (in {run.start - planner.now})")
    if not runs:
        print("  never")


def do_agenda(planner: Planner, first: str, last: str) -> None:
    runs = planner.runs_between(parse_window(first, last))
    print(f"agenda {first} to {last}: {len(runs)} runs")
    for run in runs:
        flag = ""
        if planner.is_blocked(run):
            flag = f"  WAITS FOR {planner.jobs[run.name].after}"
        print(f"  {show_moment(run.start)}-{run.end:%H:%M} {run.host}/{run.name}{flag}")


def do_clashes(planner: Planner, first: str, last: str) -> None:
    pairs = list(planner.clashes(parse_window(first, last)))
    print(f"clashes {first} to {last}: {len(pairs)}")
    for earlier, later in pairs:
        overlap = (min(earlier.end, later.end) - later.start) // MINUTE
        print(
            f"  {show_moment(later.start)} {later.host}: "
            f"{earlier.name} and {later.name} overlap {overlap}m"
        )


def do_explain(planner: Planner, name: str) -> None:
    job = planner.job(name)
    print(f"{name} runs {job.schedule.describe()}")


def do_load(planner: Planner, day: str) -> None:
    midnight = parse_moment(f"{day}T00:00")
    print(f"load {midnight:%a %Y-%m-%d}")
    for host, hours in sorted(planner.hourly_load(midnight.date()).items()):
        cells = " ".join(f"{hour:02}h={hours[hour]}" for hour in sorted(hours))
        print(f"  {host:<8} {hours.total():>4}m  {cells}")


HANDLERS: dict[str, tuple[Callable[..., None], int, int]] = {
    "job": (do_job, 2, 5),
    "blackout": (do_blackout, 2, 2),
    "clock": (do_clock, 1, 1),
    "next": (do_next, 2, 2),
    "agenda": (do_agenda, 2, 2),
    "clashes": (do_clashes, 2, 2),
    "explain": (do_explain, 1, 1),
    "load": (do_load, 1, 1),
}


def run_line(planner: Planner, line: str) -> None:
    try:
        words = shlex.split(line, comments=True)
    except ValueError as error:
        raise PlanError(str(error).lower()) from None
    if not words:
        return
    command, *arguments = words
    if command not in HANDLERS:
        raise PlanError(f"unknown command '{command}'")
    handler, fewest, most = HANDLERS[command]
    if not fewest <= len(arguments) <= most:
        raise PlanError(f"wrong number of arguments for {command}")
    handler(planner, *arguments)


def main() -> None:
    planner = Planner()
    for number, line in enumerate(sys.stdin, start=1):
        try:
            run_line(planner, line)
        except PlanError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
