"""Event-driven simulator of a small batch cluster.

Input directives, one per line ('#' starts a comment):
    policy fifo|priority|backfill
    node NAME cpus=N mem=N
    job NAME at=T cpus=N mem=N run=T [prio=N] [user=U] [after=A,B] [limit=T]
    fail NODE at=T
    recover NODE at=T
"""
from __future__ import annotations

import heapq
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from enum import Enum, IntEnum, auto
from itertools import count


class State(Enum):
    WAITING = auto()
    QUEUED = auto()
    RUNNING = auto()
    DONE = auto()
    TIMEOUT = auto()
    CANCELLED = auto()


class Kind(IntEnum):
    """Events at the same instant are handled in this order."""

    FINISH = 0
    RECOVER = 1
    FAIL = 2
    SUBMIT = 3


@dataclass
class Node:
    name: str
    cpus: int
    mem: int
    up: bool = True
    free_cpus: int = 0
    free_mem: int = 0
    running: set[str] = field(default_factory=set)
    busy_cpu_time: int = 0

    def __post_init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.free_cpus = self.cpus
        self.free_mem = self.mem
        self.running.clear()

    def fits(self, job: Job) -> bool:
        return self.up and self.free_cpus >= job.cpus and self.free_mem >= job.mem


@dataclass
class Job:
    name: str
    submit: int
    cpus: int
    mem: int
    run: int
    prio: int = 0
    user: str = "nobody"
    after: tuple[str, ...] = ()
    limit: int | None = None
    state: State = State.WAITING
    node: str | None = None
    start: int | None = None
    end: int | None = None
    attempt: int = 0

    @property
    def duration(self) -> int:
        return self.run if self.limit is None else min(self.run, self.limit)


class ConfigError(ValueError):
    pass


def parse_int(text: str, key: str, minimum: int = 0) -> int:
    try:
        value = int(text)
    except ValueError:
        raise ConfigError(f"{key} is not an integer: {text!r}") from None
    if value < minimum:
        raise ConfigError(f"{key} must be at least {minimum}")
    return value


def parse_options(words: list[str], allowed: set[str], required: set[str]) -> dict[str, str]:
    options: dict[str, str] = {}
    for word in words:
        key, sep, value = word.partition("=")
        if not sep or not value:
            raise ConfigError(f"expected key=value, got {word!r}")
        if key not in allowed:
            raise ConfigError(f"unknown option {key!r}")
        if key in options:
            raise ConfigError(f"option {key!r} given twice")
        options[key] = value
    if missing := required - options.keys():
        raise ConfigError("missing " + ", ".join(sorted(missing)))
    return options


class Cluster:
    def __init__(self) -> None:
        self.policy = "fifo"
        self.nodes: dict[str, Node] = {}
        self.jobs: dict[str, Job] = {}
        self.events: list[tuple[int, Kind, int, str, int]] = []
        self.queue: list[str] = []
        self.log: list[str] = []
        self.usage: Counter[str] = Counter()
        self._seq = count()

    def push(self, time: int, kind: Kind, subject: str, attempt: int = 0) -> None:
        heapq.heappush(self.events, (time, kind, next(self._seq), subject, attempt))

    def note(self, time: int, message: str) -> None:
        self.log.append(f"t={time:<4} {message}")

    # ----- input -----

    def load(self, line: str) -> None:
        words = line.split()
        match words:
            case ["policy", ("fifo" | "priority" | "backfill") as name]:
                self.policy = name
            case ["policy", *_]:
                raise ConfigError("policy must be fifo, priority or backfill")
            case ["node", name, *rest]:
                if name in self.nodes:
                    raise ConfigError(f"duplicate node {name}")
                opts = parse_options(rest, {"cpus", "mem"}, {"cpus", "mem"})
                self.nodes[name] = Node(name, parse_int(opts["cpus"], "cpus", 1),
                                        parse_int(opts["mem"], "mem", 1))
            case ["job", name, *rest]:
                self.add_job(name, rest)
            case [("fail" | "recover") as verb, node, *rest]:
                if node not in self.nodes:
                    raise ConfigError(f"unknown node {node}")
                opts = parse_options(rest, {"at"}, {"at"})
                kind = Kind.FAIL if verb == "fail" else Kind.RECOVER
                self.push(parse_int(opts["at"], "at"), kind, node)
            case _:
                raise ConfigError(f"unknown directive {words[0]!r}")

    def add_job(self, name: str, rest: list[str]) -> None:
        if name in self.jobs:
            raise ConfigError(f"duplicate job {name}")
        allowed = {"at", "cpus", "mem", "run", "prio", "user", "after", "limit"}
        opts = parse_options(rest, allowed, {"at", "cpus", "mem", "run"})
        after = tuple(opts["after"].split(",")) if "after" in opts else ()
        for dep in after:
            if dep not in self.jobs:
                raise ConfigError(f"dependency {dep!r} is not defined before {name}")
        job = Job(
            name,
            submit=parse_int(opts["at"], "at"),
            cpus=parse_int(opts["cpus"], "cpus", 1),
            mem=parse_int(opts["mem"], "mem"),
            run=parse_int(opts["run"], "run", 1),
            prio=parse_int(opts.get("prio", "0"), "prio", -100),
            user=opts.get("user", "nobody"),
            after=after,
            limit=parse_int(opts["limit"], "limit", 1) if "limit" in opts else None,
        )
        self.jobs[name] = job
        self.push(job.submit, Kind.SUBMIT, name)

    # ----- simulation -----

    def feasible(self, job: Job) -> bool:
        return any(n.cpus >= job.cpus and n.mem >= job.mem for n in self.nodes.values())

    def cancel(self, job: Job, time: int, why: str) -> None:
        job.state = State.CANCELLED
        job.end = time
        self.note(time, f"cancel {job.name}: {why}")

    def on_submit(self, time: int, name: str) -> None:
        job = self.jobs[name]
        if job.state is not State.WAITING:
            return
        if not self.feasible(job):
            self.cancel(job, time, "no node is large enough")
        else:
            self.note(time, f"submit {name} ({job.cpus}c/{job.mem}m, user {job.user})")

    def release(self, job: Job, time: int) -> None:
        assert job.node is not None and job.start is not None
        node = self.nodes[job.node]
        node.running.discard(job.name)
        node.free_cpus += job.cpus
        node.free_mem += job.mem
        used = (time - job.start) * job.cpus
        node.busy_cpu_time += used
        self.usage[job.user] += used

    def on_finish(self, time: int, name: str, attempt: int) -> None:
        job = self.jobs[name]
        if job.state is not State.RUNNING or job.attempt != attempt:
            return  # stale event from before a node failure
        self.release(job, time)
        job.end = time
        if job.limit is not None and job.run > job.limit:
            job.state = State.TIMEOUT
            self.note(time, f"timeout {name} on {job.node}")
        else:
            job.state = State.DONE
            self.note(time, f"finish {name} on {job.node}")

    def on_fail(self, time: int, node_name: str) -> None:
        node = self.nodes[node_name]
        if not node.up:
            return
        victims = sorted(node.running)
        for name in victims:
            job = self.jobs[name]
            self.release(job, time)
            job.state = State.QUEUED
            job.node = job.start = None
            self.queue.append(name)
        node.up = False
        node.reset()
        self.note(time, f"FAIL {node_name}, requeued: {', '.join(victims) or 'nothing'}")

    def on_recover(self, time: int, node_name: str) -> None:
        node = self.nodes[node_name]
        if not node.up:
            node.up = True
            self.note(time, f"recover {node_name}")

    def promote(self, time: int) -> None:
        """Move waiting jobs into the queue once their dependencies allow it."""
        for job in self.jobs.values():
            if job.state is not State.WAITING or job.submit > time:
                continue
            states = [self.jobs[d].state for d in job.after]
            if any(s in (State.CANCELLED, State.TIMEOUT) for s in states):
                self.cancel(job, time, "a dependency failed")
            elif all(s is State.DONE for s in states):
                job.state = State.QUEUED
                self.queue.append(job.name)

    def ordering(self, name: str) -> tuple[int, int, int, str]:
        job = self.jobs[name]
        if self.policy == "fifo":
            return (job.submit, 0, 0, name)
        return (-job.prio, self.usage[job.user], job.submit, name)

    def best_node(self, job: Job) -> Node | None:
        fitting = [n for n in self.nodes.values() if n.fits(job)]
        return min(fitting, key=lambda n: (n.free_cpus - job.cpus, n.free_mem, n.name), default=None)

    def shadow_time(self, job: Job, now: int) -> tuple[int, str] | None:
        """Earliest time the blocked head job could start, and on which node."""
        options = []
        for node in self.nodes.values():
            if not node.up or node.cpus < job.cpus or node.mem < job.mem:
                continue
            cpus, mem, when = node.free_cpus, node.free_mem, now
            ends = sorted((self.jobs[n].start + self.jobs[n].duration, n) for n in node.running)
            for end, other in ends:
                if cpus >= job.cpus and mem >= job.mem:
                    break
                cpus += self.jobs[other].cpus
                mem += self.jobs[other].mem
                when = end
            options.append((when, node.name))
        return min(options, default=None)

    def launch(self, job: Job, node: Node, time: int, how: str = "start") -> None:
        node.free_cpus -= job.cpus
        node.free_mem -= job.mem
        node.running.add(job.name)
        job.state, job.node, job.start = State.RUNNING, node.name, time
        job.attempt += 1
        self.queue.remove(job.name)
        self.note(time, f"{how} {job.name} on {node.name}")
        self.push(time + job.duration, Kind.FINISH, job.name, job.attempt)

    def schedule(self, time: int) -> None:
        reservation: tuple[int, str] | None = None
        for name in sorted(self.queue, key=self.ordering):
            job = self.jobs[name]
            node = self.best_node(job)
            if reservation is None:
                if node is not None:
                    self.launch(job, node, time)
                    continue
                if self.policy != "backfill":
                    break
                reservation = self.shadow_time(job, time)
            elif node is not None:
                when, reserved = reservation
                if node.name != reserved or time + job.duration <= when:
                    self.launch(job, node, time, "backfill")

    def simulate(self) -> None:
        while self.events:
            now = self.events[0][0]
            while self.events and self.events[0][0] == now:
                _, kind, _, subject, attempt = heapq.heappop(self.events)
                match kind:
                    case Kind.FINISH:
                        self.on_finish(now, subject, attempt)
                    case Kind.RECOVER:
                        self.on_recover(now, subject)
                    case Kind.FAIL:
                        self.on_fail(now, subject)
                    case Kind.SUBMIT:
                        self.on_submit(now, subject)
            self.promote(now)
            self.schedule(now)

    # ----- output -----

    def report(self) -> str:
        out = [f"policy: {self.policy}", *self.log, "", "job        state      node   start  end  wait"]
        waits: dict[str, list[int]] = defaultdict(list)
        for job in self.jobs.values():
            wait = None if job.start is None else job.start - job.submit
            if wait is not None:
                waits[job.user].append(wait)
            cells = [job.node, job.start, job.end, wait]
            node, start, end, waited = ("-" if c is None else str(c) for c in cells)
            out.append(f"{job.name:<10} {job.state.name.lower():<10} {node:<6} {start:>5} {end:>4} {waited:>5}")
        makespan = max((j.end for j in self.jobs.values() if j.end is not None), default=0)
        out.append("")
        out.append(f"makespan: {makespan}")
        for node in self.nodes.values():
            share = node.busy_cpu_time / (node.cpus * makespan) if makespan else 0.0
            out.append(f"node {node.name}: {share:.1%} of cpu time used")
        for user in sorted(waits):
            mean = sum(waits[user]) / len(waits[user])
            out.append(f"user {user}: {self.usage[user]} cpu-units, mean wait {mean:.1f}")
        if stuck := [j.name for j in self.jobs.values() if j.state in (State.QUEUED, State.WAITING)]:
            out.append("never ran: " + ", ".join(stuck))
        return "\n".join(out)


def main() -> None:
    cluster = Cluster()
    for number, raw in enumerate(sys.stdin, 1):
        if line := raw.split("#", 1)[0].strip():
            try:
                cluster.load(line)
            except ConfigError as exc:
                print(f"line {number}: {exc}")
    if not cluster.nodes:
        print("no nodes defined; nothing to simulate")
        return
    cluster.simulate()
    print(cluster.report())


if __name__ == "__main__":
    main()
