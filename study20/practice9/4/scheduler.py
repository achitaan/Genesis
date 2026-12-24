"""Project scheduler: critical path, resource levelling and Gantt charts.

Input sections are introduced by a header in square brackets:

    [resources]   name capacity
    [tasks]       id duration resource:units after=a,b due=N
    [run]         commands: cpm, level RULE, gantt, load NAME, why ID, compare
"""

from __future__ import annotations

import heapq
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter


class ScheduleError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Task:
    ident: str
    duration: int
    needs: tuple[tuple[str, int], ...] = ()
    after: tuple[str, ...] = ()
    due: int | None = None


@dataclass(slots=True)
class Window:
    """Earliest and latest times of one task in the unconstrained plan."""

    es: int = 0
    ef: int = 0
    ls: int = 0
    lf: int = 0

    @property
    def slack(self) -> int:
        return self.ls - self.es


@dataclass
class Plan:
    rule: str
    start: dict[str, int]
    tasks: dict[str, Task]

    def finish(self, ident: str) -> int:
        return self.start[ident] + self.tasks[ident].duration

    @property
    def makespan(self) -> int:
        return max((self.finish(t) for t in self.start), default=0)

    def lateness(self) -> list[tuple[str, int]]:
        return [
            (t.ident, self.finish(t.ident) - t.due)
            for t in self.tasks.values()
            if t.due is not None and self.finish(t.ident) > t.due
        ]

    def usage(self, resource: str) -> list[int]:
        profile = [0] * self.makespan
        for ident, begin in self.start.items():
            units = dict(self.tasks[ident].needs).get(resource, 0)
            for tick in range(begin, self.finish(ident)):
                profile[tick] += units
        return profile


PriorityRule = Callable[[Task, Window], tuple[int, ...]]

RULES: dict[str, PriorityRule] = {
    "slack": lambda task, win: (win.slack, win.es),
    "longest": lambda task, win: (-task.duration, win.ls),
    "shortest": lambda task, win: (task.duration, win.ls),
    "due": lambda task, win: (task.due if task.due is not None else 10**9, win.ls),
    "latest": lambda task, win: (win.lf, win.ls),
}


@dataclass
class Project:
    resources: dict[str, int] = field(default_factory=dict)
    tasks: dict[str, Task] = field(default_factory=dict)
    plans: dict[str, Plan] = field(default_factory=dict)
    _order: list[str] | None = None

    # ---- construction -------------------------------------------------

    def add_resource(self, fields: list[str]) -> None:
        match fields:
            case [name, capacity] if capacity.isdigit() and int(capacity) > 0:
                if name in self.resources:
                    raise ScheduleError(f"resource {name} declared twice")
                self.resources[name] = int(capacity)
            case _:
                raise ScheduleError("expected: NAME CAPACITY (positive)")

    def add_task(self, fields: list[str]) -> None:
        match fields:
            case [ident, raw_duration, *options]:
                pass
            case _:
                raise ScheduleError("expected: ID DURATION [options]")
        if ident in self.tasks:
            raise ScheduleError(f"task {ident} declared twice")
        duration = to_count(raw_duration, "duration")
        needs: dict[str, int] = {}
        after: tuple[str, ...] = ()
        due = None
        for option in options:
            if option.startswith("after="):
                after = tuple(dict.fromkeys(p for p in option[6:].split(",") if p))
            elif option.startswith("due="):
                due = to_count(option[4:], "due date")
            elif ":" in option:
                name, _, raw_units = option.partition(":")
                units = to_count(raw_units, "units")
                if name not in self.resources:
                    raise ScheduleError(f"unknown resource {name}")
                if units > self.resources[name]:
                    raise ScheduleError(
                        f"{ident} wants {units} {name}, only {self.resources[name]} exist")
                needs[name] = units
            else:
                raise ScheduleError(f"unrecognised option {option!r}")
        self.tasks[ident] = Task(ident, duration, tuple(needs.items()), after, due)
        self._order = None
        self.plans.clear()

    # ---- analysis -----------------------------------------------------

    def order(self) -> list[str]:
        if self._order is None:
            for task in self.tasks.values():
                for pred in task.after:
                    if pred not in self.tasks:
                        raise ScheduleError(f"{task.ident} depends on unknown task {pred}")
            graph = {t.ident: t.after for t in self.tasks.values()}
            try:
                self._order = list(TopologicalSorter(graph).static_order())
            except CycleError as exc:
                cycle = " -> ".join(exc.args[1])
                raise ScheduleError(f"dependency cycle: {cycle}") from None
        if not self._order:
            raise ScheduleError("no tasks defined")
        return self._order

    def successors(self) -> dict[str, list[str]]:
        result: dict[str, list[str]] = {t: [] for t in self.tasks}
        for task in self.tasks.values():
            for pred in task.after:
                result[pred].append(task.ident)
        return result

    def windows(self) -> dict[str, Window]:
        order = self.order()
        win = {t: Window() for t in order}
        for ident in order:
            task = self.tasks[ident]
            win[ident].es = max((win[p].ef for p in task.after), default=0)
            win[ident].ef = win[ident].es + task.duration
        horizon = max(w.ef for w in win.values())
        succ = self.successors()
        for ident in reversed(order):
            win[ident].lf = min((win[s].ls for s in succ[ident]), default=horizon)
            win[ident].ls = win[ident].lf - self.tasks[ident].duration
        return win

    def level(self, rule: str) -> Plan:
        """Serial schedule generation: start ready tasks as resources allow."""
        if rule not in RULES:
            raise ScheduleError(f"unknown rule {rule}; try {', '.join(sorted(RULES))}")
        win = self.windows()
        succ = self.successors()
        waiting = {t.ident: len(t.after) for t in self.tasks.values()}
        key = RULES[rule]

        def entry(ident: str) -> tuple[tuple[int, ...], str]:
            return key(self.tasks[ident], win[ident]), ident

        ready = [entry(t) for t, count in waiting.items() if count == 0]
        running: list[tuple[int, str]] = []
        free = dict(self.resources)
        start: dict[str, int] = {}
        clock = 0
        while ready or running:
            blocked = []
            heapq.heapify(ready)
            while ready:
                item = heapq.heappop(ready)
                task = self.tasks[item[1]]
                if all(free[r] >= n for r, n in task.needs):
                    for r, n in task.needs:
                        free[r] -= n
                    start[task.ident] = clock
                    heapq.heappush(running, (clock + task.duration, task.ident))
                else:
                    blocked.append(item)
            ready = blocked
            if not running:
                break
            clock = running[0][0]
            while running and running[0][0] == clock:
                _, done = heapq.heappop(running)
                for r, n in self.tasks[done].needs:
                    free[r] += n
                for follower in succ[done]:
                    waiting[follower] -= 1
                    if waiting[follower] == 0:
                        ready.append(entry(follower))
        plan = Plan(rule, start, dict(self.tasks))
        self.plans[rule] = plan
        return plan


def to_count(text: str, what: str) -> int:
    if not text.isdigit() or int(text) == 0:
        raise ScheduleError(f"{what} must be a positive integer, got {text!r}")
    return int(text)


def table(header: Iterable[str], rows: Iterable[Iterable[object]]) -> str:
    cells = [list(header)] + [[str(v) for v in row] for row in rows]
    widths = [max(map(len, column)) for column in zip(*cells)]
    return "\n".join(
        "  " + "  ".join(c.rjust(w) if i else c.ljust(w)
                         for i, (c, w) in enumerate(zip(row, widths)))
        for row in cells
    )


class Console:
    def __init__(self) -> None:
        self.project = Project()
        self.current: Plan | None = None

    def plan(self) -> Plan:
        if self.current is None:
            raise ScheduleError("run 'level RULE' first")
        return self.current

    def known(self, ident: str) -> Task:
        if ident not in self.project.tasks:
            raise ScheduleError(f"no task {ident}")
        return self.project.tasks[ident]

    def execute(self, words: list[str]) -> None:
        match words:
            case ["cpm"]:
                self.show_cpm()
            case ["level", rule]:
                self.current = self.project.level(rule)
                print(f"level {rule}: makespan {self.current.makespan}")
                late = self.current.lateness()
                if late:
                    print("  late: " + ", ".join(f"{t} by {d}" for t, d in late))
            case ["gantt"]:
                self.show_gantt()
            case ["load", name]:
                self.show_load(name)
            case ["why", ident]:
                self.explain(ident)
            case ["compare"]:
                self.compare()
            case _:
                raise ScheduleError(f"unknown command: {' '.join(words)}")

    def show_cpm(self) -> None:
        win = self.project.windows()
        print("critical path analysis")
        print(table(
            ["task", "ES", "EF", "LS", "LF", "slack"],
            ((t, w.es, w.ef, w.ls, w.lf, w.slack or "*") for t, w in win.items()),
        ))
        length = max(w.ef for w in win.values())
        critical = [t for t, w in win.items() if w.slack == 0]
        print(f"  length {length}; critical: {' '.join(critical)}")

    def show_gantt(self) -> None:
        plan = self.plan()
        span = plan.makespan
        scale = max(1, -(-span // 60))
        width = max(map(len, plan.tasks))
        print(f"gantt ({plan.rule}, one column = {scale})")
        for ident in sorted(plan.start, key=lambda t: (plan.start[t], t)):
            begin = plan.start[ident] // scale
            end = -(-plan.finish(ident) // scale)
            print(f"  {ident:<{width}} |{' ' * begin}{'=' * (end - begin)}")

    def show_load(self, name: str) -> None:
        plan = self.plan()
        if name not in self.project.resources:
            raise ScheduleError(f"unknown resource {name}")
        profile = plan.usage(name)
        capacity = self.project.resources[name]
        busy = sum(profile) / (capacity * len(profile))
        digits = "".join("." if v == 0 else format(min(v, 35), "x") for v in profile)
        print(f"load {name}/{capacity}: {digits}  ({busy:.0%} used, peak {max(profile)})")

    def explain(self, ident: str) -> None:
        """Say what held a task back in the current plan."""
        task = self.known(ident)
        plan = self.plan()
        begin = plan.start[ident]
        earliest = max((plan.finish(p) for p in task.after), default=0)
        if begin == 0:
            reason = "starts immediately"
        elif begin == earliest:
            holders = [p for p in task.after if plan.finish(p) == begin]
            reason = f"waits for {', '.join(holders)}"
        else:
            wanted = dict(task.needs)
            rivals = sorted(
                other for other, s in plan.start.items()
                if other != ident and s < begin <= plan.finish(other)
                and wanted.keys() & dict(plan.tasks[other].needs).keys()
            )
            reason = f"ready at {earliest} but resources held by {', '.join(rivals)}"
        print(f"why {ident}: starts at {begin}, {reason}")

    def compare(self) -> None:
        rows = []
        for rule in RULES:
            plan = self.project.level(rule)
            late = plan.lateness()
            rows.append((rule, plan.makespan, len(late), sum(d for _, d in late)))
        print(table(["rule", "span", "late", "total"], rows))
        best = min(rows, key=lambda r: (r[3], r[1], r[0]))
        print(f"  best: {best[0]}")


def main() -> None:
    console = Console()
    handlers: dict[str, Callable[[list[str]], None]] = {
        "resources": console.project.add_resource,
        "tasks": console.project.add_task,
        "run": console.execute,
    }
    section: str | None = None
    for number, line in enumerate(sys.stdin, 1):
        text = line.partition("#")[0].strip()
        if not text:
            continue
        if text.startswith("[") and text.endswith("]"):
            section = text[1:-1].strip().lower()
            if section not in handlers:
                print(f"line {number}: unknown section [{section}], skipping")
            continue
        try:
            if section is None:
                raise ScheduleError("text before the first section")
            if section in handlers:
                handlers[section](text.split())
        except ScheduleError as exc:
            print(f"line {number}: {exc}")


if __name__ == "__main__":
    main()
