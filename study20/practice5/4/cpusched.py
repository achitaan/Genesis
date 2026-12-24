#!/usr/bin/env python3
"""CPU scheduling simulator with I/O bursts.

    proc NAME ARRIVAL PRIORITY CPU [IO CPU]...   (lower priority value wins)
    policy fcfs|sjf|srtf|priority|rr [QUANTUM]    simulate the current processes
    compare QUANTUM                               all policies side by side
    switchcost N                                  time lost on each context switch
    remove NAME
    list
    clear
"""

import heapq
import sys
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum, auto
from itertools import count
from statistics import mean


class State(Enum):
    NEW = auto()
    READY = auto()
    RUNNING = auto()
    BLOCKED = auto()
    DONE = auto()


@dataclass(frozen=True)
class Spec:
    name: str
    arrival: int
    priority: int
    bursts: tuple[int, ...]     # alternating CPU, I/O, CPU, ...


@dataclass
class Task:
    spec: Spec
    state: State = State.NEW
    phase: int = 0
    left: int = 0
    first_run: int | None = None
    finish: int = 0
    waited: int = 0

    def __post_init__(self):
        self.left = self.spec.bursts[0]


@dataclass(frozen=True)
class Policy:
    """What makes one scheduler different from another."""

    rank: Callable[[Task], int]
    preempts: bool = False
    quantum: int | None = None


def make_policy(name: str, quantum: int | None = None) -> Policy:
    plain = {
        "fcfs": Policy(rank=lambda t: 0),
        "sjf": Policy(rank=lambda t: t.left),
        "srtf": Policy(rank=lambda t: t.left, preempts=True),
        "priority": Policy(rank=lambda t: t.spec.priority, preempts=True),
    }
    if name == "rr":
        if quantum is None:
            raise ValueError("rr needs a quantum")
        return Policy(rank=lambda t: 0, quantum=quantum)
    if name not in plain:
        raise ValueError(f"unknown policy {name}")
    if quantum is not None:
        raise ValueError(f"{name} takes no quantum")
    return plain[name]


@dataclass
class Result:
    timeline: list[str]
    tasks: list[Task]
    switches: int

    def turnaround(self) -> float:
        return mean(t.finish - t.spec.arrival for t in self.tasks)

    def waiting(self) -> float:
        return mean(t.waited for t in self.tasks)

    def response(self) -> float:
        return mean(t.first_run - t.spec.arrival for t in self.tasks)

    def utilisation(self) -> float:
        busy = sum(slot not in ("-", "*") for slot in self.timeline)
        return busy / len(self.timeline)


def simulate(specs: list[Spec], policy: Policy, switch_cost: int) -> Result:
    """Advance one time unit at a time until every task has finished."""
    tasks = [Task(spec) for spec in specs]
    ready: list[tuple[int, int, Task]] = []
    order = count()
    blocked: dict[str, int] = {}
    running: Task | None = None
    previous: Task | None = None
    slice_used = stall = switches = clock = 0
    timeline: list[str] = []

    def enqueue(task: Task) -> None:
        task.state = State.READY
        heapq.heappush(ready, (policy.rank(task), next(order), task))

    while any(t.state is not State.DONE for t in tasks):
        for task in tasks:
            if task.state is State.NEW and task.spec.arrival == clock:
                enqueue(task)
            elif task.state is State.BLOCKED and blocked[task.spec.name] == clock:
                task.phase += 1
                task.left = task.spec.bursts[task.phase]
                enqueue(task)

        if running:
            expired = policy.quantum is not None and slice_used >= policy.quantum
            outranked = policy.preempts and ready and ready[0][0] < policy.rank(running)
            if (expired and ready) or outranked:
                enqueue(running)
                running = None
            elif expired:
                slice_used = 0

        if running is None and ready:
            running = heapq.heappop(ready)[2]
            running.state = State.RUNNING
            slice_used = 0
            if previous is not None and previous is not running:
                switches += 1
                stall = switch_cost
            previous = running

        for _, _, task in ready:
            task.waited += 1

        if running is None:
            timeline.append("-")
        elif stall:
            stall -= 1
            timeline.append("*")
        else:
            if running.first_run is None:
                running.first_run = clock
            timeline.append(running.spec.name)
            running.left -= 1
            slice_used += 1
            if running.left == 0:
                if running.phase + 1 < len(running.spec.bursts):
                    running.state = State.BLOCKED
                    running.phase += 1
                    blocked[running.spec.name] = clock + 1 + running.spec.bursts[running.phase]
                else:
                    running.state = State.DONE
                    running.finish = clock + 1
                running = None
        clock += 1

    return Result(timeline, tasks, switches)


def gantt(timeline: list[str]) -> str:
    """Compress the per-tick record into 'name start-end' segments."""
    segments = []
    start = 0
    for tick in range(1, len(timeline) + 1):
        if tick == len(timeline) or timeline[tick] != timeline[start]:
            label = {"-": "idle", "*": "switch"}.get(timeline[start], timeline[start])
            segments.append(f"{label}[{start}-{tick}]")
            start = tick
    return " ".join(segments)


def number(text: str, what: str, minimum: int = 0) -> int:
    if not text.isdigit() or not minimum <= int(text) <= 10_000:
        raise ValueError(f"{what} must be an integer of at least {minimum}, got {text!r}")
    return int(text)


class Shell:
    def __init__(self):
        self.specs: dict[str, Spec] = {}
        self.switch_cost = 0

    def require_processes(self) -> list[Spec]:
        if not self.specs:
            raise ValueError("there are no processes")
        return list(self.specs.values())

    def add(self, name, arrival, priority, *bursts):
        if name in self.specs:
            raise ValueError(f"process {name} already defined")
        if name in ("-", "*"):
            raise ValueError(f"{name!r} is reserved")
        if len(bursts) % 2 == 0:
            raise ValueError("bursts must be CPU [IO CPU]...")
        self.specs[name] = Spec(
            name,
            number(arrival, "arrival"),
            number(priority, "priority"),
            tuple(number(b, "burst", 1) for b in bursts),
        )

    def run_policy(self, name, quantum=None):
        if quantum is not None:
            quantum = number(quantum, "quantum", 1)
        policy = make_policy(name, quantum)
        result = simulate(self.require_processes(), policy, self.switch_cost)
        print(f"== {name}{f' q={quantum}' if quantum else ''}")
        print(gantt(result.timeline))
        for t in result.tasks:
            turnaround = t.finish - t.spec.arrival
            response = t.first_run - t.spec.arrival
            print(f"  {t.spec.name:6} done={t.finish:<4} turnaround={turnaround:<4}"
                  f" wait={t.waited:<4} response={response}")
        print(f"  switches={result.switches} cpu={result.utilisation():.0%}")

    def compare(self, quantum):
        q = number(quantum, "quantum", 1)
        specs = self.require_processes()
        rows = {}
        for name in ("fcfs", "sjf", "srtf", "priority", "rr"):
            policy = make_policy(name, q if name == "rr" else None)
            rows[name] = simulate(specs, policy, self.switch_cost)
        print(f"{'policy':10}{'turnaround':>11}{'wait':>8}{'response':>10}{'length':>8}")
        for name, r in rows.items():
            print(f"{name:10}{r.turnaround():11.2f}{r.waiting():8.2f}"
                  f"{r.response():10.2f}{len(r.timeline):8}")
        best = min(rows, key=lambda n: rows[n].waiting())
        print(f"lowest average wait: {best}")

    def remove(self, name):
        if self.specs.pop(name, None) is None:
            raise ValueError(f"no process {name}")

    def set_switch_cost(self, value):
        self.switch_cost = number(value, "switch cost")

    def show(self):
        for s in self.specs.values():
            bursts = "/".join(map(str, s.bursts))
            print(f"{s.name}: arrives {s.arrival}, priority {s.priority}, bursts {bursts}")
        if not self.specs:
            print("(no processes)")

    def clear(self):
        self.specs.clear()
        print("cleared")


# command -> (method, fewest arguments, most arguments)
COMMANDS = {
    "proc": (Shell.add, 4, 99),
    "policy": (Shell.run_policy, 1, 2),
    "compare": (Shell.compare, 1, 1),
    "switchcost": (Shell.set_switch_cost, 1, 1),
    "remove": (Shell.remove, 1, 1),
    "list": (Shell.show, 0, 0),
    "clear": (Shell.clear, 0, 0),
}


def main():
    shell = Shell()
    for line_no, line in enumerate(sys.stdin, 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        command, args = words[0], words[1:]
        try:
            if command not in COMMANDS:
                raise ValueError(f"unknown command {command!r}")
            method, fewest, most = COMMANDS[command]
            if not fewest <= len(args) <= most:
                raise ValueError(f"wrong number of arguments for {command}")
            method(shell, *args)
        except ValueError as error:
            print(f"line {line_no}: {error}")


if __name__ == "__main__":
    main()
