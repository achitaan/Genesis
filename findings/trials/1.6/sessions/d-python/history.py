import sys

EDGES = {
    "queued": "dispatching cancelled",
    "dispatching": "dispatching queued provisioning failed terminating cancelling",
    "provisioning": "running failed terminating cancelling",
    "running": "uploading timed_out terminating cancelling",
    "uploading": "completed failed terminating cancelling",
    "terminating": "failed timed_out completed cancelling",
    "cancelling": "cancelled",
}
ALLOWED = {k: frozenset(v.split()) for k, v in EDGES.items()}
TERMINAL = {"cancelled", "completed", "timed_out", "failed"}


def main():
    jobs = {}
    for line in sys.stdin.read().splitlines():
        f = line.split()
        if not f:
            continue
        key, nxt = f
        job = jobs.setdefault(key, ["queued", 0, 0])
        if nxt in ALLOWED.get(job[0], ()):
            job[0] = nxt
            job[1] += 1
        else:
            job[2] += 1
    for key in sorted(jobs):
        state, ok, bad = jobs[key]
        print(key, state, ok, bad, int(state in TERMINAL))


if __name__ == "__main__":
    main()
