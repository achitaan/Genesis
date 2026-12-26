"""Project scheduler: assign dependent tasks to a limited set of workers.

    worker NAME [SKILL ...]              a worker with skills
    task ID HOURS [skill=S] [after=A,B] [due=H] [value=N]
    plan POLICY                          simulate; POLICY: fifo, shortest, urgent, critical
    compare                              summary of every policy
    path                                 the critical path, ignoring worker limits
    reset                                forget all tasks and workers
"""

import heapq
import sys
from collections import defaultdict
from typing import NamedTuple


class Task(NamedTuple):
    id: str
    hours: int
    skill: str | None
    after: tuple[str, ...]
    due: int | None
    value: int
    order: int


class Slot(NamedTuple):
    task: Task
    worker: str
    start: int
    end: int

    @property
    def lateness(self):
        return max(0, self.end - self.task.due) if self.task.due is not None else 0


class Project(NamedTuple):
    workers: dict[str, frozenset[str]]
    tasks: dict[str, Task]


class PlanError(Exception):
    pass


def whole_number(text, what, minimum=1):
    if not text.isdecimal() or int(text) < minimum:
        raise PlanError(f"{what} must be a whole number of at least {minimum}, not '{text}'")
    return int(text)


# Graph analysis

def topological_order(tasks):
    """Task ids with every task after its prerequisites; ties keep input order."""
    waiting = {task.id: len(task.after) for task in tasks.values()}
    dependents = defaultdict(list)
    for task in tasks.values():
        for needed in task.after:
            if needed not in tasks:
                raise PlanError(f"task '{task.id}' depends on unknown task '{needed}'")
            dependents[needed].append(task.id)

    ready = [name for name, count in waiting.items() if count == 0]
    for name in ready:  # grows while we walk it
        for dependent in dependents[name]:
            waiting[dependent] -= 1
            if waiting[dependent] == 0:
                ready.append(dependent)
    if len(ready) < len(tasks):
        stuck = [name for name in tasks if waiting[name] > 0]
        raise PlanError(f"dependency cycle, cannot start: {', '.join(stuck)}")
    return ready, dependents


def tail_lengths(tasks):
    """Hours from the start of each task to the end of the longest chain it begins."""
    order, dependents = topological_order(tasks)
    tail = {}
    for name in reversed(order):
        tail[name] = tasks[name].hours + max((tail[d] for d in dependents[name]), default=0)
    return tail


def earliest_starts(tasks):
    order, _ = topological_order(tasks)
    start = {}
    for name in order:
        start[name] = max((start[a] + tasks[a].hours for a in tasks[name].after), default=0)
    return start


# Policies: each returns the key by which ready tasks are ranked, smallest first.

def fifo_key(task, tail):
    return task.order


def shortest_key(task, tail):
    return task.hours, task.order


def urgent_key(task, tail):
    no_deadline = task.due is None
    return no_deadline, 0 if no_deadline else task.due, -task.value, task.order


def critical_key(task, tail):
    return -tail[task.id], task.order


POLICIES = {
    "fifo": fifo_key,
    "shortest": shortest_key,
    "urgent": urgent_key,
    "critical": critical_key,
}


# Simulation

def pick_worker(task, idle, workers):
    """The idle worker able to do the task who has the fewest skills to spare."""
    able = [name for name in idle if task.skill is None or task.skill in workers[name]]
    return min(able, key=lambda name: (len(workers[name]), idle.index(name)), default=None)


def simulate(project, policy):
    workers, tasks = project
    if not workers:
        raise PlanError("there are no workers")
    if not tasks:
        raise PlanError("there are no tasks")
    tail = tail_lengths(tasks)
    every_skill = frozenset().union(*workers.values())
    for task in tasks.values():
        if task.skill is not None and task.skill not in every_skill:
            raise PlanError(f"no worker can do '{task.id}' (needs {task.skill})")

    _, dependents = topological_order(tasks)
    missing = {task.id: len(task.after) for task in tasks.values()}
    ready = [task for task in tasks.values() if not task.after]
    idle = list(workers)
    running = []  # heap of (end hour, order, slot)
    now = 0
    while ready or running:
        for task in sorted(ready, key=lambda task: policy(task, tail)):
            worker = pick_worker(task, idle, workers)
            if worker is None:
                continue
            idle.remove(worker)
            ready.remove(task)
            slot = Slot(task, worker, now, now + task.hours)
            heapq.heappush(running, (slot.end, task.order, slot))
            yield slot

        now = running[0][0]
        while running and running[0][0] == now:
            _, _, slot = heapq.heappop(running)
            idle.append(slot.worker)
            for name in dependents[slot.task.id]:
                missing[name] -= 1
                if missing[name] == 0:
                    ready.append(tasks[name])


def summarize(slots, worker_count):
    end = max(slot.end for slot in slots)
    busy = sum(slot.task.hours for slot in slots)
    late = [slot for slot in slots if slot.lateness]
    return {
        "finish": end,
        "late": len(late),
        "penalty": sum(slot.lateness * slot.task.value for slot in late),
        "busy": f"{100 * busy / (end * worker_count):.0f}%",
    }


# Commands

def add_worker(project, args):
    if not args:
        raise PlanError("worker needs a name")
    name, *skills = args
    if name in project.workers:
        raise PlanError(f"worker '{name}' already exists")
    project.workers[name] = frozenset(skills)


def add_task(project, args):
    if len(args) < 2:
        raise PlanError("task needs an id and a number of hours")
    name, hours, *options = args
    if name in project.tasks:
        raise PlanError(f"task '{name}' already exists")
    given = {}
    for option in options:
        key, equals, value = option.partition("=")
        if key not in ("skill", "after", "due", "value") or not value:
            raise PlanError(f"bad option '{option}'")
        if key in given:
            raise PlanError(f"option '{key}' is given twice")
        given[key] = value
    after = tuple(dict.fromkeys(given["after"].split(","))) if "after" in given else ()
    project.tasks[name] = Task(
        id=name,
        hours=whole_number(hours, "hours"),
        skill=given.get("skill"),
        after=after,
        due=whole_number(given["due"], "due") if "due" in given else None,
        value=whole_number(given.get("value", "1"), "value"),
        order=len(project.tasks),
    )


def show_plan(project, args):
    if len(args) != 1 or args[0] not in POLICIES:
        raise PlanError(f"plan needs one of: {', '.join(POLICIES)}")
    slots = list(simulate(project, POLICIES[args[0]]))
    print(f"plan ({args[0]})")
    width = max(len(name) for name in project.workers)
    end = max(slot.end for slot in slots)
    scale = -(-end // 60)  # hours per chart column, so that charts stay narrow
    for name in project.workers:
        chart = ["."] * -(-end // scale)
        for slot in slots:
            if slot.worker == name:
                for hour in range(slot.start, slot.end):
                    chart[hour // scale] = slot.task.id[0]
        print(f"  {name:<{width}} {''.join(chart)}")
    for slot in slots:
        note = f"  late by {slot.lateness}" if slot.lateness else ""
        print(f"  {slot.start:>4} - {slot.end:<4} {slot.task.id:<10} {slot.worker}{note}")
    summary = summarize(slots, len(project.workers))
    print("  " + ", ".join(f"{key} {value}" for key, value in summary.items()))


def show_comparison(project, args):
    if args:
        raise PlanError("compare takes no arguments")
    rows = {
        name: summarize(list(simulate(project, policy)), len(project.workers))
        for name, policy in POLICIES.items()
    }
    print("compare    finish  late  penalty  busy")
    for name, row in rows.items():
        print(f"  {name:<9}{row['finish']:>6}{row['late']:>6}{row['penalty']:>9}{row['busy']:>6}")
    best = min(rows, key=lambda name: (rows[name]["penalty"], rows[name]["finish"]))
    print(f"  best: {best}")


def show_path(project, args):
    if args:
        raise PlanError("path takes no arguments")
    if not project.tasks:
        raise PlanError("there are no tasks")
    tasks = project.tasks
    tail, start = tail_lengths(tasks), earliest_starts(tasks)
    total = max(tail.values())
    print(f"critical path ({total} hours)")
    chain = []
    for name in sorted(tasks, key=start.get):
        chain_end = sum(tasks[c].hours for c in chain)
        follows = not chain or chain[-1] in tasks[name].after
        if follows and start[name] == chain_end and start[name] + tail[name] == total:
            chain.append(name)
    print(f"  {' > '.join(chain)}")
    for name in tasks:
        slack = total - start[name] - tail[name]
        if slack:
            print(f"  {name} can slip by {slack}")


def reset(project, args):
    project.tasks.clear()
    project.workers.clear()


COMMANDS = {
    "worker": add_worker,
    "task": add_task,
    "plan": show_plan,
    "compare": show_comparison,
    "path": show_path,
    "reset": reset,
}


def main():
    project = Project({}, {})
    for number, line in enumerate(sys.stdin, start=1):
        command, *args = line.partition("#")[0].split() or [None]
        if command is None:
            continue
        try:
            if command not in COMMANDS:
                raise PlanError(f"unknown command '{command}'")
            COMMANDS[command](project, args)
        except PlanError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
