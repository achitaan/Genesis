"""Simulate a scheduler for jobs with dependencies, retries and timeouts.

The input declares workers, jobs and scripted failures, then runs the plan on
a virtual clock:

    pool NAME SLOTS
    job NAME DURATION [pool=P] [after=A,B] [needs=always] [retries=N]
        [backoff=fixed:N|linear:N|double:N] [timeout=N] [priority=N] [at=TIME]
    fail JOB ATTEMPTS|always          (a job fails at the end of an attempt)
    slow JOB ATTEMPT DURATION         (one attempt takes a different time)
    cancel JOB TIME
    plan | run [until=TIME] | report | reset

A job declared on one line may be continued with a trailing backslash.
"""

from __future__ import annotations

import heapq
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from enum import Enum, IntEnum, auto
from graphlib import CycleError, TopologicalSorter
from itertools import count

DEFAULT_POOL = "main"
ALWAYS = sys.maxsize


class SchedulerError(Exception):
    """The input asks for something the scheduler cannot do."""


# --------------------------------------------------------------------------
# Model


class State(Enum):
    WAITING = auto()
    RUNNING = auto()
    BACKOFF = auto()
    SUCCEEDED = auto()
    FAILED = auto()
    SKIPPED = auto()
    CANCELLED = auto()

    @property
    def finished(self) -> bool:
        return self not in (State.WAITING, State.RUNNING, State.BACKOFF)


@dataclass(frozen=True)
class Backoff:
    """Delay before the next attempt as a function of failed attempts."""

    kind: str = "fixed"
    base: int = 1

    STRATEGIES = {
        "fixed": lambda base, failures: base,
        "linear": lambda base, failures: base * failures,
        "double": lambda base, failures: base * 2 ** (failures - 1),
    }

    @classmethod
    def parse(cls, text: str) -> Backoff:
        kind, _, base = text.partition(":")
        if kind not in cls.STRATEGIES:
            raise SchedulerError(f"unknown backoff '{kind}'")
        return cls(kind, natural(base, "backoff"))

    def delay(self, failures: int) -> int:
        return self.STRATEGIES[self.kind](self.base, failures)


@dataclass(frozen=True)
class Job:
    name: str
    duration: int
    pool: str = DEFAULT_POOL
    after: tuple[str, ...] = ()
    needs_success: bool = True
    retries: int = 0
    backoff: Backoff = Backoff()
    timeout: int | None = None
    priority: int = 0
    earliest: int = 0


@dataclass
class Script:
    """What the simulated world does to one job."""

    failures: int = 0
    durations: dict[int, int] = field(default_factory=dict)
    cancel_at: int | None = None


@dataclass
class Run:
    """Mutable progress of one job during a simulation."""

    job: Job
    state: State = State.WAITING
    attempts: int = 0
    started: int | None = None
    ended: int | None = None
    busy: int = 0
    attempt_started: int = 0


@dataclass
class Workload:
    pools: dict[str, int] = field(default_factory=lambda: {DEFAULT_POOL: 1})
    jobs: dict[str, Job] = field(default_factory=dict)
    scripts: defaultdict[str, Script] = field(
        default_factory=lambda: defaultdict(Script))

    def job(self, name: str) -> Job:
        if name not in self.jobs:
            raise SchedulerError(f"no job named {name}")
        return self.jobs[name]

    def stages(self) -> list[list[str]]:
        """Group jobs into waves that could run side by side."""
        for job in self.jobs.values():
            for name in job.after:
                if name not in self.jobs:
                    raise SchedulerError(f"job {job.name} depends on unknown job {name}")
        sorter = TopologicalSorter({job.name: job.after for job in self.jobs.values()})
        try:
            sorter.prepare()
        except CycleError as error:
            raise SchedulerError(f"dependency cycle: {' -> '.join(error.args[1])}") from None
        waves = []
        while sorter.is_active():
            wave = sorted(sorter.get_ready())
            waves.append(wave)
            sorter.done(*wave)
        return waves

    def critical_path(self) -> tuple[int, list[str]]:
        """Longest chain of durations, ignoring slots, retries and scripts."""
        best: dict[str, tuple[int, list[str]]] = {}
        for name in (name for wave in self.stages() for name in wave):
            job = self.jobs[name]
            length, path = max((best[d] for d in job.after), default=(0, []))
            start = max(length, job.earliest)
            best[name] = (start + job.duration, [*path, name])
        return max(best.values(), default=(0, []))


# --------------------------------------------------------------------------
# Simulation


class EventKind(IntEnum):
    """At equal times, events are handled in this order."""

    FINISH = 0
    CANCEL = 1
    WAKE = 2


@dataclass(frozen=True, order=True)
class Event:
    time: int
    kind: EventKind
    sequence: int
    job: str = field(compare=False)
    attempt: int = field(default=0, compare=False)


class Simulation:
    """Discrete-event run of a workload; ``steps`` yields the log lines."""

    def __init__(self, workload: Workload) -> None:
        self.workload = workload
        self.order = [name for wave in workload.stages() for name in wave]
        self.runs = {name: Run(workload.jobs[name]) for name in self.order}
        self.free = dict(workload.pools)
        self.clock = 0
        self._queue: list[Event] = []
        self._sequence = count()
        for name, run in self.runs.items():
            if run.job.earliest:
                self._schedule(run.job.earliest, EventKind.WAKE, name)
            cancel_at = workload.scripts[name].cancel_at
            if cancel_at is not None:
                self._schedule(cancel_at, EventKind.CANCEL, name)

    def _schedule(self, time: int, kind: EventKind, name: str, attempt: int = 0) -> None:
        heapq.heappush(self._queue, Event(time, kind, next(self._sequence), name, attempt))

    def steps(self, until: int | None = None) -> Iterator[str]:
        yield from self._dispatch()
        while self._queue and not all(run.state.finished for run in self.runs.values()):
            if until is not None and self._queue[0].time > until:
                self.clock = until
                yield self._log("stopped by the time limit")
                return
            now = self._queue[0].time
            self.clock = now
            while self._queue and self._queue[0].time == now:
                yield from self._handle(heapq.heappop(self._queue))
            yield from self._dispatch()

    def _log(self, message: str) -> str:
        return f"t={self.clock:<4} {message}"

    def _handle(self, event: Event) -> Iterator[str]:
        run = self.runs[event.job]
        match event.kind:
            case EventKind.FINISH:
                if run.state is State.RUNNING and run.attempts == event.attempt:
                    yield from self._finish_attempt(run)
            case EventKind.CANCEL if not run.state.finished:
                if run.state is State.RUNNING:
                    self._release(run)
                yield self._close(run, State.CANCELLED, "cancelled")
            case EventKind.WAKE if run.state is State.BACKOFF:
                run.state = State.WAITING

    def _dispatch(self) -> Iterator[str]:
        """Skip hopeless jobs, then fill free slots by priority."""
        for name in self.order:  # dependency order lets skips cascade
            run = self.runs[name]
            if run.state is State.WAITING and (culprit := self._broken_dependency(run.job)):
                yield self._close(run, State.SKIPPED, f"skipped because of {culprit}")
        ready = [run for run in self.runs.values() if self._is_ready(run)]
        for run in sorted(ready, key=lambda r: (-r.job.priority, r.job.name)):
            if self.free[run.job.pool]:
                yield self._start(run)

    def _broken_dependency(self, job: Job) -> str | None:
        if not job.needs_success:
            return None
        broken = (name for name in job.after
                  if self.runs[name].state.finished
                  and self.runs[name].state is not State.SUCCEEDED)
        return next(broken, None)

    def _is_ready(self, run: Run) -> bool:
        return (run.state is State.WAITING and run.job.earliest <= self.clock
                and all(self.runs[name].state.finished for name in run.job.after))

    def _effective_duration(self, run: Run) -> int:
        script = self.workload.scripts[run.job.name]
        return script.durations.get(run.attempts, run.job.duration)

    def _start(self, run: Run) -> str:
        job = run.job
        self.free[job.pool] -= 1
        run.state = State.RUNNING
        run.attempts += 1
        run.attempt_started = self.clock
        if run.started is None:
            run.started = self.clock
        length = self._effective_duration(run)
        if job.timeout is not None:
            length = min(length, job.timeout)
        self._schedule(self.clock + length, EventKind.FINISH, job.name, run.attempts)
        attempt = f" attempt {run.attempts}" if run.attempts > 1 else ""
        return self._log(f"{job.name} starts{attempt} on {job.pool}")

    def _release(self, run: Run) -> None:
        self.free[run.job.pool] += 1
        run.busy += self.clock - run.attempt_started

    def _finish_attempt(self, run: Run) -> Iterator[str]:
        self._release(run)
        job = run.job
        if job.timeout is not None and self._effective_duration(run) > job.timeout:
            problem = f"timed out after {job.timeout}"
        elif run.attempts <= self.workload.scripts[job.name].failures:
            problem = "failed"
        else:
            yield self._close(run, State.SUCCEEDED, "succeeded")
            return
        if run.attempts > job.retries:
            yield self._close(run, State.FAILED, f"{problem}, giving up")
            return
        delay = job.backoff.delay(run.attempts)
        run.state = State.BACKOFF
        self._schedule(self.clock + delay, EventKind.WAKE, job.name)
        yield self._log(f"{job.name} {problem}, retry in {delay}")

    def _close(self, run: Run, state: State, message: str) -> str:
        run.state = state
        run.ended = self.clock
        return self._log(f"{run.job.name} {message}")

    def report(self) -> Iterator[str]:
        yield f"{'job':<12}{'state':<11}{'tries':>5}{'start':>7}{'end':>6}{'busy':>6}"
        busy: Counter[str] = Counter()
        for name, run in sorted(self.runs.items()):
            start, end = ("-" if t is None else t for t in (run.started, run.ended))
            yield (f"{name:<12}{run.state.name.lower():<11}{run.attempts:>5}"
                   f"{start:>7}{end:>6}{run.busy:>6}")
            busy[run.job.pool] += run.busy
        for pool, slots in sorted(self.workload.pools.items()):
            capacity = slots * self.clock
            share = 100 * busy[pool] // capacity if capacity else 0
            yield f"pool {pool}: {busy[pool]} of {capacity} slot units used ({share}%)"
        states = Counter(run.state.name.lower() for run in self.runs.values())
        yield "totals: " + ", ".join(f"{n} {state}" for state, n in sorted(states.items()))


# --------------------------------------------------------------------------
# Input language


def natural(text: str, what: str, minimum: int = 0) -> int:
    if not text.isdecimal() or int(text) < minimum:
        raise SchedulerError(f"{what} must be a whole number of at least {minimum}, got '{text}'")
    return int(text)


def split_options(words: list[str], allowed: set[str]) -> dict[str, str]:
    options: dict[str, str] = {}
    for word in words:
        key, separator, value = word.partition("=")
        if not separator or key not in allowed:
            raise SchedulerError(f"unexpected option '{word}'")
        if key in options:
            raise SchedulerError(f"option '{key}' given twice")
        options[key] = value
    return options


def parse_job(name: str, duration: str, words: list[str]) -> Job:
    """Build a job, translating each option with its own converter."""
    converters: dict[str, tuple[str, Callable[[str], object]]] = {
        "pool": ("pool", str),
        "after": ("after", lambda text: tuple(dict.fromkeys(filter(None, text.split(","))))),
        "needs": ("needs_success", parse_needs),
        "retries": ("retries", lambda text: natural(text, "retries")),
        "backoff": ("backoff", Backoff.parse),
        "timeout": ("timeout", lambda text: natural(text, "timeout", 1)),
        "priority": ("priority", lambda text: natural(text, "priority")),
        "at": ("earliest", lambda text: natural(text, "start time")),
    }
    if not re.fullmatch(r"[A-Za-z][\w-]*", name):
        raise SchedulerError(f"'{name}' is not a valid job name")
    fields = {}
    for key, value in split_options(words, set(converters)).items():
        attribute, convert = converters[key]
        fields[attribute] = convert(value)
    return Job(name, natural(duration, "duration", 1), **fields)


def parse_needs(text: str) -> bool:
    try:
        return {"success": True, "always": False}[text]
    except KeyError:
        raise SchedulerError(f"needs must be success or always, got '{text}'") from None


class Interpreter:
    def __init__(self) -> None:
        self.workload = Workload()
        self.last: Simulation | None = None

    def execute(self, words: list[str]) -> Iterator[str]:
        workload = self.workload
        match words:
            case ["pool", name, slots]:
                workload.pools[name] = natural(slots, "slots", 1)
            case ["job", name, duration, *options]:
                if name in workload.jobs:
                    raise SchedulerError(f"job {name} already exists")
                job = parse_job(name, duration, options)
                if job.pool not in workload.pools:
                    raise SchedulerError(f"no pool named {job.pool}")
                workload.jobs[name] = job
            case ["fail", name, attempts]:
                script = workload.scripts[workload.job(name).name]
                script.failures = (
                    ALWAYS if attempts == "always" else natural(attempts, "attempts"))
            case ["slow", name, attempt, duration]:
                script = workload.scripts[workload.job(name).name]
                script.durations[natural(attempt, "attempt", 1)] = natural(
                    duration, "duration", 1)
            case ["cancel", name, time]:
                workload.scripts[workload.job(name).name].cancel_at = natural(time, "time")
            case ["plan"]:
                for number, wave in enumerate(workload.stages(), start=1):
                    yield f"stage {number}: {' '.join(wave)}"
                length, path = workload.critical_path()
                yield f"critical path {length}: {' > '.join(path)}"
            case ["run", *options]:
                limit = split_options(options, {"until"}).get("until")
                until = None if limit is None else natural(limit, "until")
                self.last = Simulation(workload)
                yield from self.last.steps(until)
            case ["report"]:
                if self.last is None:
                    raise SchedulerError("nothing has run yet")
                yield from self.last.report()
            case ["reset"]:
                self.__init__()
                yield "workload cleared"
            case [verb, *_]:
                raise SchedulerError(f"cannot understand '{verb}' command")


def main() -> None:
    interpreter = Interpreter()
    source = re.sub(r"\\\n\s*", " ", sys.stdin.read())
    for line in source.splitlines():
        words = line.partition("#")[0].split()
        if not words:
            continue
        print(">", *words)
        try:
            for output in interpreter.execute(words):
                print("  " + output)
        except SchedulerError as error:
            print(f"  error: {error}")


if __name__ == "__main__":
    main()
