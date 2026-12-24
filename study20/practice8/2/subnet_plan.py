"""Plan IPv4 address allocations inside a set of address pools.

Commands:

    pool NAME CIDR            declare a pool
    reserve POOL CIDR NOTE    set aside an exact block
    alloc POOL HOSTS NAME     best-fit block with room for HOSTS hosts
    free POOL NAME            release an allocation
    find ADDRESS              which block holds this address?
    show POOL                 allocations, free blocks and utilisation
    summary CIDR CIDR ...     fewest blocks covering exactly the same addresses
"""

from __future__ import annotations

import inspect
import sys
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from functools import wraps
from itertools import chain
from typing import Generic, NamedTuple, Protocol, Self, TypeVar

ADDRESS_BITS = 32


class PlanError(Exception):
    """A command that could not be carried out."""


class AddressError(PlanError):
    def __init__(self, text: str, reason: str) -> None:
        super().__init__(f"{text!r}: {reason}")
        self.text = text
        self.reason = reason


class PoolExhausted(PlanError):
    def __init__(self, pool: str, wanted: int, largest: int | None) -> None:
        available = "nothing free" if largest is None else f"largest free is /{largest}"
        super().__init__(f"pool {pool} has no room for a /{wanted} ({available})")
        self.pool = pool
        self.wanted = wanted
        self.largest = largest


def parse_address(text: str) -> int:
    parts = text.split(".")
    if len(parts) != 4:
        raise AddressError(text, "expected four octets")
    value = 0
    for part in parts:
        if not part.isdecimal() or (octet := int(part)) > 255:
            raise AddressError(text, f"bad octet {part!r}")
        value = value << 8 | octet
    return value


def format_address(value: int) -> str:
    return ".".join(str(octet) for octet in value.to_bytes(4, "big"))


@dataclass(frozen=True, order=True, slots=True)
class Block:
    """An aligned power-of-two range of addresses, ordered by position."""

    base: int
    prefix: int

    @classmethod
    def parse(cls, text: str) -> Self:
        address, slash, length = text.partition("/")
        base = parse_address(address)
        if not slash:
            return cls(base, ADDRESS_BITS)
        if not length.isdecimal() or (prefix := int(length)) > ADDRESS_BITS:
            raise AddressError(text, "bad prefix length")
        block = cls(base, prefix)
        if base % block.size:
            raise AddressError(text, "host bits are set")
        return block

    @staticmethod
    def for_hosts(hosts: int) -> int:
        """Longest prefix with room for hosts plus network and broadcast."""
        return ADDRESS_BITS - (hosts + 1).bit_length()

    @property
    def size(self) -> int:
        return 1 << (ADDRESS_BITS - self.prefix)

    @property
    def last(self) -> int:
        return self.base + self.size - 1

    @property
    def netmask(self) -> str:
        return format_address((1 << ADDRESS_BITS) - self.size)

    @property
    def buddy(self) -> Block:
        return Block(self.base ^ self.size, self.prefix)

    @property
    def parent(self) -> Block:
        return Block(self.base & ~self.size, self.prefix - 1)

    def halves(self) -> tuple[Block, Block]:
        low = Block(self.base, self.prefix + 1)
        return low, low.buddy

    def overlaps(self, other: Block) -> bool:
        return self in other or other in self

    def __contains__(self, item: int | Block) -> bool:
        if isinstance(item, Block):
            return self.base <= item.base and item.last <= self.last
        return self.base <= item <= self.last

    def __str__(self) -> str:
        return f"{format_address(self.base)}/{self.prefix}"

    def __format__(self, spec: str) -> str:
        return format(str(self), spec)


class HasBlock(Protocol):
    @property
    def block(self) -> Block: ...


T = TypeVar("T", bound=HasBlock)


class BlockTable(Generic[T]):
    """Entries keyed by name, iterated in address order."""

    def __init__(self) -> None:
        self._entries: dict[str, T] = {}

    def add(self, name: str, entry: T) -> None:
        if name in self._entries:
            raise PlanError(f"{name} already exists")
        for other_name, other in self._entries.items():
            if entry.block.overlaps(other.block):
                raise PlanError(f"{entry.block} overlaps {other_name} ({other.block})")
        self._entries[name] = entry

    def pop(self, name: str) -> T:
        entry = self[name]
        del self._entries[name]
        return entry

    def holding(self, address: int) -> T | None:
        return next((entry for entry in self if address in entry.block), None)

    def __getitem__(self, name: str) -> T:
        try:
            return self._entries[name]
        except KeyError:
            raise PlanError(f"no such entry: {name}") from None

    def __iter__(self) -> Iterator[T]:
        return iter(sorted(self._entries.values(), key=lambda entry: entry.block))

    def __len__(self) -> int:
        return len(self._entries)


class Allocation(NamedTuple):
    name: str
    block: Block
    hosts: int | None = None

    def describe(self) -> str:
        if self.hosts is None:
            return "reserved"
        usable = self.block.size - 2
        return f"{self.hosts}/{usable} hosts, mask {self.block.netmask}"


@dataclass
class Pool:
    """A buddy allocator over one block."""

    name: str
    block: Block
    allocations: BlockTable[Allocation] = field(default_factory=BlockTable)
    free: set[Block] = field(init=False)

    def __post_init__(self) -> None:
        self.free = {self.block}

    def allocate(self, name: str, hosts: int) -> Allocation:
        prefix = Block.for_hosts(hosts)
        # Best fit: the smallest sufficient block, lowest address first.
        candidates = [block for block in self.free if block.prefix <= prefix]
        if not candidates:
            largest = min((block.prefix for block in self.free), default=None)
            raise PoolExhausted(self.name, prefix, largest)
        source = min(candidates, key=lambda block: (-block.prefix, block.base))
        return self._claim(Allocation(name, Block(source.base, prefix), hosts))

    def reserve(self, name: str, block: Block) -> Allocation:
        if block not in self.block:
            raise PlanError(f"{block} is outside pool {self.name} ({self.block})")
        return self._claim(Allocation(name, block))

    def _claim(self, allocation: Allocation) -> Allocation:
        self.allocations.add(allocation.name, allocation)
        target = allocation.block
        current = next(block for block in self.free if target in block)
        self.free.remove(current)
        while current != target:
            low, high = current.halves()
            current, spare = (low, high) if target in low else (high, low)
            self.free.add(spare)
        return allocation

    def release(self, name: str) -> Block:
        block = released = self.allocations.pop(name).block
        while block != self.block and block.buddy in self.free:
            self.free.remove(block.buddy)
            block = block.parent
        self.free.add(block)
        return released

    @property
    def used(self) -> int:
        return self.block.size - sum(block.size for block in self.free)


def summarize(blocks: Iterable[Block]) -> list[Block]:
    """Merge overlapping and adjacent blocks into the fewest blocks."""
    result: list[Block] = []
    for block in sorted(blocks):
        if result and block in result[-1]:
            continue
        result.append(block)
        while len(result) > 1 and result[-2].prefix and result[-1].buddy == result[-2]:
            result[-2:] = [result[-1].parent]
    return result


Command = Callable[..., Iterator[str]]


class Planner:
    commands: dict[str, Command] = {}

    def __init__(self) -> None:
        self.pools: BlockTable[Pool] = BlockTable()

    def execute(self, line: str) -> Iterator[str]:
        name, *arguments = line.split()
        if (handler := self.commands.get(name)) is None:
            raise PlanError(f"unknown command {name!r}")
        return handler(self, *arguments)


def command(function: Command) -> Command:
    """Register a planner command, checking its argument count."""
    signature = inspect.signature(function)
    usage = " ".join([function.__name__, *(p.upper() for p in [*signature.parameters][1:])])

    @wraps(function)
    def checked(planner: Planner, *arguments: str) -> Iterator[str]:
        try:
            signature.bind(planner, *arguments)
        except TypeError:
            raise PlanError(f"usage: {usage}") from None
        return function(planner, *arguments)

    Planner.commands[function.__name__] = checked
    return checked


@command
def pool(planner: Planner, name: str, cidr: str) -> Iterator[str]:
    planner.pools.add(name, created := Pool(name, Block.parse(cidr)))
    yield f"pool {name}: {created.block}, {created.block.size} addresses"


@command
def reserve(planner: Planner, pool: str, cidr: str, *note: str) -> Iterator[str]:
    label = "-".join(note) or f"reserved-{cidr}"
    claimed = planner.pools[pool].reserve(label, Block.parse(cidr))
    yield f"{claimed.name} -> {claimed.block}"


@command
def alloc(planner: Planner, pool: str, hosts: str, name: str) -> Iterator[str]:
    if not hosts.isdecimal() or not 0 < int(hosts) < 1 << (ADDRESS_BITS - 1):
        raise PlanError(f"bad host count {hosts!r}")
    claimed = planner.pools[pool].allocate(name, int(hosts))
    yield f"{claimed.name} -> {claimed.block}"


@command
def free(planner: Planner, pool: str, name: str) -> Iterator[str]:
    yield f"released {planner.pools[pool].release(name)}"


@command
def find(planner: Planner, address: str) -> Iterator[str]:
    value = parse_address(address)
    if (pool := planner.pools.holding(value)) is None:
        yield f"{address} is in no pool"
    elif (entry := pool.allocations.holding(value)) is None:
        yield f"{address} is free in {pool.name}"
    else:
        offset = value - entry.block.base
        yield f"{address} is {pool.name}/{entry.name} ({entry.block}, offset {offset})"


@command
def show(planner: Planner, pool: str) -> Iterator[str]:
    target = planner.pools[pool]
    share = target.used / target.block.size
    yield f"{target.name} {target.block}: {len(target.allocations)} blocks, {share:.1%} used"
    taken = ((a.block, a.name, a.describe()) for a in target.allocations)
    spare = ((block, "-", "free") for block in target.free)
    for block, name, detail in sorted(chain(taken, spare)):
        yield f"  {block:<18} {name:<14} {detail}"


@command
def summary(planner: Planner, *cidrs: str) -> Iterator[str]:
    merged = summarize(map(Block.parse, cidrs))
    yield f"{len(cidrs)} -> {len(merged)}: {' '.join(map(str, merged))}"


def main() -> None:
    planner = Planner()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            for output in planner.execute(line):
                print(output)
        except PlanError as error:
            print(f"line {number}: {type(error).__name__}: {error}")


if __name__ == "__main__":
    main()
