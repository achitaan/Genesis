#!/usr/bin/env python3
"""Simulate a memory manager: pools of cells, named blocks, references, GC.

Layout: the data model (Block, Pool), the Heap, whose primitive mutations are
journalled so that `undo` can revert them, and the command layer that parses
input lines and prints results.
"""

import bisect
import re
import sys

ALIGNMENT = 4


class CommandError(Exception):
    """A command failed; the message is printed and nothing changes."""


# --- Data model --------------------------------------------------------------

class Block:
    def __init__(self, name, pool, start, size):
        self.name = name
        self.pool = pool
        self.start = start
        self.size = size
        self.rooted = False
        self.links_out = set()   # blocks this one references
        self.links_in = set()    # blocks referencing this one

    @property
    def end(self):
        return self.start + self.size


class Pool:
    def __init__(self, name, size, policy):
        self.name = name
        self.size = size
        self.policy = policy
        self.cursor = 0
        self.blocks = []         # kept in address order

    def insert(self, block):
        starts = [b.start for b in self.blocks]
        self.blocks.insert(bisect.bisect_left(starts, block.start), block)

    def gaps(self):
        """Maximal free runs as (start, size), in address order."""
        position = 0
        for block in self.blocks:
            if block.start > position:
                yield position, block.start - position
            position = block.end
        if self.size > position:
            yield position, self.size - position

    def find_room(self, size):
        """Start address chosen by the pool's policy, or None."""
        fits = [gap for gap in self.gaps() if gap[1] >= size]
        if not fits:
            return None
        return POLICIES[self.policy](fits, self.cursor)[0]


# Each policy picks from non-empty (start, size) gaps listed in address order.
# min() and max() return the first of equals, i.e. the lowest address.
POLICIES = {
    "first": lambda gaps, cursor: gaps[0],
    "best": lambda gaps, cursor: min(gaps, key=lambda gap: gap[1]),
    "worst": lambda gaps, cursor: max(gaps, key=lambda gap: gap[1]),
    "next": lambda gaps, cursor: next(
        (gap for gap in gaps if gap[0] >= cursor), gaps[0]),
}


class Heap:
    """All pools and blocks. Every mutation records how to revert itself."""

    def __init__(self):
        self.pools = {}
        self.blocks = {}
        self.history = []        # one list of revert actions per command
        self._journal = []       # revert actions of the running command

    # Transactions

    def commit(self):
        self.history.append(self._journal)
        self._journal = []

    def undo(self):
        if not self.history:
            raise CommandError("nothing to undo")
        for revert in reversed(self.history.pop()):
            revert()

    def _record(self, revert):
        self._journal.append(revert)

    # Primitive mutations

    def set_attribute(self, target, name, value):
        old = getattr(target, name)
        setattr(target, name, value)
        self._record(lambda: setattr(target, name, old))

    def add_pool(self, pool):
        self.pools[pool.name] = pool
        self._record(lambda: self.pools.pop(pool.name))

    def _attach(self, block):
        self.blocks[block.name] = block
        block.pool.insert(block)

    def _detach(self, block):
        del self.blocks[block.name]
        block.pool.blocks.remove(block)

    def add_block(self, block):
        self._attach(block)
        self._record(lambda: self._detach(block))

    def add_link(self, source, target):
        source.links_out.add(target)
        target.links_in.add(source)
        self._record(lambda: self._cut(source, target))

    def remove_link(self, source, target):
        self._cut(source, target)

        def revert():
            source.links_out.add(target)
            target.links_in.add(source)
        self._record(revert)

    @staticmethod
    def _cut(source, target):
        source.links_out.discard(target)
        target.links_in.discard(source)

    # Compound operations

    def remove_block(self, block):
        for target in list(block.links_out):
            self.remove_link(block, target)
        for source in list(block.links_in):
            self.remove_link(source, block)
        self._detach(block)
        self._record(lambda: self._attach(block))

    def place(self, block, start):
        """Move a block to a new address and advance the pool's cursor."""
        # Relocation never reorders the list by itself, so reinsert.
        self._detach(block)
        self._record(lambda: self._attach(block))
        self.set_attribute(block, "start", start)
        self._attach(block)
        self._record(lambda: self._detach(block))
        self.set_attribute(block.pool, "cursor", block.end)

    def reachable(self):
        """Blocks reachable from the roots of any pool."""
        seen = {b for b in self.blocks.values() if b.rooted}
        stack = list(seen)
        while stack:
            for target in stack.pop().links_out:
                if target not in seen:
                    seen.add(target)
                    stack.append(target)
        return seen


# --- Argument types ----------------------------------------------------------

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


# --- Commands ----------------------------------------------------------------

def get_pool(heap, name):
    if name not in heap.pools:
        raise CommandError("unknown pool")
    return heap.pools[name]


def get_block(heap, name):
    if name not in heap.blocks:
        raise CommandError("unknown block")
    return heap.blocks[name]


def rounded(size):
    return (size + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT


def placement(block):
    return f"{block.name} at {block.start} size {block.size}"


def cmd_pool(heap, name, size, policy):
    if name in heap.pools:
        raise CommandError("duplicate pool")
    heap.add_pool(Pool(name, size, policy))
    return []


def cmd_alloc(heap, name, pool_name, size):
    pool = get_pool(heap, pool_name)
    if name in heap.blocks:
        raise CommandError("duplicate block")
    size = rounded(size)
    start = pool.find_room(size)
    if start is None:
        raise CommandError("no room")
    block = Block(name, pool, start, size)
    heap.add_block(block)
    heap.set_attribute(pool, "cursor", block.end)
    return [placement(block)]


def cmd_resize(heap, name, size):
    block = get_block(heap, name)
    pool = block.pool
    size = rounded(size)
    index = pool.blocks.index(block)
    following = pool.blocks[index + 1:index + 2]
    limit = following[0].start if following else pool.size
    if size <= block.size or block.start + size <= limit:
        heap.set_attribute(block, "size", size)
    else:
        # The block is still in place, so its old cells count as occupied.
        start = pool.find_room(size)
        if start is None:
            raise CommandError("no room")
        heap.set_attribute(block, "size", size)
        heap.place(block, start)
    return [placement(block)]


def cmd_free(heap, name):
    heap.remove_block(get_block(heap, name))
    return []


def cmd_link(heap, source_name, target_name):
    source = get_block(heap, source_name)
    target = get_block(heap, target_name)
    if target in source.links_out:
        raise CommandError("already linked")
    heap.add_link(source, target)
    return []


def cmd_unlink(heap, source_name, target_name):
    source = get_block(heap, source_name)
    target = get_block(heap, target_name)
    if target not in source.links_out:
        raise CommandError("not linked")
    heap.remove_link(source, target)
    return []


def cmd_root(heap, name):
    block = get_block(heap, name)
    if block.rooted:
        raise CommandError("already root")
    heap.set_attribute(block, "rooted", True)
    return []


def cmd_unroot(heap, name):
    block = get_block(heap, name)
    if not block.rooted:
        raise CommandError("not root")
    heap.set_attribute(block, "rooted", False)
    return []


def cmd_collect(heap, pool_name):
    pool = get_pool(heap, pool_name)
    live = heap.reachable()
    garbage = [b for b in pool.blocks if b not in live]
    for block in garbage:
        heap.remove_block(block)
    cells = sum(b.size for b in garbage)
    return [f"freed {b.name}" for b in garbage] + [
        f"collected {len(garbage)} blocks, {cells} cells"]


def cmd_compact(heap, pool_name):
    pool = get_pool(heap, pool_name)
    output = []
    position = 0
    for block in pool.blocks:    # sliding down preserves the list order
        if block.start != position:
            output.append(f"moved {block.name} {block.start} to {position}")
            heap.set_attribute(block, "start", position)
        position = block.end
    heap.set_attribute(pool, "cursor", 0)
    output.append(f"compacted {len(output)} blocks")
    return output


def cmd_undo(heap):
    heap.undo()
    return []


def cmd_map(heap, pool_name):
    pool = get_pool(heap, pool_name)
    spans = [(b.start, b.size, b.name) for b in pool.blocks]
    spans += [(start, size, "-") for start, size in pool.gaps()]
    return [f"{start}-{start + size - 1} {name}"
            for start, size, name in sorted(spans)]


def cmd_stats(heap):
    output = []
    for name, pool in sorted(heap.pools.items()):
        used = sum(b.size for b in pool.blocks)
        free = pool.size - used
        largest = max((size for _, size in pool.gaps()), default=0)
        frag = 100 * (free - largest) // free if free else 0
        output.append(
            f"{name} used {used}/{pool.size} largest {largest} frag {frag}%")
    return output


# command: (handler, argument types, can be undone)
COMMANDS = {
    "pool": (cmd_pool, (name_arg, number_arg, policy_arg), True),
    "alloc": (cmd_alloc, (name_arg, name_arg, number_arg), True),
    "resize": (cmd_resize, (name_arg, number_arg), True),
    "free": (cmd_free, (name_arg,), True),
    "link": (cmd_link, (name_arg, name_arg), True),
    "unlink": (cmd_unlink, (name_arg, name_arg), True),
    "root": (cmd_root, (name_arg,), True),
    "unroot": (cmd_unroot, (name_arg,), True),
    "collect": (cmd_collect, (name_arg,), True),
    "compact": (cmd_compact, (name_arg,), True),
    "undo": (cmd_undo, (), False),
    "map": (cmd_map, (name_arg,), False),
    "stats": (cmd_stats, (), False),
}


def execute(heap, words):
    if not words or words[0] not in COMMANDS:
        raise CommandError("unknown command")
    handler, types, undoable = COMMANDS[words[0]]
    if len(words) - 1 != len(types):
        raise CommandError("bad arguments")
    args = [convert(word) for convert, word in zip(types, words[1:])]
    # Handlers raise before their first mutation, so failures need no rollback.
    output = handler(heap, *args)
    if undoable:
        heap.commit()
    return output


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
