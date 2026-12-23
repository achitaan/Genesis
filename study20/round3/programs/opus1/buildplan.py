"""Schedule build steps with dependencies on parallel workers."""

import sys


def parse(lines):
    """Return the worker count, task durations and task dependencies."""
    workers = int(lines[0])
    durations = {}
    dependencies = {}
    for line in lines[1:]:
        head, _, tail = line.partition(":")
        name, duration = head.split()
        durations[name] = int(duration)
        dependencies[name] = set(tail.split())
    return workers, durations, dependencies


def main():
    lines = [line for line in sys.stdin.read().splitlines() if line.strip()]
    workers, durations, dependencies = parse(lines)

    now = 0
    free = set(range(1, workers + 1))
    pending = sorted(durations)  # tasks not started yet, alphabetically
    running = []  # (end time, worker, task)
    finished = set()

    while True:
        ready = [task for task in pending if dependencies[task] <= finished]
        # zip() stops when either the ready tasks or the free workers run out.
        for task, worker in zip(ready, sorted(free)):
            end = now + durations[task]
            print(f"{now}-{end} w{worker} {task}")
            running.append((end, worker, task))
            free.remove(worker)
            pending.remove(task)

        if not running:
            break

        now = min(running)[0]
        for end, worker, task in running:
            if end == now:
                finished.add(task)
                free.add(worker)
        running = [entry for entry in running if entry[0] > now]

    if pending:
        print("stuck: " + ", ".join(pending))
    else:
        print(f"done at {now}")


if __name__ == "__main__":
    main()
