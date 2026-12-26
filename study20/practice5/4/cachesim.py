#!/usr/bin/env python3
"""Replay key accesses against several cache eviction policies side by side.

Commands:
    cache NAME POLICY CAPACITY   create a cache (lru, fifo, lfu, clock, 2q)
    get KEY [KEY ...]            read keys through every cache
    put KEY [KEY ...]            write keys through every cache
    del KEY                      invalidate a key everywhere
    scan PREFIX START END        read PREFIX<START> .. PREFIX<END>
    show [NAME]                  contents, in eviction order
    stats                        hit ratios
    reset                        clear counters, keep contents
"""

import sys
from abc import ABC, abstractmethod
from collections import OrderedDict, defaultdict, deque


class Cache(ABC):
    """Bookkeeping shared by all policies; subclasses decide what to evict."""

    def __init__(self, name: str, capacity: int):
        self.name = name
        self.capacity = capacity
        self.dirty = set()
        self.clear_stats()

    def clear_stats(self):
        self.hits = self.misses = self.evictions = self.writebacks = 0

    def access(self, key, write=False):
        hit = key in self
        if hit:
            self.hits += 1
            self.touch(key)
        else:
            self.misses += 1
            if len(self) >= self.capacity:
                self._drop(self.evict())
            self.insert(key)
        if write:
            self.dirty.add(key)
        return hit

    def _drop(self, victim):
        self.evictions += 1
        if victim in self.dirty:
            self.writebacks += 1
            self.dirty.discard(victim)

    def invalidate(self, key):
        if key not in self:
            return False
        self.remove(key)
        self.dirty.discard(key)
        return True

    @property
    def ratio(self):
        total = self.hits + self.misses
        return self.hits / total if total else 0.0

    def describe(self):
        return " ".join(k + ("*" if k in self.dirty else "") for k in self.keys())

    @abstractmethod
    def __contains__(self, key): ...

    @abstractmethod
    def __len__(self): ...

    @abstractmethod
    def keys(self):
        """Keys, next victim first."""

    @abstractmethod
    def touch(self, key): ...

    @abstractmethod
    def insert(self, key): ...

    @abstractmethod
    def evict(self):
        """Remove and return one key."""

    @abstractmethod
    def remove(self, key): ...


class FifoCache(Cache):
    def __init__(self, name, capacity):
        super().__init__(name, capacity)
        self.entries = OrderedDict()

    def __contains__(self, key):
        return key in self.entries

    def __len__(self):
        return len(self.entries)

    def keys(self):
        return list(self.entries)

    def touch(self, key):
        pass

    def insert(self, key):
        self.entries[key] = None

    def evict(self):
        key, _ = self.entries.popitem(last=False)
        return key

    def remove(self, key):
        del self.entries[key]


class LruCache(FifoCache):
    def touch(self, key):
        self.entries.move_to_end(key)


class LfuCache(Cache):
    """Least frequently used, breaking ties by least recent use."""

    def __init__(self, name, capacity):
        super().__init__(name, capacity)
        self.count = {}
        self.buckets = defaultdict(OrderedDict)

    def __contains__(self, key):
        return key in self.count

    def __len__(self):
        return len(self.count)

    def keys(self):
        return [k for n in sorted(self.buckets) for k in self.buckets[n]]

    def touch(self, key):
        n = self.count[key]
        self._unlink(key)
        self.count[key] = n + 1
        self.buckets[n + 1][key] = None

    def insert(self, key):
        self.count[key] = 1
        self.buckets[1][key] = None

    def evict(self):
        lowest = min(self.buckets)
        key = next(iter(self.buckets[lowest]))
        self.remove(key)
        return key

    def remove(self, key):
        self._unlink(key)
        del self.count[key]

    def _unlink(self, key):
        n = self.count[key]
        del self.buckets[n][key]
        if not self.buckets[n]:
            del self.buckets[n]


class ClockCache(Cache):
    """Second-chance algorithm: a queue of keys with one reference bit each."""

    def __init__(self, name, capacity):
        super().__init__(name, capacity)
        self.ring = deque()
        self.referenced = {}

    def __contains__(self, key):
        return key in self.referenced

    def __len__(self):
        return len(self.ring)

    def keys(self):
        return list(self.ring)

    def touch(self, key):
        self.referenced[key] = True

    def insert(self, key):
        self.ring.append(key)
        self.referenced[key] = False

    def evict(self):
        while self.referenced[self.ring[0]]:
            self.referenced[self.ring[0]] = False
            self.ring.rotate(-1)
        key = self.ring.popleft()
        del self.referenced[key]
        return key

    def remove(self, key):
        self.ring.remove(key)
        del self.referenced[key]


class TwoQueueCache(Cache):
    """New keys wait on probation; a second use promotes them."""

    def __init__(self, name, capacity):
        super().__init__(name, capacity)
        self.probation = OrderedDict()
        self.protected = OrderedDict()

    def __contains__(self, key):
        return key in self.probation or key in self.protected

    def __len__(self):
        return len(self.probation) + len(self.protected)

    def keys(self):
        return [*self.probation, *self.protected]

    def touch(self, key):
        if key in self.probation:
            del self.probation[key]
            self.protected[key] = None
        else:
            self.protected.move_to_end(key)

    def insert(self, key):
        self.probation[key] = None

    def evict(self):
        # Keep at least a quarter of the space for newcomers.
        share = max(1, self.capacity // 4)
        if len(self.probation) >= share or not self.protected:
            return self.probation.popitem(last=False)[0]
        return self.protected.popitem(last=False)[0]

    def remove(self, key):
        self.probation.pop(key, None)
        self.protected.pop(key, None)


POLICIES = {
    "fifo": FifoCache,
    "lru": LruCache,
    "lfu": LfuCache,
    "clock": ClockCache,
    "2q": TwoQueueCache,
}


class Simulator:
    def __init__(self):
        self.caches = {}

    def do_cache(self, name, policy, capacity):
        if name in self.caches:
            raise ValueError(f"cache {name} already exists")
        if policy not in POLICIES:
            raise ValueError(f"unknown policy {policy}")
        if not capacity.isdigit() or int(capacity) == 0:
            raise ValueError("capacity must be a positive integer")
        self.caches[name] = POLICIES[policy](name, int(capacity))
        print(f"created {name} ({policy}, {capacity} slots)")

    def _access(self, keys, write):
        if not self.caches:
            raise ValueError("no caches defined yet")
        for key in keys:
            results = [
                f"{c.name}={'hit' if c.access(key, write) else 'miss'}"
                for c in self.caches.values()
            ]
            print(f"{'put' if write else 'get'} {key}: {' '.join(results)}")

    def do_get(self, key, *more):
        self._access((key, *more), write=False)

    def do_put(self, key, *more):
        self._access((key, *more), write=True)

    def do_del(self, key):
        found = [c.name for c in self.caches.values() if c.invalidate(key)]
        print(f"del {key}: {', '.join(found) if found else 'not cached'}")

    def do_scan(self, prefix, start, end):
        try:
            low, high = int(start), int(end)
        except ValueError:
            raise ValueError("scan bounds must be integers") from None
        if not 0 <= high - low < 1000:
            raise ValueError("scan range must cover 1 to 1000 keys")
        if not self.caches:
            raise ValueError("no caches defined yet")
        before = {n: c.hits for n, c in self.caches.items()}
        for i in range(low, high + 1):
            for cache in self.caches.values():
                cache.access(f"{prefix}{i}")
        summary = " ".join(f"{n}={c.hits - before[n]}" for n, c in self.caches.items())
        print(f"scan {prefix}{low}..{prefix}{high} hits: {summary}")

    def do_show(self, name=None):
        if name is not None and name not in self.caches:
            raise ValueError(f"no cache named {name}")
        for cache in [self.caches[name]] if name else self.caches.values():
            print(f"{cache.name} [{len(cache)}/{cache.capacity}]: {cache.describe()}")

    def do_stats(self):
        print(f"{'cache':10}{'hits':>6}{'miss':>6}{'evict':>7}{'wback':>7}{'ratio':>8}")
        for c in sorted(self.caches.values(), key=lambda c: (-c.ratio, c.name)):
            print(f"{c.name:10}{c.hits:6}{c.misses:6}{c.evictions:7}"
                  f"{c.writebacks:7}{c.ratio:8.1%}")

    def do_reset(self):
        for cache in self.caches.values():
            cache.clear_stats()
        print("counters cleared")

    def execute(self, words):
        command, *args = words
        handler = getattr(self, f"do_{command}", None)
        if handler is None:
            raise ValueError(f"unknown command '{command}'")
        try:
            handler(*args)
        except TypeError:
            raise ValueError(f"wrong number of arguments for '{command}'") from None


def main():
    sim = Simulator()
    for lineno, line in enumerate(sys.stdin, 1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        try:
            sim.execute(words)
        except ValueError as exc:
            print(f"bad line {lineno}: {exc}")


main()
