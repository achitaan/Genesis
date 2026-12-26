"""Simulate a memory manager: pools of cells, named blocks, links and garbage collection.

Layers, from the bottom up:
  Journal      records table changes so that whole commands can be undone
  Heap         the memory model; one method per command, returning output lines
  COMMANDS     the command language: argument patterns and the method to call
"""

import re
import sys
from dataclasses import dataclass, replace
from typing import NamedTuple

ALIGNMENT = 4


class CommandError(Exception):
    """A command that cannot be carried out; the text is the message to print."""


# --- State -----------------------------------------------------------------

@dataclass(frozen=True)
class Pool:
    size: int
    policy: str
    cursor: int = 0


@dataclass(frozen=True)
class Block:
    pool: str
    start: int
    size: int
    rooted: bool = False

    @property
    def end(self):
        return self.start + self.size


class Gap(NamedTuple):
    start: int
    size: int


class Journal:
    """Performs changes to dictionaries and remembers how to reverse them.

    Values kept in the tables must be immutable. Changes are grouped into
    transactions by `commit`; `undo` reverses the latest transaction.
    """

    _ABSENT = object()

    def __init__(self):
        self._pending = []
        self._transactions = []

    def put(self, table, key, value):
        self._pending.append((table, key, table.get(key, self._ABSENT)))
        table[key] = value

    def remove(self, table, key):
        self._pending.append((table, key, table.pop(key)))

    def commit(self):
        self._transactions.append(self._pending)
        self._pending = []

    def undo(self):
        """Reverse the latest transaction; return False if there is none."""
        if not self._transactions:
            return False
        for table, key, old in reversed(self._transactions.pop()):
            if old is self._ABSENT:
                del table[key]
            else:
                table[key] = old
        return True


# --- Placement policies ----------------------------------------------------
# Each chooses from a non-empty list of large enough gaps in address order.

def choose_first(gaps, _cursor):
    return gaps[0]


def choose_best(gaps, _cursor):
    return min(gaps, key=lambda gap: gap.size)


def choose_worst(gaps, _cursor):
    return max(gaps, key=lambda gap: gap.size)


def choose_next(gaps, cursor):
    return next((gap for gap in gaps if gap.start >= cursor), gaps[0])


POLICIES = {
    "first": choose_first,
    "best": choose_best,
    "worst": choose_worst,
    "next": choose_next,
}


# --- The memory model ------------------------------------------------------

def round_up(size):
    return (size + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT


class Heap:
    """All pools, blocks and links.

    Command methods check everything before changing anything, and make every
    change through the journal.
    """

    def __init__(self):
        self._journal = Journal()
        self._pools = {}
        self._blocks = {}
        self._targets = {}  # block name -> frozenset of blocks it refers to
        self._sources = {}  # block name -> frozenset of blocks referring to it

    def commit(self):
        """Make the changes since the last commit one step for `undo`."""
        self._journal.commit()

    # Queries

    def _pool(self, name):
        if name not in self._pools:
            raise CommandError("unknown pool")
        return self._pools[name]

    def _block(self, name):
        if name not in self._blocks:
            raise CommandError("unknown block")
        return self._blocks[name]

    def _blocks_in(self, pool_name):
        """The (name, block) pairs of a pool in address order."""
        members = [item for item in self._blocks.items() if item[1].pool == pool_name]
        return sorted(members, key=lambda item: item[1].start)

    def _layout(self, pool_name):
        """Yield (name, block) and (None, gap) in address order."""
        position = 0
        for name, block in self._blocks_in(pool_name):
            if block.start > position:
                yield None, Gap(position, block.start - position)
            yield name, block
            position = block.end
        size = self._pools[pool_name].size
        if size > position:
            yield None, Gap(position, size - position)

    def _gaps(self, pool_name):
        return [area for name, area in self._layout(pool_name) if name is None]

    def _find_room(self, pool_name, size):
        """The start address the pool's policy gives to a block of this size."""
        candidates = [gap for gap in self._gaps(pool_name) if gap.size >= size]
        if not candidates:
            raise CommandError("no room")
        pool = self._pools[pool_name]
        return POLICIES[pool.policy](candidates, pool.cursor).start

    def _reachable(self):
        """Names of all blocks reachable from the roots of any pool."""
        reached = {name for name, block in self._blocks.items() if block.rooted}
        waiting = list(reached)
        while waiting:
            fresh = self._targets[waiting.pop()] - reached
            reached |= fresh
            waiting.extend(fresh)
        return reached

    # Shared changes

    def _set_cursor(self, pool_name, cursor):
        pool = self._pools[pool_name]
        self._journal.put(self._pools, pool_name, replace(pool, cursor=cursor))

    def _set_link(self, source, target, present):
        change = frozenset.union if present else frozenset.difference
        for table, key, other in ((self._targets, source, target),
                                  (self._sources, target, source)):
            self._journal.put(table, key, change(table[key], {other}))

    def _remove_block(self, name):
        for target in self._targets[name]:
            self._set_link(name, target, False)
        for source in self._sources[name]:
            self._set_link(source, name, False)
        for table in (self._blocks, self._targets, self._sources):
            self._journal.remove(table, name)

    # Commands

    def create_pool(self, name, size, policy):
        if name in self._pools:
            raise CommandError("duplicate pool")
        self._journal.put(self._pools, name, Pool(size, policy))
        return []

    def alloc(self, name, pool_name, size):
        self._pool(pool_name)
        if name in self._blocks:
            raise CommandError("duplicate block")
        size = round_up(size)
        block = Block(pool_name, self._find_room(pool_name, size), size)
        self._journal.put(self._blocks, name, block)
        self._journal.put(self._targets, name, frozenset())
        self._journal.put(self._sources, name, frozenset())
        self._set_cursor(pool_name, block.end)
        return [f"{name} at {block.start} size {block.size}"]

    def resize(self, name, size):
        old = self._block(name)
        new = replace(old, size=round_up(size))
        following = next((gap.size for gap in self._gaps(old.pool) if gap.start == old.end), 0)
        fits_in_place = new.size <= old.size + following
        if not fits_in_place:
            new = replace(new, start=self._find_room(old.pool, new.size))
        self._journal.put(self._blocks, name, new)
        if not fits_in_place:
            self._set_cursor(old.pool, new.end)
        return [f"{name} at {new.start} size {new.size}"]

    def free(self, name):
        self._block(name)
        self._remove_block(name)
        return []

    def link(self, source, target):
        self._block(source)
        self._block(target)
        if target in self._targets[source]:
            raise CommandError("already linked")
        self._set_link(source, target, True)
        return []

    def unlink(self, source, target):
        self._block(source)
        self._block(target)
        if target not in self._targets[source]:
            raise CommandError("not linked")
        self._set_link(source, target, False)
        return []

    def root(self, name):
        block = self._block(name)
        if block.rooted:
            raise CommandError("already root")
        self._journal.put(self._blocks, name, replace(block, rooted=True))
        return []

    def unroot(self, name):
        block = self._block(name)
        if not block.rooted:
            raise CommandError("not root")
        self._journal.put(self._blocks, name, replace(block, rooted=False))
        return []

    def collect(self, pool_name):
        self._pool(pool_name)
        reachable = self._reachable()
        garbage = [item for item in self._blocks_in(pool_name) if item[0] not in reachable]
        for name, _ in garbage:
            self._remove_block(name)
        cells = sum(block.size for _, block in garbage)
        return [f"freed {name}" for name, _ in garbage] + [
            f"collected {len(garbage)} blocks, {cells} cells"]

    def compact(self, pool_name):
        self._pool(pool_name)
        moves = []
        position = 0
        for name, block in self._blocks_in(pool_name):
            if block.start != position:
                self._journal.put(self._blocks, name, replace(block, start=position))
                moves.append(f"moved {name} {block.start} to {position}")
            position += block.size
        self._set_cursor(pool_name, 0)
        return moves + [f"compacted {len(moves)} blocks"]

    def undo(self):
        if not self._journal.undo():
            raise CommandError("nothing to undo")
        return []

    def map(self, pool_name):
        self._pool(pool_name)
        return [f"{area.start}-{area.start + area.size - 1} {name or '-'}"
                for name, area in self._layout(pool_name)]

    def stats(self):
        return [self._pool_stats(name) for name in sorted(self._pools)]

    def _pool_stats(self, name):
        total = self._pools[name].size
        gap_sizes = [gap.size for gap in self._gaps(name)]
        free = sum(gap_sizes)
        largest = max(gap_sizes, default=0)
        fragmentation = 100 * (free - largest) // free if free else 0
        return f"{name} used {total - free}/{total} largest {largest} frag {fragmentation}%"


# --- Command language ------------------------------------------------------
# An argument parser turns a word into a value or raises ValueError.

def parse_name(word):
    if not re.fullmatch(r"[a-z]{1,8}", word):
        raise ValueError(word)
    return word


def parse_size(word):
    if not re.fullmatch(r"[0-9]{1,5}", word) or int(word) == 0:
        raise ValueError(word)
    return int(word)


def parse_policy(word):
    if word not in POLICIES:
        raise ValueError(word)
    return word


class Command(NamedTuple):
    parsers: tuple
    run: object
    undoable: bool


COMMANDS = {
    "pool": Command((parse_name, parse_size, parse_policy), Heap.create_pool, True),
    "alloc": Command((parse_name, parse_name, parse_size), Heap.alloc, True),
    "resize": Command((parse_name, parse_size), Heap.resize, True),
    "free": Command((parse_name,), Heap.free, True),
    "link": Command((parse_name, parse_name), Heap.link, True),
    "unlink": Command((parse_name, parse_name), Heap.unlink, True),
    "root": Command((parse_name,), Heap.root, True),
    "unroot": Command((parse_name,), Heap.unroot, True),
    "collect": Command((parse_name,), Heap.collect, True),
    "compact": Command((parse_name,), Heap.compact, True),
    "undo": Command((), Heap.undo, False),
    "map": Command((parse_name,), Heap.map, False),
    "stats": Command((), Heap.stats, False),
}


def execute(heap, words):
    """Carry out one command and return its output lines."""
    command = COMMANDS.get(words[0])
    if command is None:
        raise CommandError("unknown command")
    try:
        arguments = [parse(word) for parse, word in zip(command.parsers, words[1:], strict=True)]
    except ValueError:
        raise CommandError("bad arguments") from None
    output = command.run(heap, *arguments)
    if command.undoable:
        heap.commit()
    return output


def run(text):
    """Yield the output lines for a whole input."""
    heap = Heap()
    for number, line in enumerate(text.split("\n"), start=1):
        words = line.split()
        if not words or line.startswith("#"):
            continue
        try:
            yield from execute(heap, words)
        except CommandError as error:
            yield f"line {number}: {error}"


def main():
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
