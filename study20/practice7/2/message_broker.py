"""An in-memory topic exchange with acknowledgements and dead lettering.

    declare QUEUE [max=N] [ttl=S] [attempts=N] [dead=QUEUE]
    bind QUEUE PATTERN                 '*' is one word, '#' is any number
    publish KEY [id=ID] [prio=0..9] BODY...
    consume QUEUE CONSUMER [N]         lease up to N messages
    ack CONSUMER TAG
    nack CONSUMER TAG [requeue|drop]
    disconnect CONSUMER
    advance SECONDS
    begin / commit / abort             publish atomically
    peek QUEUE
    stats
"""
from __future__ import annotations

import heapq
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from itertools import count
from typing import Any

VISIBILITY = 30
DEDUPE_WINDOW = 300


class BrokerError(Exception):
    pass


@dataclass(frozen=True, order=True)
class Message:
    sort_key: tuple[int, int]          # (-priority, sequence): smallest goes first
    key: str = field(compare=False)
    body: str = field(compare=False)
    born: int = field(compare=False)
    attempts: int = field(compare=False, default=0)
    reason: str = field(compare=False, default="")


@dataclass
class Lease:
    message: Message
    queue: Queue
    consumer: str
    deadline: int


@dataclass
class Queue:
    name: str
    max_length: int = 100
    ttl: int | None = None
    attempts: int = 3
    dead: str | None = None
    ready: list[Message] = field(default_factory=list)
    counters: dict[str, int] = field(
        default_factory=lambda: dict.fromkeys(("in", "acked", "expired", "rejected", "overflow"), 0)
    )


def pattern_matches(pattern: list[str], words: list[str]) -> bool:
    """Dynamic programming over the set of positions reachable in the key."""
    reachable = {0}
    for part in pattern:
        if not reachable:
            return False
        if part == "#":
            reachable = set(range(min(reachable), len(words) + 1))
        else:
            reachable = {i + 1 for i in reachable if i < len(words) and part in ("*", words[i])}
    return len(words) in reachable


class Broker:
    def __init__(self) -> None:
        self.queues: dict[str, Queue] = {}
        self.bindings: list[tuple[list[str], str]] = []
        self.leases: dict[int, Lease] = {}
        self.seen_ids: dict[str, int] = {}
        self.now = 0
        self.unroutable = 0
        self.duplicates = 0
        self._sequence = count(1)
        self._tags = count(1)
        self._batch: list[tuple[str, Message, str | None]] | None = None

    def queue(self, name: str) -> Queue:
        if name not in self.queues:
            raise BrokerError(f"queue '{name}' does not exist")
        return self.queues[name]

    def log(self, text: str) -> None:
        print(f"{self.now:>4}s  {text}")

    def declare(self, name: str, options: dict[str, str]) -> None:
        if name in self.queues:
            raise BrokerError(f"queue '{name}' already declared")
        kwargs: dict[str, Any] = {}
        for option, value in options.items():
            if option == "dead":
                self.queue(value)
                kwargs["dead"] = value
            elif option in ("max", "ttl", "attempts"):
                if not value.isdigit() or int(value) == 0:
                    raise BrokerError(f"{option} must be a positive integer")
                kwargs["max_length" if option == "max" else option] = int(value)
            else:
                raise BrokerError(f"unknown queue option '{option}'")
        self.queues[name] = Queue(name, **kwargs)

    def bind(self, queue: str, pattern: str) -> None:
        self.queue(queue)
        entry = (pattern.split("."), queue)
        if entry not in self.bindings:
            self.bindings.append(entry)

    def route(self, key: str) -> list[Queue]:
        words = key.split(".")
        names = dict.fromkeys(q for p, q in self.bindings if pattern_matches(p, words))
        return [self.queues[n] for n in names]

    def dead_letter(self, queue: Queue, message: Message, reason: str) -> None:
        if queue.dead is None:
            self.log(f"discarded #{message.sort_key[1]} from {queue.name} ({reason})")
            return
        target = self.queues[queue.dead]
        self.log(f"#{message.sort_key[1]} {queue.name} -> {target.name} ({reason})")
        self.enqueue(target, replace(message, attempts=0, born=self.now, reason=reason))

    def enqueue(self, queue: Queue, message: Message) -> None:
        heapq.heappush(queue.ready, message)
        queue.counters["in"] += 1
        if len(queue.ready) > queue.max_length:
            # shed the least important, newest message
            victim = max(queue.ready)
            queue.ready.remove(victim)
            heapq.heapify(queue.ready)
            queue.counters["overflow"] += 1
            self.dead_letter(queue, victim, "overflow")

    def publish(self, key: str, words: list[str]) -> None:
        priority, ident = 0, None
        while words and words[0].startswith(("id=", "prio=")):
            name, _, value = words.pop(0).partition("=")
            if name == "id":
                ident = value
            elif len(value) == 1 and value.isdigit():
                priority = int(value)
            else:
                raise BrokerError("prio must be a single digit")
        if not words:
            raise BrokerError("message has no body")
        message = Message((-priority, next(self._sequence)), key, " ".join(words), self.now)
        if self._batch is not None:
            self._batch.append((key, message, ident))
        else:
            self.deliver(key, message, ident)

    def deliver(self, key: str, message: Message, ident: str | None) -> None:
        if ident is not None:
            if self.now - self.seen_ids.get(ident, -DEDUPE_WINDOW) < DEDUPE_WINDOW:
                self.duplicates += 1
                self.log(f"duplicate id {ident} ignored")
                return
            self.seen_ids[ident] = self.now
        targets = self.route(key)
        if not targets:
            self.unroutable += 1
            self.log(f"#{message.sort_key[1]} {key}: no matching binding")
            return
        self.log(f"#{message.sort_key[1]} {key} -> {', '.join(q.name for q in targets)}")
        for queue in targets:
            self.enqueue(queue, replace(message, born=self.now))

    @contextmanager
    def committing(self) -> Iterator[list[tuple[str, Message, str | None]]]:
        if self._batch is None:
            raise BrokerError("no transaction is open")
        batch, self._batch = self._batch, None
        yield batch
        self.log(f"committed {len(batch)} message(s)")

    def expire(self, queue: Queue) -> None:
        if queue.ttl is None:
            return
        old = [m for m in queue.ready if self.now - m.born >= queue.ttl]
        if old:
            queue.ready = [m for m in queue.ready if m not in old]
            heapq.heapify(queue.ready)
            queue.counters["expired"] += len(old)
            for message in sorted(old):
                self.dead_letter(queue, message, "expired")

    def consume(self, name: str, consumer: str, limit: int) -> None:
        queue = self.queue(name)
        self.expire(queue)
        if not queue.ready:
            self.log(f"{consumer}: {name} is empty")
        for _ in range(min(limit, len(queue.ready))):
            message = heapq.heappop(queue.ready)
            message = replace(message, attempts=message.attempts + 1)
            tag = next(self._tags)
            self.leases[tag] = Lease(message, queue, consumer, self.now + VISIBILITY)
            again = f" (attempt {message.attempts})" if message.attempts > 1 else ""
            why = f" [was {message.reason}]" if message.reason else ""
            self.log(f"{consumer} got tag {tag}: {message.body}{again}{why}")

    def take_lease(self, consumer: str, tag_text: str) -> Lease:
        lease = self.leases.get(int(tag_text)) if tag_text.isdigit() else None
        if lease is None:
            raise BrokerError(f"tag {tag_text} is not outstanding")
        if lease.consumer != consumer:
            raise BrokerError(f"tag {tag_text} belongs to {lease.consumer}")
        del self.leases[int(tag_text)]
        return lease

    def give_back(self, lease: Lease, reason: str) -> None:
        if lease.message.attempts >= lease.queue.attempts:
            lease.queue.counters["rejected"] += 1
            self.dead_letter(lease.queue, lease.message, f"{reason}, out of attempts")
        else:
            heapq.heappush(lease.queue.ready, lease.message)

    def release_where(self, condition: Callable[[Lease], bool], reason: str) -> int:
        tags = sorted(t for t, lease in self.leases.items() if condition(lease))
        for tag in tags:
            self.give_back(self.leases.pop(tag), reason)
        return len(tags)

    def advance(self, seconds: int) -> None:
        self.now += seconds
        if lapsed := self.release_where(lambda l: l.deadline <= self.now, "timed out"):
            self.log(f"{lapsed} lease(s) timed out")
        for queue in list(self.queues.values()):
            self.expire(queue)

    def peek(self, name: str) -> None:
        queue = self.queue(name)
        print(f"queue {name}: {len(queue.ready)} ready")
        for m in sorted(queue.ready):
            print(f"      #{m.sort_key[1]} p{-m.sort_key[0]} {m.key}: {m.body[:40]}")

    def stats(self) -> None:
        print(f"{'queue':<10}{'ready':>6}{'held':>5}{'in':>5}{'acked':>6}{'expired':>8}{'rejected':>9}{'overflow':>9}")
        for name, queue in sorted(self.queues.items()):
            held = sum(lease.queue is queue for lease in self.leases.values())
            c = queue.counters
            print(f"{name:<10}{len(queue.ready):>6}{held:>5}{c['in']:>5}{c['acked']:>6}"
                  f"{c['expired']:>8}{c['rejected']:>9}{c['overflow']:>9}")
        print(f"unroutable {self.unroutable}, duplicates {self.duplicates}")

    def run(self, verb: str, args: list[str]) -> None:
        match verb, args:
            case "declare", [name, *options]:
                if any("=" not in o for o in options):
                    raise BrokerError("options look like key=value")
                self.declare(name, dict(o.split("=", 1) for o in options))
            case "bind", [queue, pattern]:
                self.bind(queue, pattern)
            case "publish", [key, *words]:
                self.publish(key, words)
            case "consume", [queue, consumer]:
                self.consume(queue, consumer, 1)
            case "consume", [queue, consumer, n] if n.isdigit():
                self.consume(queue, consumer, int(n))
            case "ack", [consumer, tag]:
                self.take_lease(consumer, tag).queue.counters["acked"] += 1
            case "nack", [consumer, tag, *mode] if mode in ([], ["requeue"], ["drop"]):
                lease = self.take_lease(consumer, tag)
                if mode == ["drop"]:
                    lease.queue.counters["rejected"] += 1
                    self.dead_letter(lease.queue, lease.message, "rejected")
                else:
                    self.give_back(lease, "nacked")
            case "disconnect", [consumer]:
                freed = self.release_where(lambda l: l.consumer == consumer, "disconnected")
                self.log(f"{consumer} disconnected, {freed} lease(s) released")
            case "advance", [seconds] if seconds.isdigit():
                self.advance(int(seconds))
            case "begin", []:
                if self._batch is not None:
                    raise BrokerError("transactions do not nest")
                self._batch = []
            case "commit", []:
                with self.committing() as batch:
                    for key, message, ident in batch:
                        self.deliver(key, message, ident)
            case "abort", []:
                if self._batch is None:
                    raise BrokerError("no transaction is open")
                self.log(f"aborted {len(self._batch)} message(s)")
                self._batch = None
            case "peek", [queue]:
                self.peek(queue)
            case "stats", []:
                self.stats()
            case _:
                raise BrokerError(f"bad '{verb}' command")


def main() -> None:
    broker = Broker()
    for number, line in enumerate(sys.stdin, 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            broker.run(words[0], words[1:])
        except BrokerError as exc:
            print(f"error on line {number}: {exc}")
    if broker._batch:
        print(f"warning: {len(broker._batch)} uncommitted message(s) lost")


if __name__ == "__main__":
    main()
