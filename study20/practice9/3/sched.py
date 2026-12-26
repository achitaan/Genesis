"""CPU scheduling simulator with pluggable policies.

Input:

    cpus 1                      number of processors (1-4)
    switch 1                    ticks lost when a CPU changes process
    proc NAME ARRIVAL PRIORITY CPU [IO CPU]...
    kill NAME TICK              terminate a process at a given tick
    drop NAME                   remove a process from the workload
    run POLICY [KEY=VALUE]...   simulate and print a timeline and statistics
    compare                     table with every policy at its defaults
    clear                       forget all processes

Policies: fcfs, sjf, srtf, priority (aging=N), rr (quantum=N), mlfq (levels=N,
quantum=N).  Lower priority numbers are more urgent.
"""

import heapq
import sys
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field, replace
from itertools import groupby
from typing import ClassVar, Final, Iterable, Optional, TextIO

HORIZON: Final = 10_000
IDLE: Final = "."
SWITCHING: Final = "*"


class InputError(ValueError):
    pass


@dataclass(frozen=True)
class Spec:
    """A process as described in the input."""

    name: str
    arrival: int
    priority: int
    bursts: tuple[int, ...]         # CPU, IO, CPU, ... always odd in number
    kill_at: Optional[int] = None

    @property
    def cpu_total(self) -> int:
        return sum(self.bursts[::2])

    @property
    def io_total(self) -> int:
        return sum(self.bursts[1::2])


@dataclass
class Task:
    """A process while it is being simulated."""

    spec: Spec
    order: int
    burst: int = 0                  # index into spec.bursts
    left: int = 0
    ready_since: int = 0
    first_run: Optional[int] = None
    finish: Optional[int] = None
    killed: bool = False
    level: int = 0
    slice_used: int = 0
    waited: int = 0
    woke: bool = False              # has just returned from I/O

    def __post_init__(self) -> None:
        self.left = self.spec.bursts[0]


class Policy(ABC):
    """Holds the ready tasks and decides who runs next."""

    name: ClassVar[str]
    defaults: ClassVar[dict[str, int]] = {}
    registry: ClassVar[dict[str, type["Policy"]]] = {}

    def __init_subclass__(cls) -> None:
        if hasattr(cls, "name"):
            Policy.registry[cls.name] = cls

    def __init__(self, **options: int) -> None:
        if unknown := options.keys() - self.defaults.keys():
            raise InputError(f"{self.name} has no option {min(unknown)}")
        self.options = self.defaults | options

    @abstractmethod
    def add(self, task: Task, now: int) -> None: ...

    @abstractmethod
    def pop(self, now: int) -> Optional[Task]: ...

    @abstractmethod
    def discard(self, task: Task) -> None: ...

    def should_yield(self, task: Task, now: int) -> bool:
        """Must a running task be put back in the ready queue?"""
        return False

    def __str__(self) -> str:
        extra = ", ".join(f"{k}={v}" for k, v in self.options.items())
        return f"{self.name} ({extra})" if extra else self.name


class Fcfs(Policy):
    name = "fcfs"

    def __init__(self, **options: int) -> None:
        super().__init__(**options)
        self.queue: deque[Task] = deque()

    def add(self, task: Task, now: int) -> None:
        self.queue.append(task)

    def pop(self, now: int) -> Optional[Task]:
        return self.queue.popleft() if self.queue else None

    def discard(self, task: Task) -> None:
        self.queue.remove(task)


class RoundRobin(Fcfs):
    name = "rr"
    defaults = {"quantum": 3}

    def should_yield(self, task: Task, now: int) -> bool:
        return task.slice_used >= self.options["quantum"] and bool(self.queue)


class ShortestJob(Policy):
    name = "sjf"

    def __init__(self, **options: int) -> None:
        super().__init__(**options)
        self.heap: list[tuple[int, int, Task]] = []

    def add(self, task: Task, now: int) -> None:
        heapq.heappush(self.heap, (task.left, task.order, task))

    def pop(self, now: int) -> Optional[Task]:
        return heapq.heappop(self.heap)[-1] if self.heap else None

    def discard(self, task: Task) -> None:
        self.heap = [entry for entry in self.heap if entry[-1] is not task]
        heapq.heapify(self.heap)


class ShortestRemaining(ShortestJob):
    name = "srtf"

    def should_yield(self, task: Task, now: int) -> bool:
        return bool(self.heap) and self.heap[0][0] < task.left


class Priority(Policy):
    """Preemptive priorities; every `aging` ticks of waiting gain one step."""

    name = "priority"
    defaults = {"aging": 10}

    def __init__(self, **options: int) -> None:
        super().__init__(**options)
        self.ready: list[Task] = []

    def urgency(self, task: Task, now: int) -> tuple[int, int, int]:
        boost = (now - task.ready_since) // self.options["aging"]
        return task.spec.priority - boost, task.ready_since, task.order

    def add(self, task: Task, now: int) -> None:
        self.ready.append(task)

    def pop(self, now: int) -> Optional[Task]:
        if not self.ready:
            return None
        best = min(self.ready, key=lambda t: self.urgency(t, now))
        self.ready.remove(best)
        return best

    def discard(self, task: Task) -> None:
        self.ready.remove(task)

    def should_yield(self, task: Task, now: int) -> bool:
        return any(self.urgency(t, now)[0] < task.spec.priority for t in self.ready)


class FeedbackQueue(Policy):
    """Multi-level queue: a used-up slice sinks a task, blocking lifts it."""

    name = "mlfq"
    defaults = {"levels": 3, "quantum": 2}

    def __init__(self, **options: int) -> None:
        super().__init__(**options)
        self.queues: list[deque[Task]] = [
            deque() for _ in range(self.options["levels"])
        ]

    def quantum(self, level: int) -> int:
        return self.options["quantum"] << level

    def add(self, task: Task, now: int) -> None:
        if task.woke:
            task.level = max(0, task.level - 1)
        elif task.slice_used >= self.quantum(task.level):
            task.level = min(task.level + 1, len(self.queues) - 1)
        self.queues[task.level].append(task)

    def pop(self, now: int) -> Optional[Task]:
        return next((q.popleft() for q in self.queues if q), None)

    def discard(self, task: Task) -> None:
        self.queues[task.level].remove(task)

    def should_yield(self, task: Task, now: int) -> bool:
        if any(self.queues[: task.level]):
            return True
        return task.slice_used >= self.quantum(task.level)


@dataclass
class Cpu:
    task: Optional[Task] = None
    last: Optional[Task] = None
    switching: int = 0
    trace: list[str] = field(default_factory=list)


@dataclass
class Result:
    policy: Policy
    tasks: list[Task]
    cpus: list[Cpu]
    length: int

    def averages(self) -> tuple[float, float, float]:
        """Mean turnaround, waiting and response time of completed tasks."""
        done = [t for t in self.tasks if t.finish is not None and not t.killed]
        if not done:
            return 0.0, 0.0, 0.0
        turnaround = sum((t.finish or 0) - t.spec.arrival for t in done)
        waiting = sum(t.waited for t in done)
        response = sum((t.first_run or 0) - t.spec.arrival for t in done)
        return turnaround / len(done), waiting / len(done), response / len(done)

    def utilisation(self) -> float:
        slots = [mark for cpu in self.cpus for mark in cpu.trace]
        busy = sum(mark not in (IDLE, SWITCHING) for mark in slots)
        return busy / len(slots) if slots else 0.0


class Simulator:
    def __init__(self, specs: Iterable[Spec], policy: Policy, cpus: int, switch: int):
        self.policy = policy
        self.switch = switch
        self.tasks = [Task(spec, i) for i, spec in enumerate(specs)]
        self.cpus = [Cpu() for _ in range(cpus)]
        self.blocked: list[tuple[int, int, Task]] = [
            (t.spec.arrival, t.order, t) for t in self.tasks
        ]
        heapq.heapify(self.blocked)     # an arrival is just a first wake-up
        self.ready: list[Task] = []

    def enqueue(self, task: Task, now: int) -> None:
        task.ready_since = now
        self.policy.add(task, now)
        task.slice_used = 0
        task.woke = False
        self.ready.append(task)

    def kill(self, task: Task, now: int) -> None:
        task.killed = True
        task.finish = now
        if task in self.ready:
            self.ready.remove(task)
            self.policy.discard(task)
        self.blocked = [entry for entry in self.blocked if entry[-1] is not task]
        heapq.heapify(self.blocked)
        for cpu in self.cpus:
            if cpu.task is task:
                cpu.task = None

    def dispatch(self, cpu: Cpu, now: int) -> None:
        task = self.policy.pop(now)
        if task is None:
            return
        self.ready.remove(task)
        task.waited += now - task.ready_since
        cpu.task = task
        if cpu.last is not None and cpu.last is not task:
            cpu.switching = self.switch
        cpu.last = task

    def work(self, cpu: Cpu, now: int) -> None:
        """Advance one CPU by one tick starting at `now`."""
        task = cpu.task
        if task is None:
            cpu.trace.append(IDLE)
            return
        if cpu.switching:
            cpu.switching -= 1
            cpu.trace.append(SWITCHING)
            return
        if task.first_run is None:
            task.first_run = now
        cpu.trace.append(task.spec.name)
        task.left -= 1
        task.slice_used += 1
        if task.left:
            return
        cpu.task = None
        if task.burst == len(task.spec.bursts) - 1:
            task.finish = now + 1
            return
        wake = now + 1 + task.spec.bursts[task.burst + 1]
        task.burst += 2
        task.left = task.spec.bursts[task.burst]
        task.woke = True
        heapq.heappush(self.blocked, (wake, task.order, task))

    def run(self) -> Result:
        now = 0
        while any(t.finish is None for t in self.tasks):
            if now >= HORIZON:
                raise InputError(f"simulation passed {HORIZON} ticks")
            for task in self.tasks:
                if task.finish is None and task.spec.kill_at == now:
                    self.kill(task, now)
            while self.blocked and self.blocked[0][0] <= now:
                self.enqueue(heapq.heappop(self.blocked)[-1], now)
            for cpu in self.cpus:
                if cpu.task and not cpu.switching:
                    if self.policy.should_yield(cpu.task, now):
                        self.enqueue(cpu.task, now)
                        cpu.task = None
            for cpu in self.cpus:
                if cpu.task is None:
                    cpu.switching = 0
                    self.dispatch(cpu, now)
            if all(t.finish is not None for t in self.tasks):
                break
            for cpu in self.cpus:
                self.work(cpu, now)
            now += 1
        return Result(self.policy, self.tasks, self.cpus, now)


def timeline(trace: list[str]) -> str:
    """Run-length encode a CPU trace: 'A:3 .:2 B:1'."""
    return " ".join(f"{mark}:{sum(1 for _ in run)}" for mark, run in groupby(trace))


def report(result: Result, out: TextIO) -> None:
    print(f"== {result.policy}, {result.length} ticks", file=out)
    for index, cpu in enumerate(result.cpus):
        print(f"cpu{index} {timeline(cpu.trace)}", file=out)
    print(f"{'name':<8}{'arrive':>7}{'finish':>7}{'turn':>6}{'wait':>6}{'resp':>6}", file=out)
    for task in result.tasks:
        spec = task.spec
        assert task.finish is not None
        if task.killed:
            print(f"{spec.name:<8}{spec.arrival:>7}{'killed at ' + str(task.finish):>19}", file=out)
            continue
        response = (task.first_run or 0) - spec.arrival
        print(
            f"{spec.name:<8}{spec.arrival:>7}{task.finish:>7}"
            f"{task.finish - spec.arrival:>6}{task.waited:>6}{response:>6}",
            file=out,
        )
    turnaround, waiting, response_mean = result.averages()
    print(
        f"mean turnaround {turnaround:.2f}, waiting {waiting:.2f}, "
        f"response {response_mean:.2f}; cpu busy {result.utilisation():.1%}",
        file=out,
    )


def to_int(text: str, what: str, low: int, high: int = 1000) -> int:
    try:
        value = int(text)
    except ValueError:
        raise InputError(f"{what} must be a number, not {text!r}") from None
    if not low <= value <= high:
        raise InputError(f"{what} must be between {low} and {high}")
    return value


class Session:
    def __init__(self, out: TextIO) -> None:
        self.out = out
        self.specs: dict[str, Spec] = {}
        self.cpus = 1
        self.switch = 0

    def simulate(self, policy: Policy) -> Result:
        if not self.specs:
            raise InputError("no processes to run")
        return Simulator(self.specs.values(), policy, self.cpus, self.switch).run()

    def add_process(self, name: str, fields: list[str]) -> None:
        if name in self.specs:
            raise InputError(f"process {name} already defined")
        if not name.isalnum():
            raise InputError(f"bad process name {name}")
        if len(fields) < 3 or len(fields) % 2 == 0:
            raise InputError("expected ARRIVAL PRIORITY CPU [IO CPU]...")
        arrival = to_int(fields[0], "arrival", 0)
        priority = to_int(fields[1], "priority", 0, 99)
        bursts = tuple(to_int(f, "burst", 1) for f in fields[2:])
        self.specs[name] = spec = Spec(name, arrival, priority, bursts)
        print(f"{name}: cpu {spec.cpu_total}, io {spec.io_total}", file=self.out)

    def existing(self, name: str) -> Spec:
        if name not in self.specs:
            raise InputError(f"no process {name}")
        return self.specs[name]

    def make_policy(self, name: str, options: list[str]) -> Policy:
        if name not in Policy.registry:
            raise InputError(f"unknown policy {name}, try {', '.join(sorted(Policy.registry))}")
        settings: dict[str, int] = {}
        for option in options:
            key, _, value = option.partition("=")
            settings[key] = to_int(value, key, 1, 100)
        return Policy.registry[name](**settings)

    def compare(self) -> None:
        rows = [(name, self.simulate(cls())) for name, cls in Policy.registry.items()]
        rows.sort(key=lambda row: row[1].averages())
        print(f"{'policy':<10}{'turn':>8}{'wait':>8}{'resp':>8}{'busy':>8}", file=self.out)
        for name, result in rows:
            cells = "".join(f"{value:8.2f}" for value in result.averages())
            print(f"{name:<10}{cells}{result.utilisation():8.1%}", file=self.out)

    def execute(self, words: list[str]) -> None:
        match words:
            case ["cpus", count]:
                self.cpus = to_int(count, "cpus", 1, 4)
            case ["switch", ticks]:
                self.switch = to_int(ticks, "switch", 0, 20)
            case ["proc", name, *fields]:
                self.add_process(name, fields)
            case ["kill", name, tick]:
                kill_at = to_int(tick, "tick", 0)
                self.specs[name] = replace(self.existing(name), kill_at=kill_at)
            case ["drop", name]:
                del self.specs[self.existing(name).name]
            case ["run", name, *options]:
                report(self.simulate(self.make_policy(name, options)), self.out)
            case ["compare"]:
                self.compare()
            case ["clear"]:
                self.specs.clear()
            case _:
                raise InputError(f"bad command: {' '.join(words)}")


def main() -> None:
    session = Session(sys.stdout)
    for number, line in enumerate(sys.stdin, 1):
        words = line.split("#")[0].split()
        if words:
            try:
                session.execute(words)
            except InputError as error:
                print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
