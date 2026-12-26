import sys

EDGES = {
    'queued': 'dispatching cancelled',
    'dispatching': 'dispatching queued provisioning failed terminating cancelling',
    'provisioning': 'running failed terminating cancelling',
    'running': 'uploading timed_out terminating cancelling',
    'uploading': 'completed failed terminating cancelling',
    'terminating': 'failed timed_out completed cancelling',
    'cancelling': 'cancelled',
}
EDGES = {k: set(v.split()) for k, v in EDGES.items()}
TERMINAL = {'cancelled', 'completed', 'timed_out', 'failed'}


def main():
    jobs = {}
    for line in sys.stdin.read().split('\n'):
        f = line.split()
        if not f:
            continue
        ident, state = f
        job = jobs.setdefault(ident, ['queued', 0, 0])
        if state in EDGES.get(job[0], ()):
            job[0] = state
            job[1] += 1
        else:
            job[2] += 1
    for ident in sorted(jobs):
        state, ok, bad = jobs[ident]
        print(ident, state, ok, bad, int(state in TERMINAL))


if __name__ == '__main__':
    main()
