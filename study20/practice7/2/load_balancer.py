"""Tick-based simulation of a load balancer in front of a pool of backends.

    backend NAME weight=W slots=S queue=Q
    strategy round_robin|weighted|least_conn|hash
    limit CLIENT rate=R burst=B        token bucket, R tokens per tick
    health fall=F rise=U               probe thresholds
    req CLIENT PATH cost=C [xN]        N identical requests arriving now
    down NAME / up NAME                real state of a backend (seen by probes)
    drain NAME                         stop sending new work
    tick [N]                           advance time
    status
"""

import sys
import zlib
from bisect import bisect_right
from collections import Counter, deque
from itertools import count

VNODES = 40


class Backend:
    def __init__(self, name, weight=1, slots=2, queue=4):
        self.name = name
        self.weight = weight
        self.slots = slots
        self.queue_limit = queue
        self.alive = True      # ground truth
        self.healthy = True    # what the balancer believes
        self.draining = False
        self.streak = 0
        self.active = []       # [remaining ticks, request]
        self.waiting = deque()
        self.served = 0

    @property
    def load(self):
        return len(self.active) + len(self.waiting)

    @property
    def eligible(self):
        return self.healthy and not self.draining

    @property
    def full(self):
        return len(self.active) >= self.slots and len(self.waiting) >= self.queue_limit

    def accept(self, request):
        if len(self.active) < self.slots:
            self.active.append([request["cost"], request])
        else:
            self.waiting.append(request)

    def work(self):
        """Advance one tick and return the requests that completed."""
        finished = []
        for job in self.active:
            job[0] -= 1
            if job[0] == 0:
                finished.append(job[1])
        self.active = [job for job in self.active if job[0] > 0]
        while self.waiting and len(self.active) < self.slots:
            request = self.waiting.popleft()
            self.active.append([request["cost"], request])
        self.served += len(finished)
        return finished


def round_robin():
    cursor = count()

    def pick(candidates, request):
        return candidates[next(cursor) % len(candidates)]

    return pick


def weighted():
    """Smooth weighted round robin, as popularised by nginx."""
    credit = Counter()

    def pick(candidates, request):
        total = sum(b.weight for b in candidates)
        for backend in candidates:
            credit[backend.name] += backend.weight
        chosen = max(candidates, key=lambda b: credit[b.name])
        credit[chosen.name] -= total
        return chosen

    return pick


def least_conn():
    def pick(candidates, request):
        return min(candidates, key=lambda b: (b.load / b.weight, b.name))

    return pick


def consistent_hash():
    def point(text):
        return zlib.crc32(text.encode())

    def pick(candidates, request):
        ring = sorted((point(f"{b.name}#{i}"), b.name) for b in candidates for i in range(VNODES * b.weight))
        index = bisect_right(ring, (point(request["client"]), "")) % len(ring)
        owner = ring[index][1]
        return next(b for b in candidates if b.name == owner)

    return pick


STRATEGIES = {
    "round_robin": round_robin,
    "weighted": weighted,
    "least_conn": least_conn,
    "hash": consistent_hash,
}


class Bucket:
    def __init__(self, rate, burst):
        self.rate, self.burst = rate, burst
        self.tokens = burst

    def refill(self):
        self.tokens = min(self.burst, self.tokens + self.rate)

    def take(self):
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False


def settings(words, **allowed):
    """Parse key=value words over the defaults given as keyword arguments."""
    result = dict(allowed)
    for word in words:
        key, _, value = word.partition("=")
        if key not in result:
            raise ValueError(f"unknown setting '{word}'")
        number = float(value) if isinstance(result[key], float) else int(value)
        if number <= 0:
            raise ValueError(f"{key} must be positive")
        result[key] = number
    return result


class Balancer:
    def __init__(self):
        self.backends = {}
        self.strategy_name = "round_robin"
        self.pick = round_robin()
        self.buckets = {}
        self.fall, self.rise = 2, 2
        self.clock = 0
        self.ids = count(1)
        self.outcomes = Counter()
        self.latencies = []
        self.affinity = {}
        self.moved = 0

    def backend(self, name):
        if name not in self.backends:
            raise ValueError(f"no backend named {name}")
        return self.backends[name]

    def event(self, text):
        print(f"[{self.clock:>3}] {text}")

    def dispatch(self, request, excluded=()):
        candidates = [b for b in self.backends.values()
                      if b.eligible and not b.full and b.name not in excluded]
        if not candidates:
            self.outcomes["no_backend"] += 1
            return None
        chosen = self.pick(candidates, request)
        if not chosen.alive:
            # a connection error: retry once elsewhere
            self.outcomes["conn_error"] += 1
            self.record_probe(chosen, False)
            if request["retried"]:
                return None
            request["retried"] = True
            return self.dispatch(request, {*excluded, chosen.name})
        previous = self.affinity.get(request["client"])
        if previous and previous != chosen.name:
            self.moved += 1
        self.affinity[request["client"]] = chosen.name
        chosen.accept(request)
        return chosen

    def arrive(self, client, path, cost, copies):
        placed = Counter()
        for _ in range(copies):
            bucket = self.buckets.get(client)
            if bucket and not bucket.take():
                self.outcomes["throttled"] += 1
                placed["throttled"] += 1
                continue
            request = {"id": next(self.ids), "client": client, "path": path,
                       "cost": cost, "born": self.clock, "retried": False}
            target = self.dispatch(request)
            placed[target.name if target else "rejected"] += 1
        summary = ", ".join(f"{k} x{v}" if v > 1 else k for k, v in placed.items())
        self.event(f"{client} {path} -> {summary}")

    def record_probe(self, backend, success):
        if success == backend.healthy:
            backend.streak = 0
            return
        backend.streak += 1
        if backend.streak < (self.rise if success else self.fall):
            return
        backend.healthy, backend.streak = success, 0
        self.event(f"{backend.name} marked {'healthy' if success else 'UNHEALTHY'}")
        if not success:
            orphans = [job[1] for job in backend.active] + list(backend.waiting)
            backend.active.clear()
            backend.waiting.clear()
            for request in orphans:
                if self.dispatch(request, {backend.name}):
                    self.outcomes["failed_over"] += 1

    def tick(self):
        self.clock += 1
        for backend in self.backends.values():
            self.record_probe(backend, backend.alive)
        for backend in self.backends.values():
            if not backend.alive:
                continue
            for request in backend.work():
                self.outcomes["ok"] += 1
                self.latencies.append(self.clock - request["born"])
        for bucket in self.buckets.values():
            bucket.refill()

    def status(self):
        self.event(f"status ({self.strategy_name})")
        for b in self.backends.values():
            state = "draining" if b.draining else "up" if b.healthy else "unhealthy"
            print(f"      {b.name:<6} {state:<9} active {len(b.active)}/{b.slots} "
                  f"queued {len(b.waiting)}/{b.queue_limit} served {b.served}")

    def execute(self, verb, args):
        if verb == "backend" and args:
            if args[0] in self.backends:
                raise ValueError(f"backend {args[0]} already exists")
            self.backends[args[0]] = Backend(args[0], **settings(args[1:], weight=1, slots=2, queue=4))
        elif verb == "strategy" and len(args) == 1:
            if args[0] not in STRATEGIES:
                raise ValueError(f"unknown strategy {args[0]}")
            self.strategy_name, self.pick = args[0], STRATEGIES[args[0]]()
            self.event(f"strategy is now {args[0]}")
        elif verb == "limit" and args:
            self.buckets[args[0]] = Bucket(**settings(args[1:], rate=1.0, burst=5.0))
        elif verb == "health":
            thresholds = settings(args, fall=self.fall, rise=self.rise)
            self.fall, self.rise = thresholds["fall"], thresholds["rise"]
        elif verb == "req" and len(args) >= 2:
            client, path, *rest = args
            copies = 1
            if rest and rest[-1].startswith("x"):
                copies = int(rest.pop()[1:])
                if not 1 <= copies <= 100:
                    raise ValueError("repeat must be 1..100")
            self.arrive(client, path, settings(rest, cost=1)["cost"], copies)
        elif verb in ("down", "up") and len(args) == 1:
            self.backend(args[0]).alive = verb == "up"
            self.event(f"{args[0]} goes {verb}")
        elif verb == "drain" and len(args) == 1:
            self.backend(args[0]).draining = True
            self.event(f"draining {args[0]}")
        elif verb == "tick" and len(args) <= 1:
            steps = int(args[0]) if args else 1
            if not 1 <= steps <= 1000:
                raise ValueError("tick count must be 1..1000")
            for _ in range(steps):
                self.tick()
        elif verb == "status" and not args:
            self.status()
        else:
            raise ValueError(f"cannot understand '{' '.join([verb, *args])}'")

    def report(self):
        in_flight = sum(b.load for b in self.backends.values())
        print("\n== report ==")
        for name in ("ok", "throttled", "no_backend", "conn_error", "failed_over"):
            print(f"{name:<12}{self.outcomes[name]}")
        print(f"{'in flight':<12}{in_flight}")
        if self.latencies:
            ordered = sorted(self.latencies)
            middle = ordered[len(ordered) // 2]
            print(f"latency ticks: median {middle}, max {ordered[-1]}, "
                  f"mean {sum(ordered) / len(ordered):.2f}")
        print(f"client moves between backends: {self.moved}")
        for backend in sorted(self.backends.values(), key=lambda b: -b.served):
            print(f"  {backend.name}: {backend.served} " + "*" * min(backend.served, 40))


def main():
    balancer = Balancer()
    for number, line in enumerate(sys.stdin, 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            balancer.execute(words[0], words[1:])
        except ValueError as problem:
            print(f"input line {number}: {problem}")
    balancer.report()


if __name__ == "__main__":
    main()
