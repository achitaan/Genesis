"""Replay one access trace against several cache replacement policies.

Commands:
    cache POLICY CAPACITY [ttl=N]   add a cache to compare
    get KEY                         read; a miss loads the key
    set KEY                         write; inserts or refreshes
    del KEY                         invalidate
    scan PREFIX N                   read PREFIX0 .. PREFIX(N-1)
    mark LABEL                      print a snapshot of hit counts
    dump                            print what each cache holds
Every get, set and del advances a logical clock used by ttl.
"""

import sys
from collections import Counter, OrderedDict, defaultdict, deque

POLICIES = {}


class Cache:
    """Common bookkeeping. Subclasses decide which key to evict."""

    label = None

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.label:
            POLICIES[cls.label] = cls

    def __init__(self, capacity, ttl=None):
        self.capacity = capacity
        self.ttl = ttl
        self.born = {}
        self.stats = Counter()

    def __contains__(self, key):
        return key in self.born

    def __len__(self):
        return len(self.born)

    @property
    def name(self):
        suffix = f"/ttl={self.ttl}" if self.ttl else ""
        return f"{self.label}({self.capacity}){suffix}"

    def _fresh(self, key, now):
        if key not in self:
            return False
        if self.ttl is not None and now - self.born[key] >= self.ttl:
            self.stats["expired"] += 1
            self.invalidate(key)
            return False
        return True

    def read(self, key, now):
        if self._fresh(key, now):
            self.stats["hit"] += 1
            self.touch(key)
        else:
            self.stats["miss"] += 1
            self._insert(key, now)

    def write(self, key, now):
        if self._fresh(key, now):
            self.born[key] = now
            self.touch(key)
        else:
            self._insert(key, now)

    def _insert(self, key, now):
        if len(self) >= self.capacity:
            victim = self.evict(key)
            del self.born[victim]
            self.stats["evicted"] += 1
        self.born[key] = now
        self.admit(key)

    def invalidate(self, key):
        if key in self:
            del self.born[key]
            self.forget(key)

    # hooks
    def touch(self, key):
        raise NotImplementedError

    def admit(self, key):
        raise NotImplementedError

    def evict(self, incoming):
        raise NotImplementedError

    def forget(self, key):
        raise NotImplementedError

    def contents(self):
        raise NotImplementedError


class FIFO(Cache):
    label = "fifo"

    def __init__(self, capacity, ttl=None):
        super().__init__(capacity, ttl)
        self.order = deque()

    def touch(self, key):
        pass

    def admit(self, key):
        self.order.append(key)

    def evict(self, incoming):
        return self.order.popleft()

    def forget(self, key):
        self.order.remove(key)

    def contents(self):
        return list(self.order)


class LRU(Cache):
    label = "lru"

    def __init__(self, capacity, ttl=None):
        super().__init__(capacity, ttl)
        self.order = OrderedDict()

    def touch(self, key):
        self.order.move_to_end(key)

    def admit(self, key):
        self.order[key] = None

    def evict(self, incoming):
        key, _ = self.order.popitem(last=False)
        return key

    def forget(self, key):
        del self.order[key]

    def contents(self):
        return list(self.order)


class LFU(Cache):
    """Least frequently used, oldest first among equals."""

    label = "lfu"

    def __init__(self, capacity, ttl=None):
        super().__init__(capacity, ttl)
        self.freq = {}
        self.buckets = defaultdict(OrderedDict)

    def _unlink(self, key):
        count = self.freq.pop(key)
        del self.buckets[count][key]
        if not self.buckets[count]:
            del self.buckets[count]
        return count

    def _link(self, key, count):
        self.freq[key] = count
        self.buckets[count][key] = None

    def touch(self, key):
        self._link(key, self._unlink(key) + 1)

    def admit(self, key):
        self._link(key, 1)

    def evict(self, incoming):
        victim = next(iter(self.buckets[min(self.buckets)]))
        self._unlink(victim)
        return victim

    def forget(self, key):
        self._unlink(key)

    def contents(self):
        return [f"{k}:{n}" for n in sorted(self.buckets) for k in self.buckets[n]]


class Clock(Cache):
    """Second-chance ring with one reference bit per slot."""

    label = "clock"

    def __init__(self, capacity, ttl=None):
        super().__init__(capacity, ttl)
        self.ring = deque()  # [key, referenced]; the hand is at the left

    def _find(self, key):
        return next(i for i, slot in enumerate(self.ring) if slot[0] == key)

    def touch(self, key):
        self.ring[self._find(key)][1] = True

    def admit(self, key):
        self.ring.append([key, False])

    def evict(self, incoming):
        while self.ring[0][1]:
            self.ring[0][1] = False
            self.ring.rotate(-1)
        return self.ring.popleft()[0]

    def forget(self, key):
        del self.ring[self._find(key)]

    def contents(self):
        return [k + ("*" if ref else "") for k, ref in self.ring]


class TwoQueue(Cache):
    """Simplified 2Q: new keys wait in a FIFO; keys seen again are promoted."""

    label = "2q"

    def __init__(self, capacity, ttl=None):
        super().__init__(capacity, ttl)
        self.recent = OrderedDict()
        self.main = OrderedDict()
        self.ghost = OrderedDict()
        self.recent_limit = max(1, capacity // 4)
        self.ghost_limit = max(1, capacity // 2)

    def touch(self, key):
        if key in self.main:
            self.main.move_to_end(key)

    def admit(self, key):
        if key in self.ghost:
            del self.ghost[key]
            self.main[key] = None
        else:
            self.recent[key] = None

    def evict(self, incoming):
        if len(self.recent) > self.recent_limit or not self.main:
            victim, _ = self.recent.popitem(last=False)
            self.ghost[victim] = None
            if len(self.ghost) > self.ghost_limit:
                self.ghost.popitem(last=False)
        else:
            victim, _ = self.main.popitem(last=False)
        return victim

    def forget(self, key):
        self.recent.pop(key, None)
        self.main.pop(key, None)

    def contents(self):
        return [*self.recent, "|", *self.main]


def optimal_hits(trace, capacity):
    """Belady's algorithm: the best any cache of this size could do (ttl ignored)."""
    upcoming = defaultdict(deque)
    for i, (op, key) in enumerate(trace):
        if op != "del":
            upcoming[key].append(i)
    held, hits = set(), 0
    never = len(trace)
    for op, key in trace:
        if op == "del":
            held.discard(key)
            continue
        upcoming[key].popleft()
        if key in held:
            hits += op == "get"
            continue
        if len(held) >= capacity:
            victim = max(held, key=lambda k: (upcoming[k][0] if upcoming[k] else never, k))
            held.remove(victim)
        held.add(key)
    return hits


class Lab:
    def __init__(self):
        self.caches = []
        self.trace = []
        self.clock = 0
        self.popularity = Counter()

    def command(self, words):
        verb, *args = words
        handler = getattr(self, f"do_{verb}", None)
        if handler is None:
            raise ValueError(f"unknown command '{verb}'")
        handler(args)

    @staticmethod
    def _expect(args, count, usage):
        if len(args) != count:
            raise ValueError(f"usage: {usage}")

    @staticmethod
    def _positive(text):
        if not text.isdigit() or int(text) == 0:
            raise ValueError(f"'{text}' is not a positive integer")
        return int(text)

    def do_cache(self, args):
        if len(args) not in (2, 3):
            raise ValueError("usage: cache POLICY CAPACITY [ttl=N]")
        policy, size, *extra = args
        if policy not in POLICIES:
            known = ", ".join(sorted(POLICIES))
            raise ValueError(f"no policy '{policy}' (have {known})")
        ttl = None
        if extra:
            key, _, value = extra[0].partition("=")
            if key != "ttl":
                raise ValueError(f"unknown option '{extra[0]}'")
            ttl = self._positive(value)
        if self.trace:
            raise ValueError("caches must be declared before the first access")
        self.caches.append(POLICIES[policy](self._positive(size), ttl))

    def _access(self, op, key):
        self.clock += 1
        self.trace.append((op, key))
        if op == "get":
            self.popularity[key] += 1
        for cache in self.caches:
            if op == "get":
                cache.read(key, self.clock)
            elif op == "set":
                cache.write(key, self.clock)
            else:
                cache.invalidate(key)

    def do_get(self, args):
        self._expect(args, 1, "get KEY")
        self._access("get", args[0])

    def do_set(self, args):
        self._expect(args, 1, "set KEY")
        self._access("set", args[0])

    def do_del(self, args):
        self._expect(args, 1, "del KEY")
        self._access("del", args[0])

    def do_scan(self, args):
        self._expect(args, 2, "scan PREFIX N")
        prefix, n = args[0], self._positive(args[1])
        if n > 1000:
            raise ValueError("scan is limited to 1000 keys")
        for i in range(n):
            self._access("get", f"{prefix}{i}")

    def do_mark(self, args):
        label = " ".join(args) or "checkpoint"
        scores = "  ".join(f"{c.name}={c.stats['hit']}" for c in self.caches)
        print(f"[{label} @ {self.clock}] hits: {scores or 'no caches'}")

    def do_dump(self, args):
        self._expect(args, 0, "dump")
        for cache in self.caches:
            print(f"  {cache.name:<16} {' '.join(cache.contents()) or '(empty)'}")

    def summary(self):
        reads = sum(op == "get" for op, _ in self.trace)
        print(f"\n{len(self.trace)} accesses, {reads} reads, {len(self.popularity)} distinct keys read")
        if not self.caches or not reads:
            print("nothing to compare")
            return
        top = sorted(self.popularity.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        print("hottest:", ", ".join(f"{k} x{n}" for k, n in top))
        print(f"{'cache':<16}{'hits':>6}{'misses':>8}{'ratio':>8}{'evict':>7}{'expire':>8}{'of best':>9}")
        best_for = {}
        ranked = sorted(self.caches, key=lambda c: (-c.stats["hit"], c.name))
        for cache in ranked:
            if cache.capacity not in best_for:
                best_for[cache.capacity] = optimal_hits(self.trace, cache.capacity)
            best = best_for[cache.capacity]
            hit, miss = cache.stats["hit"], cache.stats["miss"]
            relative = f"{hit / best:.0%}" if best else "n/a"
            print(f"{cache.name:<16}{hit:>6}{miss:>8}{hit / reads:>8.1%}"
                  f"{cache.stats['evicted']:>7}{cache.stats['expired']:>8}{relative:>9}")
        for capacity, best in sorted(best_for.items()):
            print(f"optimal for size {capacity}: {best} hits")


def main():
    lab = Lab()
    errors = 0
    for lineno, line in enumerate(sys.stdin, 1):
        words = line.partition("#")[0].split()
        if not words:
            continue
        try:
            lab.command(words)
        except ValueError as err:
            errors += 1
            print(f"error on line {lineno}: {err}")
    lab.summary()
    if errors:
        print(f"{errors} input line(s) rejected")


if __name__ == "__main__":
    main()
