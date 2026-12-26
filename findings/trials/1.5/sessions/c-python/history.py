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
EDGES = {state: set(nexts.split()) for state, nexts in EDGES.items()}
TERMINAL = {"cancelled", "completed", "timed_out", "failed"}


def main():
    jobs = {}
    for line in sys.stdin.read().splitlines():
        if not line.strip():
            continue
        job, target = line.split()
        entry = jobs.setdefault(job, ["queued", 0, 0])
        if target in EDGES.get(entry[0], ()):
            entry[0] = target
            entry[1] += 1
        else:
            entry[2] += 1
    out = []
    for job in sorted(jobs):
        state, accepted, rejected = jobs[job]
        out.append(f"{job} {state} {accepted} {rejected} {int(state in TERMINAL)}")
    if out:
        print("\n".join(out))


if __name__ == "__main__":
    main()
