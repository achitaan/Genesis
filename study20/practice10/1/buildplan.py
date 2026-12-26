"""Incremental build planner and simulator.

Statements, one per line:

    workers COUNT                        parallel workers (default 2)
    resource NAME CAPACITY               something targets compete for
    target NAME COST [needs A,B] [reads FILE,...] [uses RESOURCE[:N],...]
    touch FILE ...                       change source files
    flaky NAME COUNT                     the next COUNT runs of NAME fail
    clean [NAME ...]                     forget earlier results
    plan [NAME ...]                      list what is out of date, and why
    build [NAME ...]                     simulate a build on the workers
    critical [NAME ...]                  longest dependency chain by cost
    tree NAME                            show dependencies as a tree
    affected FILE                        targets that depend on a file

Without names a statement covers every target.  Targets may need targets
that are defined later; the graph is checked when it is first used.  A target
is out of date when its fingerprint, which covers the revisions of its files
and the fingerprints of its needs, differs from that of its last success.
Ready targets start in order of the longest chain still depending on them.
"""

import heapq
import sys
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from graphlib import CycleError, TopologicalSorter
from hashlib import blake2b
from itertools import count
from typing import NamedTuple

type Fingerprints = dict[str, str]
type Costs = dict[str, int]


class BuildError(Exception):
    """A statement that cannot be carried out."""


class Status(StrEnum):
    OK = "ok"
    FAILED = "FAILED"
    SKIPPED = "skipped"


@dataclass(frozen=True, slots=True)
class Target:
    name: str
    cost: int
    needs: tuple[str, ...] = ()
    reads: tuple[str, ...] = ()
    uses: dict[str, int] = field(default_factory=dict)


class Finish(NamedTuple):
    """A running target in the event queue, ordered by completion time."""

    time: int
    sequence: int
    target: Target
    worker: int
    started: int


@dataclass
class Report:
    """The outcome of one simulated build."""

    lines: list[str] = field(default_factory=list)
    results: dict[str, Status] = field(default_factory=dict)
    elapsed: int = 0
    busy: int = 0

    def tally(self) -> Counter[Status]:
        return Counter(self.results.values())


class Graph:
    """The set of targets and questions about its structure."""

    def __init__(self) -> None:
        self.targets: dict[str, Target] = {}

    def add(self, target: Target) -> None:
        if target.name in self.targets:
            raise BuildError(f"target {target.name} already exists")
        self.targets[target.name] = target

    def __getitem__(self, name: str) -> Target:
        try:
            return self.targets[name]
        except KeyError:
            raise BuildError(f"unknown target {name}") from None

    def order(self, wanted: Iterable[str]) -> list[Target]:
        """The wanted targets and everything they need, dependencies first."""
        edges: dict[str, tuple[str, ...]] = {}
        stack = list(wanted)
        while stack:
            name = stack.pop()
            if name in edges:
                continue
            edges[name] = self[name].needs
            for need in edges[name]:
                if need not in self.targets:
                    raise BuildError(f"{name} needs unknown target {need}")
            stack.extend(edges[name])
        # Sorting the input makes the order independent of the request.
        sorter = TopologicalSorter({name: edges[name] for name in sorted(edges)})
        try:
            return [self.targets[name] for name in sorter.static_order()]
        except CycleError as error:
            cycle = " -> ".join(reversed(error.args[1]))
            raise BuildError(f"dependency cycle: {cycle}") from None

    def dependents(self, seeds: Collection[str]) -> set[str]:
        """The seeds and all targets that need them, directly or not."""
        found = set(seeds)
        for target in self.order(self.targets):
            if not found.isdisjoint(target.needs):
                found.add(target.name)
        return found


def longest_chains(order: Sequence[Target], costs: Costs) -> Costs:
    """For each target, the cost of the longest chain from it to a final target."""
    chains: Costs = {}
    waiting: Costs = {}
    for target in reversed(order):
        chains[target.name] = costs[target.name] + waiting.get(target.name, 0)
        for need in target.needs:
            waiting[need] = max(waiting.get(need, 0), chains[target.name])
    return chains


def critical_path(order: Sequence[Target]) -> tuple[int, list[Target]]:
    """The most expensive dependency chain and its total cost."""
    totals: dict[str, tuple[int, list[Target]]] = {}
    for target in order:
        cost, path = max(
            (totals[need] for need in target.needs),
            key=lambda entry: entry[0],
            default=(0, []),
        )
        totals[target.name] = (cost + target.cost, [*path, target])
    return max(totals.values(), key=lambda entry: entry[0], default=(0, []))


class Simulation:
    """Runs stale targets on a fixed number of workers in simulated time."""

    def __init__(
        self,
        stale: Sequence[Target],
        workers: int,
        capacities: dict[str, int],
        flaky: Counter[str],
    ) -> None:
        self.targets = {target.name: target for target in stale}
        self.workers = workers
        self.free = Counter(capacities)
        self.flaky = flaky
        self.priority = longest_chains(stale, {t.name: t.cost for t in stale})
        self.blockers = {
            target.name: {need for need in target.needs if need in self.targets}
            for target in stale
        }
        self.idle = list(range(1, workers + 1))
        self.running: list[Finish] = []
        self.sequence = count()
        self.report = Report()

    def run(self) -> Report:
        self._start_ready(0)
        while self.running:
            event = heapq.heappop(self.running)
            self._finish(event)
            # Handle everything that ends now before handing out new work.
            if not self.running or self.running[0].time > event.time:
                self._start_ready(event.time)
        return self.report

    def _ready(self) -> list[Target]:
        names = [name for name, blockers in self.blockers.items() if not blockers]
        names.sort(key=lambda name: (-self.priority[name], name))
        return [self.targets[name] for name in names]

    def _start_ready(self, now: int) -> None:
        for target in self._ready():
            if not self.idle:
                break
            if any(self.free[name] < amount for name, amount in target.uses.items()):
                continue
            self.free.subtract(target.uses)
            del self.blockers[target.name]
            worker = heapq.heappop(self.idle)
            finish = Finish(now + target.cost, next(self.sequence), target, worker, now)
            heapq.heappush(self.running, finish)

    def _finish(self, event: Finish) -> None:
        name = event.target.name
        self.free.update(event.target.uses)
        heapq.heappush(self.idle, event.worker)
        self.report.elapsed = event.time
        self.report.busy += event.target.cost
        status = Status.OK
        if self.flaky[name] > 0:
            self.flaky[name] -= 1
            status = Status.FAILED
        self.report.results[name] = status
        self.report.lines.append(
            f"{event.started:>4}-{event.time:<4} worker {event.worker}  {name}  {status}"
        )
        if status is Status.OK:
            for blockers in self.blockers.values():
                blockers.discard(name)
        else:
            self._skip_dependents(name)

    def _skip_dependents(self, failed: str) -> None:
        for name in [n for n, blockers in self.blockers.items() if failed in blockers]:
            # An earlier step of this loop may have skipped it already.
            if name in self.blockers:
                del self.blockers[name]
                self.report.results[name] = Status.SKIPPED
                self.report.lines.append(f"{'':<9} skipped   {name}  (needs {failed})")
                self._skip_dependents(name)


class Session:
    def __init__(self) -> None:
        self.graph = Graph()
        self.workers = 2
        self.resources: dict[str, int] = {}
        self.revisions: Counter[str] = Counter()
        self.flaky: Counter[str] = Counter()
        self.built: dict[str, str] = {}  # fingerprint of the last success

    def execute(self, words: list[str]) -> None:
        match words:
            case ["workers", amount]:
                self.workers = positive(amount)
            case ["resource", name, capacity]:
                self.add_resource(name, positive(capacity))
            case ["target", name, cost, *clauses]:
                self.graph.add(self.parse_target(name, cost, clauses))
            case ["touch", first, *others]:
                self.touch([first, *others])
            case ["flaky", name, amount]:
                self.flaky[self.graph[name].name] = positive(amount)
            case ["clean", *names]:
                self.clean(names)
            case ["plan", *names]:
                self.show_plan(names)
            case ["build", *names]:
                self.run_build(names)
            case ["critical", *names]:
                self.show_critical(names)
            case ["tree", name]:
                self.graph.order([name])  # rejects cycles before we recurse
                print("\n".join(self.tree_lines(name, "", set())))
            case ["affected", file]:
                self.show_affected(file)
            case [verb, *_]:
                raise BuildError(f"cannot understand '{verb}' statement")

    def add_resource(self, name: str, capacity: int) -> None:
        if name in self.resources:
            raise BuildError(f"resource {name} already exists")
        self.resources[name] = capacity

    def parse_target(self, name: str, cost: str, clauses: list[str]) -> Target:
        if len(clauses) % 2:
            raise BuildError(f"'{clauses[-1]}' has no value")
        found = dict(zip(clauses[::2], clauses[1::2]))
        if unknown := found.keys() - {"needs", "reads", "uses"}:
            raise BuildError(f"unknown clause '{min(unknown)}'")
        return Target(
            name,
            positive(cost),
            split_names(found.get("needs", "")),
            split_names(found.get("reads", "")),
            dict(map(self.parse_use, split_names(found.get("uses", "")))),
        )

    def parse_use(self, text: str) -> tuple[str, int]:
        name, colon, amount_text = text.partition(":")
        amount = positive(amount_text) if colon else 1
        if name not in self.resources:
            raise BuildError(f"unknown resource {name}")
        if amount > self.resources[name]:
            raise BuildError(f"{name} has a capacity of only {self.resources[name]}")
        return name, amount

    def touch(self, files: list[str]) -> None:
        known = {file for target in self.graph.targets.values() for file in target.reads}
        for file in files:
            if file not in known:
                raise BuildError(f"no target reads {file}")
        self.revisions.update(files)

    def clean(self, names: list[str]) -> None:
        for name in names or list(self.built):
            self.built.pop(self.graph[name].name, None)

    def select(self, names: Iterable[str]) -> list[Target]:
        return self.graph.order(names or self.graph.targets)

    def fingerprints(self, order: Iterable[Target]) -> Fingerprints:
        prints: Fingerprints = {}
        for target in order:
            digest = blake2b(target.name.encode(), digest_size=8)
            for file in target.reads:
                digest.update(f"|{file}@{self.revisions[file]}".encode())
            for need in target.needs:
                digest.update(f"|{prints[need]}".encode())
            prints[target.name] = digest.hexdigest()
        return prints

    def reasons(self, order: Iterable[Target], prints: Fingerprints) -> dict[str, str]:
        """Explain for each stale target why it has to be built."""
        stale: dict[str, str] = {}
        for target in order:
            if self.built.get(target.name) == prints[target.name]:
                continue
            causes = [need for need in target.needs if need in stale]
            if target.name not in self.built:
                stale[target.name] = "never built"
            elif causes:
                stale[target.name] = f"needs {', '.join(causes)}"
            else:
                stale[target.name] = "inputs changed"
        return stale

    def show_plan(self, names: list[str]) -> None:
        order = self.select(names)
        stale = self.reasons(order, self.fingerprints(order))
        work = sum(self.graph[name].cost for name in stale)
        print(f"plan: {len(stale)} of {len(order)} targets, {work} units of work")
        for name, reason in stale.items():
            print(f"  {name}: {reason}")

    def run_build(self, names: list[str]) -> None:
        order = self.select(names)
        prints = self.fingerprints(order)
        reasons = self.reasons(order, prints)
        stale = [target for target in order if target.name in reasons]
        if not stale:
            print("build: everything is up to date")
            return
        report = Simulation(stale, self.workers, self.resources, self.flaky).run()
        for name, status in report.results.items():
            if status is Status.OK:
                self.built[name] = prints[name]
        tally = report.tally()
        utilization = report.busy / (report.elapsed * self.workers)
        print(f"build: {len(stale)} targets on {self.workers} workers")
        for line in report.lines:
            print(f"  {line}")
        print(
            f"  finished at {report.elapsed}, {utilization:.0%} busy: "
            + ", ".join(f"{tally[status]} {status}" for status in Status)
        )

    def show_critical(self, names: list[str]) -> None:
        cost, path = critical_path(self.select(names))
        steps = " -> ".join(f"{target.name}({target.cost})" for target in path)
        print(f"critical path {cost}: {steps or 'none'}")

    def tree_lines(self, name: str, indent: str, seen: set[str]) -> Iterator[str]:
        """Render a dependency tree, expanding each target only once."""
        target = self.graph[name]
        repeated = name in seen and bool(target.needs)
        files = f" [{', '.join(target.reads)}]" if target.reads else ""
        yield f"{indent}{name}{' ...' if repeated else files}"
        seen.add(name)
        if not repeated:
            for need in target.needs:
                yield from self.tree_lines(need, indent + "  ", seen)

    def show_affected(self, file: str) -> None:
        readers = {t.name for t in self.graph.targets.values() if file in t.reads}
        if not readers:
            raise BuildError(f"no target reads {file}")
        indirect = self.graph.dependents(readers) - readers
        print(f"affected by {file}: {', '.join(sorted(readers))}"
              f"; indirectly: {', '.join(sorted(indirect)) or 'none'}")


def positive(text: str) -> int:
    if not text.isdecimal() or int(text) == 0:
        raise BuildError(f"expected a positive number, got '{text}'")
    return int(text)


def split_names(text: str) -> tuple[str, ...]:
    if not text:
        return ()
    names = tuple(text.split(","))
    if "" in names or len(set(names)) < len(names):
        raise BuildError(f"empty or repeated name in '{text}'")
    return names


def main() -> None:
    session = Session()
    for number, line in enumerate(sys.stdin, start=1):
        words = line.partition("#")[0].split()
        if not words:
            continue
        try:
            session.execute(words)
        except BuildError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
