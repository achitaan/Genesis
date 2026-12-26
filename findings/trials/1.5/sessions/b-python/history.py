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
        f = line.split()
        if not f:
            continue
        job = jobs.setdefault(f[0], ["queued", 0, 0])
        if f[1] in EDGES.get(job[0], ()):
            job[0] = f[1]
            job[1] += 1
        else:
            job[2] += 1
    for k in sorted(jobs):
        s, a, r = jobs[k]
        print(k, s, a, r, int(s in TERMINAL))


main()
