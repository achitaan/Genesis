"""Schedule build steps with dependencies on parallel workers."""
import heapq
import sys


def main():
    worker_count = int(sys.stdin.readline())
    durations = {}
    waiting = {}  # task not yet started -> its unfinished dependencies
    for line in sys.stdin:
        if not line.strip():
            continue
        head, deps = line.split(":")
        task, duration = head.split()
        durations[task] = int(duration)
        waiting[task] = set(deps.split())

    free = list(range(1, worker_count + 1))  # heap of worker numbers
    running = []  # heap of (end time, worker, task)
    now = 0
    while True:
        ready = sorted(task for task, deps in waiting.items() if not deps)
        for task in ready[:len(free)]:
            worker = heapq.heappop(free)
            end = now + durations[task]
            heapq.heappush(running, (end, worker, task))
            del waiting[task]
            print(f"{now}-{end} w{worker} {task}")

        if not running:
            break

        # Advance to the next finishing time and complete everything due then.
        now = running[0][0]
        while running and running[0][0] == now:
            _, worker, finished = heapq.heappop(running)
            heapq.heappush(free, worker)
            for deps in waiting.values():
                deps.discard(finished)

    if waiting:
        print("stuck: " + ", ".join(sorted(waiting)))
    else:
        print(f"done at {now}")


if __name__ == "__main__":
    main()
