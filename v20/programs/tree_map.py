import sys, re, json
from collections import deque, ChainMap
from functools import reduce, wraps, partial
from itertools import count, groupby, chain
class Node:
    __slots__ = ("key", "value", "left", "right", "height")
    def __init__(self, key, value, left=None, right=None):
        self.key, self.value, self.left, self.right = key, value, left, right
        self.height = 1 + max(getattr(left, "height", 0), getattr(right, "height", 0))
def h(n): return n.height if n else 0
def rebuild(n, **kw):
    f = {"key": n.key, "value": n.value, "left": n.left, "right": n.right}
    f.update(kw)
    return balance(Node(**f))
def rot_l(n): r = n.right; return Node(r.key, r.value, Node(n.key, n.value, n.left, r.left), r.right)
def rot_r(n): l = n.left; return Node(l.key, l.value, l.left, Node(n.key, n.value, l.right, n.right))
def balance(n):
    d = h(n.left) - h(n.right)
    if d > 1:
        if h(n.left.left) < h(n.left.right): n = Node(n.key, n.value, rot_l(n.left), n.right)
        return rot_r(n)
    if d < -1:
        if h(n.right.right) < h(n.right.left): n = Node(n.key, n.value, n.left, rot_r(n.right))
        return rot_l(n)
    return n
class TreeMap:
    def __init__(self, items=()):
        self.root, self.n = None, 0
        for k, v in items: self[k] = v
    def __setitem__(self, k, v):
        def put(n):
            if n is None: self.n += 1; return Node(k, v)
            if k == n.key: return Node(k, v, n.left, n.right)
            return balance(Node(n.key, n.value, put(n.left), n.right) if k < n.key else Node(n.key, n.value, n.left, put(n.right)))
        self.root = put(self.root)
    def find(self, k):
        n = self.root
        while n and n.key != k: n = n.left if k < n.key else n.right
        return n
    def __getitem__(self, k):
        n = self.find(k)
        if n is None: raise KeyError(k)
        return n.value
    def get(self, k, default=None): n = self.find(k); return default if n is None else n.value
    def __contains__(self, k): return self.find(k) is not None
    def __len__(self): return self.n
    def __iter__(self):
        stack, n = [], self.root
        while stack or n:
            while n: stack.append(n); n = n.left
            n = stack.pop(); yield n.key; n = n.right
    def items(self): return ((k, self[k]) for k in self)
    def __repr__(self): return "{" + ", ".join(f"{k!r}: {v!r}" for k, v in self.items()) + "}"
t = TreeMap((w, len(w)) for w in "the quick brown fox jumps over the lazy dog again and again".split())
print(t, len(t), h(t.root), "fox" in t, "cat" in t, t.get("cat", -1), t["quick"])
try: t["zebra"]
except KeyError as e: print("missing", e)
for i in range(100): t[f"k{i:02}"] = i
print(len(t), h(t.root), list(t)[:5], sum(v for _, v in t.items()))
def retry(times):
    def deco(fn):
        @wraps(fn)
        def inner(*a):
            for i in count(1):
                try: return fn(*a)
                except ValueError as e:
                    if i >= times: raise RuntimeError(f"{fn.__name__} failed after {i}: {e}") from e
        return inner
    return deco
calls = []
@retry(3)
def flaky(n):
    calls.append(n)
    if len(calls) < n: raise ValueError(f"call {len(calls)}")
    return "done"
print(flaky(2), len(calls))
try: flaky(99)
except RuntimeError as e: print(e)
def compose(*fs): return reduce(lambda f, g: lambda x: g(f(x)), fs)
print(compose(lambda x: x + 1, lambda x: x * 2, str)(4), [k + str(len(list(g))) for k, g in groupby("aaabbc")])
data = json.loads('{"a": [1, 2, {"b": null}], "c": "x\\u00e9", "d": 1.5e3, "e": true}')
def walk(x, path="$"):
    if isinstance(x, dict):
        for k, v in x.items(): yield from walk(v, f"{path}.{k}")
    elif isinstance(x, list):
        for i, v in enumerate(x): yield from walk(v, f"{path}[{i}]")
    else: yield path, x
for p, v in walk(data): print(p, "=", json.dumps(v))
print(json.dumps(data, sort_keys=True), json.dumps({"k": [1, 2]}, indent=2))
