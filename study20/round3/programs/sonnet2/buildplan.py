#!/usr/bin/env python3
"""Schedule build tasks with dependencies onto parallel workers."""
import heapq
import sys


def main():
    lines = [line for line in sys.stdin.read().splitlines() if line.strip()]
    worker_count = int(lines[0])

    durations = {}
    dependencies = {}
    for line in lines[1:]:
        head, _, tail = line.partition(":")
        name, duration = head.split()
        durations[name] = int(duration)
        dependencies[name] = set(tail.split())

    dependents = {name: [] for name in durations}
    for name, deps in dependencies.items():
        for dep in deps:
            dependents[dep].append(name)

    remaining = {name: len(deps) for name, deps in dependencies.items()}
    ready = [name for name, count in remaining.items() if count == 0]
    heapq.heapify(ready)
    # There are never more busy workers than tasks, so cap the pool.
    free = list(range(1, min(worker_count, len(durations)) + 1))
    running = []  # heap of (end, worker, task)
    started = set()
    now = 0

    while True:
        while ready and free:
            task = heapq.heappop(ready)
            worker = heapq.heappop(free)
            end = now + durations[task]
            heapq.heappush(running, (end, worker, task))
            started.add(task)
            print(f"{now}-{end} w{worker} {task}")
        if not running:
            break
        now = running[0][0]
        while running and running[0][0] == now:
            _, worker, task = heapq.heappop(running)
            heapq.heappush(free, worker)
            for dependent in dependents[task]:
                remaining[dependent] -= 1
                if remaining[dependent] == 0:
                    heapq.heappush(ready, dependent)

    stuck = sorted(set(durations) - started)
    if stuck:
        print("stuck: " + ", ".join(stuck))
    else:
        print(f"done at {now}")


if __name__ == "__main__":
    main()
