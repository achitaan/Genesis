import sys

EDGES = {
    "queued": {"dispatching", "cancelled"},
    "dispatching": {"dispatching", "queued", "provisioning", "failed",
                    "terminating", "cancelling"},
    "provisioning": {"running", "failed", "terminating", "cancelling"},
    "running": {"uploading", "timed_out", "terminating", "cancelling"},
    "uploading": {"completed", "failed", "terminating", "cancelling"},
    "terminating": {"failed", "timed_out", "completed", "cancelling"},
    "cancelling": {"cancelled"},
}
TERMINAL = {"cancelled", "completed", "timed_out", "failed"}


def main():
    jobs = {}
    for line in sys.stdin.read().split("\n"):
        fields = line.split()
        if not fields:
            continue
        job, state = fields
        record = jobs.setdefault(job, ["queued", 0, 0])
        if state in EDGES.get(record[0], ()):
            record[0] = state
            record[1] += 1
        else:
            record[2] += 1
    for job in sorted(jobs):
        state, accepted, rejected = jobs[job]
        print(job, state, accepted, rejected, int(state in TERMINAL))


if __name__ == "__main__":
    main()
