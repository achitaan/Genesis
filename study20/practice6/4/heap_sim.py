"""Replay one allocation script against several garbage collectors.

The script manipulates named roots and object fields:

    new x 3          allocate an object with 3 fields and point root x at it
    x.0 = y          store a reference (or nil) in a field
    x = y.1          load a field into a root
    drop x           forget the root
    gc               ask for a collection
    show             print the live objects

A header line "heap N" sets the size in cells; an object with k fields takes
k + 1 cells.  Every collector runs the same script, and the report compares
what each one freed, moved, and failed on.
"""
import abc
import re
import sys
from collections import deque


class HeapFull(Exception):
    pass


class ScriptError(Exception):
    pass


class Obj:
    __slots__ = ("ident", "fields", "address", "count", "age")

    def __init__(self, ident, size, address):
        self.ident = ident
        self.fields = [None] * size
        self.address = address
        self.count = 0
        self.age = 0

    @property
    def cells(self):
        return len(self.fields) + 1

    def __repr__(self):
        inside = ",".join(f"#{f.ident}" if f else "-" for f in self.fields)
        return f"#{self.ident}({inside})@{self.address}"


class Collector(abc.ABC):
    """Mutator interface plus bookkeeping shared by all the strategies."""

    label = "?"

    def __init__(self, size):
        self.size = size
        self.roots = {}
        self.objects = []
        self.serial = 0
        self.stats = dict(allocated=0, freed=0, moved=0, collections=0, traced=0, failed=0)

    @abc.abstractmethod
    def find_space(self, cells):
        """Return an address for that many cells, or None."""

    @abc.abstractmethod
    def collect(self):
        """Reclaim what the strategy can reclaim."""

    def allocate(self, size):
        address = self.find_space(size + 1)
        if address is None:
            self.collect()
            address = self.find_space(size + 1)
        if address is None:
            self.stats["failed"] += 1
            raise HeapFull(f"no room for {size + 1} cells")
        self.serial += 1
        obj = Obj(self.serial, size, address)
        self.objects.append(obj)
        self.stats["allocated"] += 1
        return obj

    def set_root(self, name, obj):
        self.roots[name] = obj

    def drop_root(self, name):
        del self.roots[name]

    def set_field(self, obj, index, value):
        obj.fields[index] = value

    def reachable(self, extra=()):
        """Breadth-first trace from the roots, in visiting order."""
        order = []
        seen = set()
        queue = deque(o for o in (*self.roots.values(), *extra) if o)
        while queue:
            obj = queue.popleft()
            if obj.ident in seen:
                continue
            seen.add(obj.ident)
            order.append(obj)
            queue.extend(f for f in obj.fields if f)
        self.stats["traced"] += len(order)
        return order

    def used(self):
        return sum(o.cells for o in self.objects)

    def free_gaps(self):
        """Yield (address, length) of every hole, in address order."""
        at = 0
        for obj in sorted(self.objects, key=lambda o: o.address):
            if obj.address > at:
                yield at, obj.address - at
            at = obj.address + obj.cells
        if at < self.size:
            yield at, self.size - at


class FreeList(Collector):
    """First-fit placement in the holes, shared by the non-moving strategies."""

    def find_space(self, cells):
        return next((at for at, room in self.free_gaps() if room >= cells), None)


class MarkSweep(FreeList):
    label = "mark-sweep"

    def collect(self):
        self.stats["collections"] += 1
        marked = {o.ident for o in self.reachable()}
        before = len(self.objects)
        self.objects = [o for o in self.objects if o.ident in marked]
        self.stats["freed"] += before - len(self.objects)


class RefCount(FreeList):
    """Frees immediately, and leaks cycles unless they are broken by hand."""

    label = "refcount"

    def collect(self):
        self.stats["collections"] += 1

    def retain(self, obj):
        if obj:
            obj.count += 1

    def release(self, obj):
        pending = [obj] if obj else []
        while pending:
            victim = pending.pop()
            victim.count -= 1
            if victim.count == 0:
                self.objects.remove(victim)
                self.stats["freed"] += 1
                pending.extend(f for f in victim.fields if f)

    def set_root(self, name, obj):
        self.retain(obj)
        old = self.roots.get(name)
        super().set_root(name, obj)
        self.release(old)

    def drop_root(self, name):
        old = self.roots[name]
        super().drop_root(name)
        self.release(old)

    def set_field(self, obj, index, value):
        self.retain(value)
        old = obj.fields[index]
        super().set_field(obj, index, value)
        self.release(old)


class MarkCompact(Collector):
    label = "mark-compact"

    def find_space(self, cells):
        at = self.used_top()
        return at if at + cells <= self.size else None

    def used_top(self):
        return max((o.address + o.cells for o in self.objects), default=0)

    def collect(self):
        self.stats["collections"] += 1
        marked = {o.ident for o in self.reachable()}
        survivors = [o for o in self.objects if o.ident in marked]
        self.stats["freed"] += len(self.objects) - len(survivors)
        self.objects = survivors
        self.slide(survivors, 0)

    def slide(self, objects, at):
        for obj in objects:
            if obj.address != at:
                obj.address = at
                self.stats["moved"] += 1
            at += obj.cells


class SemiSpace(MarkCompact):
    """Cheney's copying collector: only half of the heap is usable."""

    label = "semispace"

    def __init__(self, size):
        super().__init__(size)
        self.half = size // 2
        self.base = 0

    def used_top(self):
        return max((o.address + o.cells for o in self.objects), default=self.base)

    def find_space(self, cells):
        at = self.used_top()
        return at if at + cells <= self.base + self.half else None

    def collect(self):
        self.stats["collections"] += 1
        self.base = self.half - self.base
        copied = self.reachable()
        self.stats["freed"] += len(self.objects) - len(copied)
        self.objects = copied
        self.slide(copied, self.base)


class Generational(MarkCompact):
    """A nursery in front of a compacted old space, with a remembered set."""

    label = "generational"
    PROMOTE_AFTER = 2

    def __init__(self, size):
        super().__init__(size)
        self.remembered = {}

    def young(self):
        return [o for o in self.objects if o.age < self.PROMOTE_AFTER]

    def set_field(self, obj, index, value):
        super().set_field(obj, index, value)
        if value and obj.age >= self.PROMOTE_AFTER > value.age:
            self.remembered[obj.ident] = obj

    def collect(self):
        """Collect the nursery; fall back to a full collection if it stays crowded."""
        self.stats["collections"] += 1
        live = self.trace_young()
        self.finish(live, {o.ident for o in self.objects if o.age >= self.PROMOTE_AFTER})
        if self.used() * 4 > self.size * 3:
            self.stats["collections"] += 1
            self.finish({o.ident for o in self.reachable()}, set())

    def trace_young(self):
        """Trace without entering old objects, except the remembered ones."""
        stack = [o for o in self.roots.values() if o]
        for obj in self.remembered.values():
            stack.extend(f for f in obj.fields if f)
        seen = set()
        while stack:
            obj = stack.pop()
            if obj.ident not in seen and obj.age < self.PROMOTE_AFTER:
                seen.add(obj.ident)
                stack.extend(f for f in obj.fields if f)
        self.stats["traced"] += len(seen)
        return seen

    def finish(self, live, spared):
        survivors = [o for o in self.objects if o.ident in live or o.ident in spared]
        self.stats["freed"] += len(self.objects) - len(survivors)
        for obj in survivors:
            obj.age += 1
        survivors.sort(key=lambda o: o.age < self.PROMOTE_AFTER)
        self.objects = survivors
        self.slide(survivors, 0)
        self.remembered = {
            o.ident: o for o in survivors if o.age >= self.PROMOTE_AFTER
            and any(f and f.age < self.PROMOTE_AFTER for f in o.fields)
        }


COLLECTORS = (RefCount, MarkSweep, MarkCompact, SemiSpace, Generational)

NAME = r"([a-z]\w*)"
FORMS = [
    ("new", re.compile(rf"new {NAME} (\d+)")),
    ("load", re.compile(rf"{NAME} ?= ?{NAME}\.(\d+)")),
    ("store", re.compile(rf"{NAME}\.(\d+) ?= ?{NAME}")),
    ("copy", re.compile(rf"{NAME} ?= ?{NAME}")),
    ("drop", re.compile(rf"drop {NAME}")),
    ("gc", re.compile("gc")),
    ("show", re.compile("show")),
]


def parse(lines):
    program = []
    for number, line in enumerate(lines, 2):
        text = " ".join(line.partition("#")[0].split())
        if not text:
            continue
        for kind, form in FORMS:
            if found := form.fullmatch(text):
                program.append((number, kind, found.groups()))
                break
        else:
            print(f"line {number}: cannot parse {text!r}, skipped")
    return program


class Machine:
    def __init__(self, heap):
        self.heap = heap

    def value(self, name):
        if name == "nil":
            return None
        if name not in self.heap.roots:
            raise ScriptError(f"{name} is not defined")
        return self.heap.roots[name]

    def field(self, name, index):
        obj = self.value(name)
        if obj is None:
            raise ScriptError(f"{name} is nil")
        if int(index) >= len(obj.fields):
            raise ScriptError(f"{name} has only {len(obj.fields)} fields")
        return obj, int(index)

    def step(self, kind, args):
        heap = self.heap
        if kind == "new":
            heap.set_root(args[0], heap.allocate(int(args[1])))
        elif kind == "copy":
            heap.set_root(args[0], self.value(args[1]))
        elif kind == "load":
            obj, index = self.field(*args[1:])
            heap.set_root(args[0], obj.fields[index])
        elif kind == "store":
            obj, index = self.field(*args[:2])
            heap.set_field(obj, index, self.value(args[2]))
        elif kind == "drop":
            self.value(args[0])
            heap.drop_root(args[0])
        elif kind == "gc":
            heap.collect()
        else:
            print("   ", *sorted(heap.objects, key=lambda o: o.address))

    def run(self, program):
        for number, kind, args in program:
            try:
                self.step(kind, args)
            except (ScriptError, HeapFull) as problem:
                print(f"    line {number}: {problem}")


def report(heaps):
    columns = list(heaps[0].stats)
    print(f"{'collector':<14}" + "".join(f"{c:>12}" for c in columns) + f"{'garbage':>9}{'holes':>7}")
    for heap in heaps:
        cells = "".join(f"{heap.stats[c]:>12}" for c in columns)
        garbage = len(heap.objects) - len(heap.reachable())
        print(f"{heap.label:<14}{cells}{garbage:>9}{sum(1 for _ in heap.free_gaps()):>7}")


def main():
    header = re.fullmatch(r"heap (\d+)", sys.stdin.readline().strip())
    if not header or not 4 <= int(header[1]) <= 10000:
        sys.exit("the first line must be 'heap N' with N from 4 to 10000")
    program = parse(sys.stdin)
    heaps = [cls(int(header[1])) for cls in COLLECTORS]
    for heap in heaps:
        print(f"{heap.label}:")
        Machine(heap).run(program)
    print()
    report(heaps)


if __name__ == "__main__":
    main()
