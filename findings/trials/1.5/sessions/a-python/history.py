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
    for line in sys.stdin:
        fields = line.split()
        if not fields:
            continue
        job = jobs.setdefault(fields[0], ["queued", 0, 0])
        if fields[1] in EDGES.get(job[0], ()):
            job[0] = fields[1]
            job[1] += 1
        else:
            job[2] += 1
    for name in sorted(jobs):
        state, accepted, rejected = jobs[name]
        print(name, state, accepted, rejected, int(state in TERMINAL))


main()
