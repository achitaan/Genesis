import sys, itertools, functools, operator, string
from collections import namedtuple, defaultdict, Counter, deque
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import NamedTuple, Iterator, Optional
from functools import lru_cache, cache, reduce
from itertools import groupby, pairwise, product, combinations, chain, islice, accumulate

class Color(Enum):
    RED = auto()
    GREEN = auto()
    BLUE = "b"

class Point(NamedTuple):
    x: int
    y: int

Edge = namedtuple("Edge", "src dst weight")

@dataclass(order=True)
class Item:
    rank: int
    name: str = "none"
    tags: list = field(default_factory=list)

@dataclass(frozen=True)
class Key:
    a: int
    b: str

class Shape:
    SIDES = 4
    count = 0
    NAMES = {"sq": SIDES}
    def __init__(self, w, h):
        self.w = w
        self.h = h
    @property
    def area(self):
        return self.w * self.h
    @staticmethod
    def unit():
        return Shape(1, 1)
    @classmethod
    def square(cls, n):
        return cls(n, n * cls.SIDES)
    def __eq__(self, other):
        return isinstance(other, Shape) and self.area == other.area
    def __hash__(self):
        return self.area
    def __repr__(self):
        return f"Shape({self.w}, {self.h})"
    def sides(self):
        return self.SIDES

@cache
def fib(n):
    return n if n < 2 else fib(n - 1) + fib(n - 2)

@lru_cache(maxsize=None)
def grid(a, b):
    if a == 0 or b == 0:
        return 1
    return grid(a - 1, b) + grid(a, b - 1)

def evens(n):
    i = 0
    while True:
        if i >= n:
            return
        yield i
        i += 2

def walk(tree, node, depth=0):
    yield depth, node
    for k in tree.get(node, []):
        yield from walk(tree, k, depth + 1)

def tokens(text):
    word = ""
    for ch in text:
        if ch == " ":
            if word:
                yield word
            word = ""
        else:
            word += ch
    if word:
        yield word

def describe(v):
    match v:
        case None:
            return "none"
        case int() | float():
            return "number"
        case "a" | "b":
            return "letter"
        case str() as s if len(s) > 3:
            return "long " + s
        case _:
            return "other"

def command(line):
    match line.split():
        case []:
            return "empty"
        case ["go", ("north" | "south") as d]:
            return "go " + d
        case ["put", x, *rest] if rest:
            return f"put {x} {rest}"
        case ["put", x]:
            return "put only " + x
        case [first, *_, last]:
            return first + ".." + last
        case [one]:
            return one

def risky(n):
    log = []
    try:
        x = 10 // n
        log.append(x)
    except ZeroDivisionError:
        log.append(-1)
    finally:
        log.append(99)
    return log

print(Color.RED, Color.BLUE.value, Color.GREEN.name, Color.RED == Color.RED, Color.RED is Color.GREEN, [c.name for c in [Color.RED, Color.BLUE]], repr(Color.BLUE))
for c in Color:
    print(c, c.value)
p = Point(3, y=4)
x, y = p
print(p.x + p.y, p[0], x * y, p == (3, 4), p < Point(3, 5), len(p))
es = sorted([Edge("a", "b", 3), Edge("a", "c", 1)], key=operator.attrgetter("weight"))
print([e.dst for e in es], es[0].weight)
i, j = Item(2, "b"), Item(1)
i.tags.append("t")
print(i, j, j < i, Item(1) == j, sorted([i, j])[0].name, j.tags)
print({Key(1, "a"): 2}[Key(1, "a")], Key(1, "a"), Key(1, "a") == Key(1, "b"), len({Key(1, "a"), Key(1, "a")}))
s = Shape.square(2)
print(s.area, Shape.unit().area, s == Shape(4, 4), s, s.sides(), Shape.SIDES, Shape.NAMES, len({s, Shape(16, 1)}))
print(fib(80), grid(8, 9), list(evens(7)), sum(evens(9)), max(evens(5), default=0))
print(list(walk({"a": ["b", "c"], "c": ["d"]}, "a")))
print(list(tokens(" the quick  fox")), next(tokens("x y")), next(tokens(""), "none"))
for v in ("a", "zzzz", "q"):
    print(describe(v))
print(describe(3), describe(None))
for l in ("", "go north", "go west", "put a b c", "put a", "one two three", "solo"):
    print(command(l))
print(risky(3), risky(0))
print(list(pairwise([1, 2, 4])), list(product("ab", [1, 2])), list(combinations(range(4), 2)), list(itertools.permutations("abc", 2)), list(itertools.permutations([1, 2, 3])))
print(list(chain([1], (2, 3))), list(islice(evens(100), 3)), list(islice(range(20), 2, 15, 4)), list(accumulate([1, 2, 3])), list(accumulate([3, 1, 5], max)), list(accumulate([1, 2], operator.mul, initial=5)))
print([(k, list(g)) for k, g in groupby("aabbbc")], [(k, sum(1 for _ in g)) for k, g in groupby([1, 3, 2, 4, 5], key=lambda n: n % 2)])
print(reduce(lambda a, b: a * b, [1, 2, 3, 4]), reduce(operator.add, ["a", "b"], "z"), list(itertools.zip_longest([1, 2, 3], "ab", fillvalue="-")) == [(1, "a"), (2, "b"), (3, "-")])
print(list(zip(*[(1, 2), (3, 4), (5, 6)])), [list(r) for r in zip(*["abc", "def"])], list(zip(*[[1, 2, 3], [4, 5, 6]])))
print(string.ascii_lowercase[:5], string.digits, sorted([(1, "b"), (0, "c")], key=operator.itemgetter(1)), list(map(operator.itemgetter(1, 0), [(1, 2)])))
print(sum([0.1] * 10), sum(x / 10 for x in range(10)), sum([0.5, 1.5]), sum([]), sum([1e16, 1.0, -1e16]))
d = defaultdict(lambda: [0, 0])
d["a"][1] += 2
print(dict(d))
it = itertools.count(5)
print(next(it), next(it), list(itertools.takewhile(lambda x: x < 9, itertools.count(5))), list(itertools.dropwhile(lambda x: x < 3, [1, 5, 2])))
print(list(itertools.batched("abcdefg", 3)), list(islice(itertools.cycle("ab"), 5)), list(itertools.repeat(7, 3)))
import heapq
print(heapq.nlargest(2, [4, 1, 9, 3]), heapq.nsmallest(2, ["bb", "a", "ccc"], key=len))
