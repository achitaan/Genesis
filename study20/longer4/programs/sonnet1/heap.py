#!/usr/bin/env python3
"""Simulator of a memory manager: pools, named blocks, references and GC.

Reads commands from stdin and writes results to stdout.  Every change to the
heap goes through a small set of primitives on `Heap`, each of which records
its own inverse; `undo` simply replays the inverses of the latest command.
"""

import re
import sys

ALIGNMENT = 4


class CommandError(Exception):
    """A command that cannot be carried out; the message is shown to the user."""


class Pool:
    def __init__(self, name, size, policy):
        self.name = name
        self.size = size
        self.policy = policy
        self.cursor = 0
        self.blocks = []  # sorted by start address

    def gaps(self):
        """Yield (start, length) of every maximal free run, lowest first."""
        position = 0
        for block in self.blocks:
            if block.start > position:
                yield position, block.start - position
            position = block.end
        if position < self.size:
            yield position, self.size - position

    def find_start(self, size):
        """Address chosen by the pool's policy for `size` cells, or None."""
        fitting = [gap for gap in self.gaps() if gap[1] >= size]
        if not fitting:
            return None
        return POLICIES[self.policy](fitting, self.cursor)[0]

    def room_after(self, block):
        """Number of free cells directly following `block`."""
        index = self.blocks.index(block)
        if index + 1 < len(self.blocks):
            return self.blocks[index + 1].start - block.end
        return self.size - block.end


# Each policy picks one of the large-enough gaps, given in address order.
# min() and max() return the first of equal candidates, i.e. the lowest one.
POLICIES = {
    "first": lambda gaps, cursor: gaps[0],
    "best": lambda gaps, cursor: min(gaps, key=lambda gap: gap[1]),
    "worst": lambda gaps, cursor: max(gaps, key=lambda gap: gap[1]),
    "next": lambda gaps, cursor: next(
        (gap for gap in gaps if gap[0] >= cursor), gaps[0]),
}


class Block:
    def __init__(self, name, pool, start, size):
        self.name = name
        self.pool = pool
        self.start = start
        self.size = size
        self.rooted = False
        self.targets = set()  # blocks this one refers to
        self.sources = set()  # blocks referring to this one

    @property
    def end(self):
        return self.start + self.size


class Heap:
    def __init__(self):
        self.pools = {}
        self.blocks = {}
        self._history = []  # one list of inverse actions per command
        self._undo_log = []  # inverses of the command in progress

    # -- history ----------------------------------------------------------

    def commit(self):
        """Close the current command, making it a single step for `undo`."""
        self._history.append(self._undo_log)
        self._undo_log = []

    def undo(self):
        if not self._history:
            raise CommandError("nothing to undo")
        for action, args in reversed(self._history.pop()):
            action(*args)
        self._undo_log = []

    def _record(self, action, *args):
        self._undo_log.append((action, args))

    # -- primitives -------------------------------------------------------

    def _set(self, obj, attribute, value):
        self._record(setattr, obj, attribute, getattr(obj, attribute))
        setattr(obj, attribute, value)

    def _add_pool(self, pool):
        self.pools[pool.name] = pool
        self._record(self.pools.pop, pool.name)

    def _attach(self, block):
        siblings = block.pool.blocks
        index = sum(1 for other in siblings if other.start < block.start)
        siblings.insert(index, block)
        self.blocks[block.name] = block
        self._record(self._detach, block)

    def _detach(self, block):
        block.pool.blocks.remove(block)
        del self.blocks[block.name]
        self._record(self._attach, block)

    def _move(self, block, start, size):
        self._detach(block)
        self._set(block, "start", start)
        self._set(block, "size", size)
        self._attach(block)

    def _add_link(self, source, target):
        source.targets.add(target)
        target.sources.add(source)
        self._record(self._remove_link, source, target)

    def _remove_link(self, source, target):
        source.targets.remove(target)
        target.sources.remove(source)
        self._record(self._add_link, source, target)

    # -- operations -------------------------------------------------------

    def create_pool(self, name, size, policy):
        if name in self.pools:
            raise CommandError("duplicate pool")
        self._add_pool(Pool(name, size, policy))

    def alloc(self, name, pool, size):
        if name in self.blocks:
            raise CommandError("duplicate block")
        start = pool.find_start(size)
        if start is None:
            raise CommandError("no room")
        block = Block(name, pool, start, size)
        self._attach(block)
        self._set(pool, "cursor", block.end)
        return block

    def resize(self, block, size):
        pool = block.pool
        if size - block.size <= pool.room_after(block):
            self._move(block, block.start, size)
            return
        # The old cells still count as occupied while searching.
        start = pool.find_start(size)
        if start is None:
            raise CommandError("no room")
        self._move(block, start, size)
        self._set(pool, "cursor", block.end)

    def free(self, block):
        for target in list(block.targets):
            self._remove_link(block, target)
        for source in list(block.sources):
            self._remove_link(source, block)
        self._detach(block)

    def link(self, source, target):
        if target in source.targets:
            raise CommandError("already linked")
        self._add_link(source, target)

    def unlink(self, source, target):
        if target not in source.targets:
            raise CommandError("not linked")
        self._remove_link(source, target)

    def root(self, block):
        if block.rooted:
            raise CommandError("already root")
        self._set(block, "rooted", True)

    def unroot(self, block):
        if not block.rooted:
            raise CommandError("not root")
        self._set(block, "rooted", False)

    def reachable(self):
        """All blocks reachable from a root in any pool."""
        pending = [block for block in self.blocks.values() if block.rooted]
        seen = set(pending)
        while pending:
            for target in pending.pop().targets:
                if target not in seen:
                    seen.add(target)
                    pending.append(target)
        return seen

    def collect(self, pool):
        """Free the pool's garbage and return it in address order."""
        live = self.reachable()
        garbage = [block for block in pool.blocks if block not in live]
        for block in garbage:
            self.free(block)
        return garbage

    def compact(self, pool):
        """Slide blocks down; return (name, old, new) for those that moved."""
        moved = []
        address = 0
        for block in list(pool.blocks):
            if block.start != address:
                moved.append((block.name, block.start, address))
                self._move(block, address, block.size)
            address = block.end
        self._set(pool, "cursor", 0)
        return moved


# -- argument types --------------------------------------------------------

def name_arg(word):
    if not re.fullmatch(r"[a-z]{1,8}", word):
        raise CommandError("bad arguments")
    return word


def number_arg(word):
    if not re.fullmatch(r"[0-9]{1,5}", word) or int(word) < 1:
        raise CommandError("bad arguments")
    return int(word)


def policy_arg(word):
    if word not in POLICIES:
        raise CommandError("bad arguments")
    return word


# Arguments naming things that must already exist; resolved after all words
# have been checked for form.
class Existing:
    def __init__(self, kind):
        self.kind = kind

    def __call__(self, word):
        return name_arg(word)

    def resolve(self, heap, name):
        table = heap.pools if self.kind == "pool" else heap.blocks
        if name not in table:
            raise CommandError("unknown " + self.kind)
        return table[name]


POOL = Existing("pool")
BLOCK = Existing("block")


def rounded(size):
    return (size + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT


# -- commands --------------------------------------------------------------

def placement(block):
    return [f"{block.name} at {block.start} size {block.size}"]


def cmd_pool(heap, name, size, policy):
    heap.create_pool(name, size, policy)


def cmd_alloc(heap, name, pool, size):
    return placement(heap.alloc(name, pool, rounded(size)))


def cmd_resize(heap, block, size):
    heap.resize(block, rounded(size))
    return placement(block)


def cmd_collect(heap, pool):
    freed = heap.collect(pool)
    cells = sum(block.size for block in freed)
    lines = [f"freed {block.name}" for block in freed]
    return lines + [f"collected {len(freed)} blocks, {cells} cells"]


def cmd_compact(heap, pool):
    moved = heap.compact(pool)
    lines = [f"moved {name} {old} to {new}" for name, old, new in moved]
    return lines + [f"compacted {len(moved)} blocks"]


def cmd_map(heap, pool):
    spans = [(b.start, b.size, b.name) for b in pool.blocks]
    spans += [(start, length, "-") for start, length in pool.gaps()]
    return [f"{start}-{start + length - 1} {name}"
            for start, length, name in sorted(spans)]


def cmd_stats(heap):
    lines = []
    for name in sorted(heap.pools):
        pool = heap.pools[name]
        used = sum(block.size for block in pool.blocks)
        free = pool.size - used
        largest = max((length for _, length in pool.gaps()), default=0)
        fragmentation = 100 * (free - largest) // free if free else 0
        lines.append(f"{name} used {used}/{pool.size} "
                     f"largest {largest} frag {fragmentation}%")
    return lines


# name: (handler, argument types, whether `undo` can revert it)
COMMANDS = {
    "pool": (cmd_pool, (name_arg, number_arg, policy_arg), True),
    "alloc": (cmd_alloc, (name_arg, POOL, number_arg), True),
    "resize": (cmd_resize, (BLOCK, number_arg), True),
    "free": (Heap.free, (BLOCK,), True),
    "link": (Heap.link, (BLOCK, BLOCK), True),
    "unlink": (Heap.unlink, (BLOCK, BLOCK), True),
    "root": (Heap.root, (BLOCK,), True),
    "unroot": (Heap.unroot, (BLOCK,), True),
    "collect": (cmd_collect, (POOL,), True),
    "compact": (cmd_compact, (POOL,), True),
    "undo": (Heap.undo, (), False),
    "map": (cmd_map, (POOL,), False),
    "stats": (cmd_stats, (), False),
}


def execute(heap, words):
    """Run one command and return its output lines."""
    if words[0] not in COMMANDS:
        raise CommandError("unknown command")
    handler, types, undoable = COMMANDS[words[0]]
    if len(words) - 1 != len(types):
        raise CommandError("bad arguments")
    values = [parse(word) for parse, word in zip(types, words[1:])]
    values = [kind.resolve(heap, value) if isinstance(kind, Existing) else value
              for kind, value in zip(types, values)]
    # Operations check all preconditions before changing anything, so a
    # failing command leaves no trace.
    output = handler(heap, *values)
    if undoable:
        heap.commit()
    return output or []


def main():
    heap = Heap()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or line.startswith("#"):
            continue
        try:
            for text in execute(heap, words):
                print(text)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
