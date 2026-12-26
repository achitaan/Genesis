"""Graph toolkit driven by a small command language on stdin.

Commands (one per line, '#' starts a comment):
    graph NAME directed|undirected
    edge U V [WEIGHT]
    node U [U ...]
    path SRC DST          shortest path (Dijkstra, or Bellman-Ford if needed)
    flow SRC DST          maximum flow and minimum cut (Dinic)
    components            connected / strongly connected components
    colour                greedy DSATUR colouring
    topo                  topological order
    info
"""
from __future__ import annotations

import heapq
import sys
from collections import defaultdict, deque
from collections.abc import Callable, Iterator

COMMANDS: dict[str, tuple[Callable, int, int]] = {}


class GraphError(Exception):
    """A user-facing problem with a command."""


def command(name: str, min_args: int = 0, max_args: int | None = None):
    """Register a handler together with its accepted argument count."""
    def register(func):
        upper = min_args if max_args is None else max_args
        COMMANDS[name] = (func, min_args, upper)
        return func
    return register


class Graph:
    def __init__(self, name: str, directed: bool) -> None:
        self.name = name
        self.directed = directed
        # A dict (not a set) keeps insertion order for determinism.
        self.adj: dict[str, dict[str, int]] = {}

    def add_node(self, node: str) -> None:
        self.adj.setdefault(node, {})

    def add_edge(self, u: str, v: str, weight: int) -> None:
        if u == v:
            raise GraphError(f"self-loop on {u} not supported")
        self.add_node(u)
        self.add_node(v)
        self.adj[u][v] = weight
        if not self.directed:
            self.adj[v][u] = weight

    def require(self, *nodes: str) -> None:
        for node in nodes:
            if node not in self.adj:
                raise GraphError(f"unknown node {node}")

    def edges(self) -> Iterator[tuple[str, str, int]]:
        seen: set[frozenset[str]] = set()
        for u, neighbours in self.adj.items():
            for v, w in neighbours.items():
                if not self.directed:
                    key = frozenset((u, v))
                    if key in seen:
                        continue
                    seen.add(key)
                yield u, v, w

    def shortest_path(self, src: str, dst: str) -> tuple[int, list[str]] | None:
        self.require(src, dst)
        negative = any(w < 0 for _, _, w in self.edges())
        if negative and not self.directed:
            raise GraphError("negative weights need a directed graph")
        dist, parent = (self._bellman_ford if negative else self._dijkstra)(src)
        if dst not in dist:
            return None
        route = [dst]
        while route[-1] != src:
            route.append(parent[route[-1]])
        return dist[dst], route[::-1]

    def _dijkstra(self, src):
        dist, parent = {src: 0}, {}
        queue = [(0, src)]
        while queue:
            d, u = heapq.heappop(queue)
            if d > dist[u]:
                continue
            for v, w in self.adj[u].items():
                if v not in dist or d + w < dist[v]:
                    dist[v], parent[v] = d + w, u
                    heapq.heappush(queue, (d + w, v))
        return dist, parent

    def _bellman_ford(self, src):
        dist, parent = {src: 0}, {}
        edges = list(self.edges())
        for _ in range(len(self.adj)):
            changed = False
            for u, v, w in edges:
                if u in dist and (v not in dist or dist[u] + w < dist[v]):
                    dist[v], parent[v] = dist[u] + w, u
                    changed = True
            if not changed:
                return dist, parent
        raise GraphError("negative cycle reachable from source")

    def max_flow(self, src: str, dst: str) -> tuple[int, list[tuple[str, str]]]:
        self.require(src, dst)
        if src == dst:
            raise GraphError("source and sink must differ")
        residual: dict[str, dict[str, int]] = {u: defaultdict(int) for u in self.adj}
        for u, neighbours in self.adj.items():
            for v, capacity in neighbours.items():
                if capacity < 0:
                    raise GraphError("capacities must be non-negative")
                residual[u][v] += capacity
                residual[v][u] += 0

        def levels() -> dict[str, int]:
            level = {src: 0}
            queue = deque([src])
            while queue:
                u = queue.popleft()
                for v, c in residual[u].items():
                    if c > 0 and v not in level:
                        level[v] = level[u] + 1
                        queue.append(v)
            return level

        def augment(u: str, limit: float, level: dict[str, int]) -> int:
            if u == dst:
                return int(limit)
            for v, c in residual[u].items():
                if c > 0 and level.get(v) == level[u] + 1:
                    pushed = augment(v, min(limit, c), level)
                    if pushed:
                        residual[u][v] -= pushed
                        residual[v][u] += pushed
                        return pushed
            level[u] = -1  # dead end; prune for the rest of this phase
            return 0

        total = 0
        while dst in (level := levels()):
            while pushed := augment(src, float("inf"), level):
                total += pushed
        cut = [(u, v) for u, v, _ in self._arcs() if u in level and v not in level]
        return total, sorted(cut)

    def _arcs(self):
        for u, neighbours in self.adj.items():
            for v, w in neighbours.items():
                yield u, v, w

    def components(self) -> list[list[str]]:
        """Tarjan's algorithm; on undirected graphs it yields connected parts."""
        index: dict[str, int] = {}
        low: dict[str, int] = {}
        stack: list[str] = []
        on_stack: set[str] = set()
        found: list[list[str]] = []

        def visit(u: str) -> None:
            index[u] = low[u] = len(index)
            stack.append(u)
            on_stack.add(u)
            for v in self.adj[u]:
                if v not in index:
                    visit(v)
                    low[u] = min(low[u], low[v])
                elif v in on_stack:
                    low[u] = min(low[u], index[v])
            if low[u] == index[u]:
                part = []
                while True:
                    part.append(node := stack.pop())
                    on_stack.discard(node)
                    if node == u:
                        break
                found.append(sorted(part))

        for node in self.adj:
            if node not in index:
                visit(node)
        return sorted(found, key=lambda part: (-len(part), part))

    def colouring(self) -> dict[str, int]:
        neighbours: dict[str, set[str]] = {u: set() for u in self.adj}
        for u, v, _ in self.edges():
            neighbours[u].add(v)
            neighbours[v].add(u)
        colours: dict[str, int] = {}

        def priority(u: str):
            saturation = len({colours[v] for v in neighbours[u] if v in colours})
            return -saturation, -len(neighbours[u]), u

        while len(colours) < len(neighbours):
            node = min((u for u in neighbours if u not in colours), key=priority)
            used = {colours[v] for v in neighbours[node] if v in colours}
            colours[node] = next(c for c in range(len(neighbours)) if c not in used)
        return colours

    def topological_order(self) -> list[str]:
        if not self.directed:
            raise GraphError("topo requires a directed graph")
        indegree = dict.fromkeys(self.adj, 0)
        for _, v, _ in self.edges():
            indegree[v] += 1
        ready = [u for u, d in indegree.items() if d == 0]
        heapq.heapify(ready)
        order = []
        while ready:
            u = heapq.heappop(ready)
            order.append(u)
            for v in self.adj[u]:
                indegree[v] -= 1
                if indegree[v] == 0:
                    heapq.heappush(ready, v)
        if len(order) != len(self.adj):
            stuck = ", ".join(sorted(u for u, d in indegree.items() if d > 0))
            raise GraphError(f"cycle involves or blocks: {stuck}")
        return order


@command("edge", 2, 3)
def cmd_edge(graph: Graph, u: str, v: str, weight: str = "1") -> None:
    try:
        value = int(weight)
    except ValueError:
        raise GraphError(f"bad weight {weight!r}") from None
    graph.add_edge(u, v, value)


@command("node", 1, 100)
def cmd_node(graph: Graph, *names: str) -> None:
    for name in names:
        graph.add_node(name)


@command("path", 2)
def cmd_path(graph: Graph, src: str, dst: str) -> None:
    match graph.shortest_path(src, dst):
        case None:
            print(f"path {src} -> {dst}: unreachable")
        case (cost, route):
            print(f"path {src} -> {dst}: cost {cost} via {' '.join(route)}")


@command("flow", 2)
def cmd_flow(graph: Graph, src: str, dst: str) -> None:
    value, cut = graph.max_flow(src, dst)
    edges = ", ".join(f"{u}-{v}" for u, v in cut) or "none"
    print(f"flow {src} -> {dst}: {value}; min cut: {edges}")


@command("components")
def cmd_components(graph: Graph) -> None:
    kind = "strong" if graph.directed else "connected"
    parts = graph.components()
    print(f"{len(parts)} {kind} component(s)")
    for number, part in enumerate(parts, 1):
        print(f"  [{number}] {' '.join(part)}")


@command("colour")
def cmd_colour(graph: Graph) -> None:
    colours = graph.colouring()
    classes = defaultdict(list)
    for node, colour in sorted(colours.items()):
        classes[colour].append(node)
    print(f"colouring uses {len(classes)} colour(s)")
    for colour in sorted(classes):
        print(f"  {chr(ord('A') + colour % 26)}: {', '.join(classes[colour])}")


@command("topo")
def cmd_topo(graph: Graph) -> None:
    print("topological order:", " < ".join(graph.topological_order()))


@command("info")
def cmd_info(graph: Graph) -> None:
    edges = list(graph.edges())
    kind = "directed" if graph.directed else "undirected"
    print(f"{graph.name}: {kind}, {len(graph.adj)} nodes, {len(edges)} edges, "
          f"total weight {sum(w for *_, w in edges)}")


def main() -> None:
    graph: Graph | None = None
    errors = 0
    for number, raw in enumerate(sys.stdin, 1):
        words = raw.split("#", 1)[0].split()
        if not words:
            continue
        name, *args = words
        try:
            if name == "graph":
                if len(args) != 2 or args[1] not in ("directed", "undirected"):
                    raise GraphError("usage: graph NAME directed|undirected")
                graph = Graph(args[0], args[1] == "directed")
                print(f"== {graph.name} ==")
                continue
            if name not in COMMANDS:
                raise GraphError(f"unknown command {name!r}")
            handler, low, high = COMMANDS[name]
            if not low <= len(args) <= high:
                raise GraphError(f"wrong number of arguments for {name}")
            if graph is None:
                raise GraphError("no graph declared yet")
            handler(graph, *args)
        except GraphError as exc:
            errors += 1
            print(f"line {number}: error: {exc}")
        except RecursionError:
            errors += 1
            print(f"line {number}: error: graph too deep for {name}")
    print(f"done, {errors} error(s)")


if __name__ == "__main__":
    main()
