"""Simulate a memory manager: pools of cells, named blocks, links and garbage collection.

Commands are read from stdin. The whole simulation is held in an immutable
`State`; each successful changing command replaces it, which makes `undo` a
matter of going back to the previous one.
"""

import re
import sys
from dataclasses import dataclass, field, replace

ALIGNMENT = 4
POLICIES = ("first", "best", "worst", "next")


class CommandError(Exception):
    """A command that cannot be carried out; the text is the message to print."""


# --- Model -----------------------------------------------------------------


@dataclass(frozen=True)
class Pool:
    size: int
    policy: str
    cursor: int = 0


@dataclass(frozen=True)
class Block:
    name: str
    pool: str
    start: int
    size: int

    @property
    def end(self):
        return self.start + self.size


@dataclass(frozen=True)
class Gap:
    start: int
    size: int

    @property
    def end(self):
        return self.start + self.size


@dataclass(frozen=True)
class State:
    """A complete snapshot. The dictionaries must never be modified in place."""

    pools: dict = field(default_factory=dict)  # name -> Pool
    blocks: dict = field(default_factory=dict)  # name -> Block
    links: frozenset = frozenset()  # (from name, to name)
    roots: frozenset = frozenset()  # block names

    def blocks_in(self, pool_name):
        """The blocks of a pool in address order."""
        members = [b for b in self.blocks.values() if b.pool == pool_name]
        return sorted(members, key=lambda block: block.start)

    def layout(self, pool_name):
        """The blocks and gaps of a pool in address order."""
        regions = []
        position = 0
        for block in self.blocks_in(pool_name):
            if block.start > position:
                regions.append(Gap(position, block.start - position))
            regions.append(block)
            position = block.end
        size = self.pools[pool_name].size
        if size > position:
            regions.append(Gap(position, size - position))
        return regions

    def gaps(self, pool_name):
        return [r for r in self.layout(pool_name) if isinstance(r, Gap)]

    def reachable(self):
        """Names of all blocks reachable from the roots, roots included."""
        targets = {}
        for source, target in self.links:
            targets.setdefault(source, []).append(target)
        seen = set(self.roots)
        pending = list(seen)
        while pending:
            for target in targets.get(pending.pop(), ()):
                if target not in seen:
                    seen.add(target)
                    pending.append(target)
        return seen

    # Each method below returns a changed copy.

    def with_pool(self, name, pool):
        return replace(self, pools={**self.pools, name: pool})

    def with_blocks(self, *blocks):
        return replace(self, blocks={**self.blocks, **{b.name: b for b in blocks}})

    def with_block_placed(self, block):
        """Put a block at a newly chosen address, advancing the pool's cursor."""
        pool = replace(self.pools[block.pool], cursor=block.end)
        return self.with_blocks(block).with_pool(block.pool, pool)

    def without_blocks(self, names):
        """Remove blocks together with their links and root marks."""
        return replace(
            self,
            blocks={n: b for n, b in self.blocks.items() if n not in names},
            links=frozenset(
                (a, b) for a, b in self.links if a not in names and b not in names
            ),
            roots=self.roots - names,
        )


def choose_gap(pool, gaps, size):
    """Pick a gap of at least `size` cells by the pool's policy.

    `gaps` is in address order, so min, max and next all settle ties in favour
    of the lowest address.
    """
    fitting = [gap for gap in gaps if gap.size >= size]
    if not fitting:
        raise CommandError("no room")
    if pool.policy == "best":
        return min(fitting, key=lambda gap: gap.size)
    if pool.policy == "worst":
        return max(fitting, key=lambda gap: gap.size)
    if pool.policy == "next":
        return next((g for g in fitting if g.start >= pool.cursor), fitting[0])
    return fitting[0]


def align(size):
    return -(-size // ALIGNMENT) * ALIGNMENT


def describe_placement(block):
    return f"{block.name} at {block.start} size {block.size}"


# --- Commands --------------------------------------------------------------


class MemoryManager:
    """Carries out commands. Each method returns the list of lines to print."""

    def __init__(self):
        self.state = State()
        self.history = []

    def _commit(self, state):
        self.history.append(self.state)
        self.state = state

    def _require_pool(self, name):
        if name not in self.state.pools:
            raise CommandError("unknown pool")
        return self.state.pools[name]

    def _require_block(self, name):
        if name not in self.state.blocks:
            raise CommandError("unknown block")
        return self.state.blocks[name]

    def create_pool(self, name, size, policy):
        if name in self.state.pools:
            raise CommandError("duplicate pool")
        self._commit(self.state.with_pool(name, Pool(size, policy)))
        return []

    def alloc(self, name, pool_name, size):
        pool = self._require_pool(pool_name)
        if name in self.state.blocks:
            raise CommandError("duplicate block")
        size = align(size)
        gap = choose_gap(pool, self.state.gaps(pool_name), size)
        block = Block(name, pool_name, gap.start, size)
        self._commit(self.state.with_block_placed(block))
        return [describe_placement(block)]

    def resize(self, name, size):
        block = self._require_block(name)
        size = align(size)
        gaps = self.state.gaps(block.pool)
        spare = next((gap.size for gap in gaps if gap.start == block.end), 0)
        if size <= block.size + spare:
            block = replace(block, size=size)
            self._commit(self.state.with_blocks(block))
        else:
            gap = choose_gap(self.state.pools[block.pool], gaps, size)
            block = replace(block, start=gap.start, size=size)
            self._commit(self.state.with_block_placed(block))
        return [describe_placement(block)]

    def free(self, name):
        self._require_block(name)
        self._commit(self.state.without_blocks({name}))
        return []

    def link(self, source, target):
        self._require_block(source)
        self._require_block(target)
        links = self.state.links
        if (source, target) in links:
            raise CommandError("already linked")
        self._commit(replace(self.state, links=links | {(source, target)}))
        return []

    def unlink(self, source, target):
        self._require_block(source)
        self._require_block(target)
        links = self.state.links
        if (source, target) not in links:
            raise CommandError("not linked")
        self._commit(replace(self.state, links=links - {(source, target)}))
        return []

    def root(self, name):
        self._require_block(name)
        if name in self.state.roots:
            raise CommandError("already root")
        self._commit(replace(self.state, roots=self.state.roots | {name}))
        return []

    def unroot(self, name):
        self._require_block(name)
        if name not in self.state.roots:
            raise CommandError("not root")
        self._commit(replace(self.state, roots=self.state.roots - {name}))
        return []

    def collect(self, pool_name):
        self._require_pool(pool_name)
        reachable = self.state.reachable()
        garbage = [
            b for b in self.state.blocks_in(pool_name) if b.name not in reachable
        ]
        self._commit(self.state.without_blocks({b.name for b in garbage}))
        cells = sum(block.size for block in garbage)
        return [f"freed {block.name}" for block in garbage] + [
            f"collected {len(garbage)} blocks, {cells} cells"
        ]

    def compact(self, pool_name):
        pool = self._require_pool(pool_name)
        lines = []
        moved = []
        position = 0
        for block in self.state.blocks_in(pool_name):
            if block.start != position:
                lines.append(f"moved {block.name} {block.start} to {position}")
                moved.append(replace(block, start=position))
            position += block.size
        state = self.state.with_blocks(*moved)
        self._commit(state.with_pool(pool_name, replace(pool, cursor=0)))
        return lines + [f"compacted {len(moved)} blocks"]

    def undo(self):
        if not self.history:
            raise CommandError("nothing to undo")
        self.state = self.history.pop()
        return []

    def map(self, pool_name):
        self._require_pool(pool_name)
        return [
            f"{region.start}-{region.end - 1} "
            + (region.name if isinstance(region, Block) else "-")
            for region in self.state.layout(pool_name)
        ]

    def stats(self):
        lines = []
        for name, pool in sorted(self.state.pools.items()):
            gap_sizes = [gap.size for gap in self.state.gaps(name)]
            free = sum(gap_sizes)
            largest = max(gap_sizes, default=0)
            fragmentation = 100 * (free - largest) // free if free else 0
            lines.append(
                f"{name} used {pool.size - free}/{pool.size}"
                f" largest {largest} frag {fragmentation}%"
            )
        return lines


# --- Command language ------------------------------------------------------


def parse_name(word):
    if not re.fullmatch(r"[a-z]{1,8}", word):
        raise CommandError("bad arguments")
    return word


def parse_size(word):
    if not re.fullmatch(r"[0-9]{1,5}", word) or int(word) == 0:
        raise CommandError("bad arguments")
    return int(word)


def parse_policy(word):
    if word not in POLICIES:
        raise CommandError("bad arguments")
    return word


# Command word -> (method, parser of each argument).
COMMANDS = {
    "pool": (MemoryManager.create_pool, (parse_name, parse_size, parse_policy)),
    "alloc": (MemoryManager.alloc, (parse_name, parse_name, parse_size)),
    "resize": (MemoryManager.resize, (parse_name, parse_size)),
    "free": (MemoryManager.free, (parse_name,)),
    "link": (MemoryManager.link, (parse_name, parse_name)),
    "unlink": (MemoryManager.unlink, (parse_name, parse_name)),
    "root": (MemoryManager.root, (parse_name,)),
    "unroot": (MemoryManager.unroot, (parse_name,)),
    "collect": (MemoryManager.collect, (parse_name,)),
    "compact": (MemoryManager.compact, (parse_name,)),
    "undo": (MemoryManager.undo, ()),
    "map": (MemoryManager.map, (parse_name,)),
    "stats": (MemoryManager.stats, ()),
}


def execute(manager, words):
    command, *arguments = words
    if command not in COMMANDS:
        raise CommandError("unknown command")
    method, parsers = COMMANDS[command]
    if len(arguments) != len(parsers):
        raise CommandError("bad arguments")
    return method(manager, *(parse(word) for parse, word in zip(parsers, arguments)))


def run(text):
    """Yield the output lines for a whole input."""
    manager = MemoryManager()
    for number, line in enumerate(text.split("\n"), start=1):
        words = line.split()
        if not words or line.startswith("#"):
            continue
        try:
            yield from execute(manager, words)
        except CommandError as error:
            yield f"line {number}: {error}"


def main():
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
