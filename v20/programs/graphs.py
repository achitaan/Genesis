import sys, heapq
from collections import OrderedDict, deque
from typing import Generic, TypeVar, Hashable, Any
K = TypeVar("K", bound=Hashable); V = TypeVar("V")
class LRU(Generic[K, V]):
    def __init__(self, cap: int = 3):
        if cap <= 0: raise ValueError("capacity must be positive")
        self.cap = cap; self._d: OrderedDict[K, V] = OrderedDict(); self.hits = self.misses = 0
    def get(self, k: K, default: V | None = None) -> V | None:
        if k in self._d: self._d.move_to_end(k); self.hits += 1; return self._d[k]
        self.misses += 1; return default
    def put(self, k: K, v: V) -> None:
        if k in self._d: self._d.move_to_end(k)
        self._d[k] = v
        while len(self._d) > self.cap: old, _ = self._d.popitem(last=False); print("evict", old)
    def __contains__(self, k): return k in self._d
    def __repr__(self): return f"{self.__class__.__name__}({', '.join(f'{k}={v}' for k, v in self._d.items())})"
c = LRU[str, int](2)
for op in "a1 b2 ?a c3 ?b ?c a9".split():
    if op[0] == "?": print(op[1], c.get(op[1], -1))
    else: c.put(op[0], int(op[1:]))
print(c, c.hits, c.misses, "a" in c)
class Graph:
    def __init__(self): self.adj = {}
    def edge(self, a, b, w=1, both=True):
        self.adj.setdefault(a, {})[b] = w; self.adj.setdefault(b, {})
        if both: self.adj[b][a] = w
        return self
    def dijkstra(self, s):
        dist, prev, q = {s: 0}, {}, [(0, s)]
        while q:
            d, u = heapq.heappop(q)
            if d > dist.get(u, float("inf")): continue
            for v, w in self.adj[u].items():
                nd = d + w
                if nd < dist.get(v, float("inf")): dist[v], prev[v] = nd, u; heapq.heappush(q, (nd, v))
        return dist, prev
    def path(self, a, b):
        dist, prev = self.dijkstra(a)
        if b not in dist: return None, []
        p = [b]
        while p[-1] != a: p.append(prev[p[-1]])
        return dist[b], p[::-1]
    def topo(self):
        deg = {v: 0 for v in self.adj}
        for vs in self.adj.values():
            for v in vs: deg[v] += 1
        q = deque(sorted(v for v, n in deg.items() if n == 0)); out = []
        while q:
            u = q.popleft(); out.append(u)
            for v in sorted(self.adj[u]):
                deg[v] -= 1
                if not deg[v]: q.append(v)
        if len(out) != len(self.adj): raise ValueError(f"cycle among {sorted(set(self.adj) - set(out))}")
        return out
g = Graph().edge("a", "b", 4).edge("a", "c", 1).edge("c", "b", 2).edge("b", "d", 5); g.edge("x", "y")
print(g.path("a", "d"), g.path("a", "x"), g.dijkstra("d")[0])
h = Graph()
for a, b in (("shirt", "tie"), ("tie", "jacket"), ("pants", "shoes"), ("pants", "belt"), ("belt", "jacket")): h.edge(a, b, both=False)
print(h.topo())
try: h.edge("jacket", "shirt", both=False).topo()
except ValueError as e: print(e)
class UnionFind:
    def __init__(self, xs): self.p = {x: x for x in xs}; self.size = dict.fromkeys(self.p, 1)
    def find(self, x):
        while self.p[x] != x: self.p[x] = self.p[self.p[x]]; x = self.p[x]
        return x
    def union(self, a, b):
        a, b = self.find(a), self.find(b)
        if a == b: return False
        if self.size[a] < self.size[b]: a, b = b, a
        self.p[b] = a; self.size[a] += self.size[b]; return True
    @property
    def groups(self):
        out = {}
        for x in self.p: out.setdefault(self.find(x), []).append(x)
        return list(out.values())
u = UnionFind(range(6)); print([u.union(*p) for p in [(0, 1), (2, 3), (1, 3), (0, 2)]], u.groups)
