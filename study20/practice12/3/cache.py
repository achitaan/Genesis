#!/usr/bin/env python3
"""Cache simulator comparing several eviction policies.

Input is line based. Blank lines and text after '#' are ignored.

    cache NAME POLICY CAPACITY   create a cache (lru, fifo, lfu, clock, random, mru)
    get NAME KEY                 look a key up; a miss inserts it with size 1
    put NAME KEY [SIZE]          insert or resize a key
    del NAME KEY                 remove a key
    pin NAME KEY / unpin NAME KEY
    trace KEY...                 apply 'get' for each key to every cache
    show NAME                    print contents in eviction order
    stats [NAME]                 print counters
    compare                      rank caches by hit ratio
    reset                        zero counters but keep contents
"""

from __future__ import annotations

import abc
import random
import sys
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, fields


class CacheError(Exception):
    """A user-facing error in a command."""


class EvictionPolicy(abc.ABC):
    """Tracks key order and chooses victims. Stores no sizes or values."""

    @abc.abstractmethod
    def insert(self, key: str) -> None: ...

    @abc.abstractmethod
    def touch(self, key: str) -> None: ...

    @abc.abstractmethod
    def remove(self, key: str) -> None: ...

    @abc.abstractmethod
    def order(self) -> list[str]:
        """Keys with the most likely victim first."""

    def victim(self, excluded: set[str]) -> str | None:
        return next((k for k in self.order() if k not in excluded), None)


class FifoPolicy(EvictionPolicy):
    def __init__(self) -> None:
        self._keys: OrderedDict[str, None] = OrderedDict()

    def insert(self, key: str) -> None:
        self._keys[key] = None

    def touch(self, key: str) -> None:
        pass

    def remove(self, key: str) -> None:
        del self._keys[key]

    def order(self) -> list[str]:
        return list(self._keys)


class LruPolicy(FifoPolicy):
    def touch(self, key: str) -> None:
        self._keys.move_to_end(key)


class MruPolicy(LruPolicy):
    def order(self) -> list[str]:
        return list(reversed(self._keys))


class LfuPolicy(EvictionPolicy):
    """Least frequently used, ties broken by least recent use."""

    def __init__(self) -> None:
        self._usage: dict[str, tuple[int, int]] = {}
        self._clock = 0

    def _record(self, key: str, count: int) -> None:
        self._clock += 1
        self._usage[key] = (count, self._clock)

    def insert(self, key: str) -> None:
        self._record(key, 1)

    def touch(self, key: str) -> None:
        self._record(key, self._usage[key][0] + 1)

    def remove(self, key: str) -> None:
        del self._usage[key]

    def order(self) -> list[str]:
        return sorted(self._usage, key=self._usage.__getitem__)


class ClockPolicy(EvictionPolicy):
    """Second-chance algorithm over a circular list."""

    def __init__(self) -> None:
        self._ring: list[str] = []
        self._referenced: set[str] = set()
        self._hand = 0

    def insert(self, key: str) -> None:
        self._ring.insert(self._hand, key)
        self._hand = (self._hand + 1) % len(self._ring)

    def touch(self, key: str) -> None:
        self._referenced.add(key)

    def remove(self, key: str) -> None:
        index = self._ring.index(key)
        del self._ring[index]
        self._referenced.discard(key)
        if index < self._hand:
            self._hand -= 1
        if self._hand >= len(self._ring):
            self._hand = 0

    def order(self) -> list[str]:
        rotated = self._ring[self._hand:] + self._ring[:self._hand]
        fresh = [k for k in rotated if k not in self._referenced]
        return fresh + [k for k in rotated if k in self._referenced]

    def victim(self, excluded: set[str]) -> str | None:
        if all(k in excluded for k in self._ring):
            return None
        while True:
            key = self._ring[self._hand]
            if key not in excluded:
                if key not in self._referenced:
                    return key
                self._referenced.discard(key)
            self._hand = (self._hand + 1) % len(self._ring)


class RandomPolicy(FifoPolicy):
    """Random victim from a fixed seed, so runs are repeatable."""

    def __init__(self, seed: int = 1234) -> None:
        super().__init__()
        self._rng = random.Random(seed)

    def victim(self, excluded: set[str]) -> str | None:
        candidates = [k for k in self._keys if k not in excluded]
        return self._rng.choice(candidates) if candidates else None


POLICIES: dict[str, type[EvictionPolicy]] = {
    "lru": LruPolicy,
    "mru": MruPolicy,
    "fifo": FifoPolicy,
    "lfu": LfuPolicy,
    "clock": ClockPolicy,
    "random": RandomPolicy,
}


@dataclass
class Stats:
    hits: int = 0
    misses: int = 0
    inserts: int = 0
    evictions: int = 0
    rejected: int = 0

    @property
    def ratio(self) -> float:
        lookups = self.hits + self.misses
        return self.hits / lookups if lookups else 0.0

    def __str__(self) -> str:
        counts = " ".join(f"{f.name}={getattr(self, f.name)}" for f in fields(self))
        return f"{counts} ratio={self.ratio:.1%}"


class Cache:
    """A size-bounded cache delegating ordering to a policy."""

    def __init__(self, name: str, policy_name: str, capacity: int) -> None:
        self.name = name
        self.policy_name = policy_name
        self.capacity = capacity
        self.policy = POLICIES[policy_name]()
        self.sizes: dict[str, int] = {}
        self.pinned: set[str] = set()
        self.stats = Stats()

    @property
    def used(self) -> int:
        return sum(self.sizes.values())

    def require(self, key: str) -> None:
        if key not in self.sizes:
            raise CacheError(f"{key!r} is not in {self.name}")

    def get(self, key: str) -> tuple[bool, list[str]]:
        if key in self.sizes:
            self.stats.hits += 1
            self.policy.touch(key)
            return True, []
        self.stats.misses += 1
        return False, self.put(key, 1)

    def put(self, key: str, size: int) -> list[str]:
        """Store a key, returning the keys evicted to make room."""
        pinned_size = sum(self.sizes[k] for k in self.pinned if k != key)
        if size + pinned_size > self.capacity:
            self.stats.rejected += 1
            raise CacheError(f"{self.name} cannot fit {key!r} (size {size})")
        is_new = key not in self.sizes
        evicted = []
        protected = self.pinned | {key}
        while self.used - self.sizes.get(key, 0) + size > self.capacity:
            victim = self.policy.victim(protected)
            assert victim is not None, "pinned size was checked above"
            self.delete(victim)
            self.stats.evictions += 1
            evicted.append(victim)
        if is_new:
            self.policy.insert(key)
            self.stats.inserts += 1
        else:
            self.policy.touch(key)
        self.sizes[key] = size
        return evicted

    def delete(self, key: str) -> None:
        self.require(key)
        self.policy.remove(key)
        del self.sizes[key]
        self.pinned.discard(key)

    def describe(self) -> str:
        items = []
        for key in self.policy.order():
            mark = "*" if key in self.pinned else ""
            items.append(f"{key}{mark}:{self.sizes[key]}")
        body = " ".join(items) or "(empty)"
        return f"{self.name} [{self.used}/{self.capacity}] {body}"


def positive_int(text: str) -> int:
    if not text.isdecimal() or int(text) == 0:
        raise CacheError(f"expected a positive integer, got {text!r}")
    return int(text)


def evicted_note(keys: list[str]) -> str:
    return f" (evicted {', '.join(keys)})" if keys else ""


class Simulator:
    ARITY = {
        "cache": (3, 3), "get": (2, 2), "put": (2, 3), "del": (2, 2),
        "pin": (2, 2), "unpin": (2, 2), "trace": (1, None), "show": (1, 1),
        "stats": (0, 1), "compare": (0, 0), "reset": (0, 0),
    }

    def __init__(self) -> None:
        self.caches: dict[str, Cache] = {}

    def lookup(self, name: str) -> Cache:
        try:
            return self.caches[name]
        except KeyError:
            raise CacheError(f"no cache named {name!r}") from None

    def execute(self, line: str) -> None:
        command, *args = line.split()
        if command not in self.ARITY:
            raise CacheError(f"unknown command {command!r}")
        low, high = self.ARITY[command]
        if len(args) < low or (high is not None and len(args) > high):
            raise CacheError(f"wrong number of arguments for {command}")
        getattr(self, f"do_{command}")(*args)

    def do_cache(self, name: str, policy: str, capacity: str) -> None:
        if name in self.caches:
            raise CacheError(f"cache {name!r} already exists")
        if policy not in POLICIES:
            raise CacheError(f"unknown policy {policy!r}")
        self.caches[name] = Cache(name, policy, positive_int(capacity))
        print(f"created {name}: {policy}, capacity {capacity}")

    def do_get(self, name: str, key: str) -> None:
        hit, evicted = self.lookup(name).get(key)
        outcome = "hit" if hit else "miss"
        print(f"{name} get {key}: {outcome}{evicted_note(evicted)}")

    def do_put(self, name: str, key: str, size: str = "1") -> None:
        evicted = self.lookup(name).put(key, positive_int(size))
        print(f"{name} put {key}{evicted_note(evicted)}")

    def do_del(self, name: str, key: str) -> None:
        self.lookup(name).delete(key)
        print(f"{name} del {key}")

    def do_pin(self, name: str, key: str) -> None:
        cache = self.lookup(name)
        cache.require(key)
        cache.pinned.add(key)
        print(f"{name} pinned {key}")

    def do_unpin(self, name: str, key: str) -> None:
        cache = self.lookup(name)
        if key not in cache.pinned:
            raise CacheError(f"{key!r} is not pinned in {name}")
        cache.pinned.remove(key)
        print(f"{name} unpinned {key}")

    def do_trace(self, *keys: str) -> None:
        if not self.caches:
            raise CacheError("no caches to trace")
        rejected: defaultdict[str, int] = defaultdict(int)
        for key in keys:
            for cache in self.caches.values():
                try:
                    cache.get(key)
                except CacheError:
                    rejected[cache.name] += 1
        print(f"traced {len(keys)} keys over {len(self.caches)} caches")
        for name, count in rejected.items():
            print(f"  {name}: {count} rejected")

    def do_show(self, name: str) -> None:
        print(self.lookup(name).describe())

    def do_stats(self, name: str | None = None) -> None:
        chosen = [self.lookup(name)] if name else self.caches.values()
        for cache in chosen:
            print(f"{cache.name} ({cache.policy_name}): {cache.stats}")

    def do_compare(self) -> None:
        ranked = sorted(self.caches.values(), key=lambda c: (-c.stats.ratio, c.name))
        for place, cache in enumerate(ranked, start=1):
            bar = "#" * round(cache.stats.ratio * 20)
            print(f"{place}. {cache.name:<8} {cache.stats.ratio:6.1%} {bar}")

    def do_reset(self) -> None:
        for cache in self.caches.values():
            cache.stats = Stats()
        print("counters reset")


def main() -> None:
    simulator = Simulator()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        try:
            simulator.execute(line)
        except CacheError as error:
            print(f"line {number}: error: {error}")


if __name__ == "__main__":
    main()
