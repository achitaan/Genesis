#!/usr/bin/env python3
"""Print an install order for packages, or one dependency cycle."""
import heapq
import sys


def parse(text):
    graph = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        name, _, rest = line.partition(":")
        deps = rest.split()
        graph.setdefault(name.strip(), set()).update(deps)
        for dep in deps:
            graph.setdefault(dep, set())
    return graph


def install_order(graph):
    """Return the order; packages on or behind a cycle are left out."""
    remaining = {name: len(deps) for name, deps in graph.items()}
    dependents = {name: [] for name in graph}
    for name, deps in graph.items():
        for dep in deps:
            dependents[dep].append(name)
    ready = [name for name, count in remaining.items() if count == 0]
    heapq.heapify(ready)
    order = []
    while ready:
        name = heapq.heappop(ready)
        order.append(name)
        for other in dependents[name]:
            remaining[other] -= 1
            if remaining[other] == 0:
                heapq.heappush(ready, other)
    return order


def find_cycle(graph, blocked):
    """Follow unresolved dependencies until a package repeats.

    Each package in the result depends on the next, and the last on the first.
    """
    name = min(blocked)
    seen = {}
    path = []
    while name not in seen:
        seen[name] = len(path)
        path.append(name)
        name = min(dep for dep in graph[name] if dep in blocked)
    return path[seen[name]:]


def main():
    graph = parse(sys.stdin.read())
    order = install_order(graph)
    if len(order) < len(graph):
        print("cycle")
        order = find_cycle(graph, set(graph) - set(order))
    for name in order:
        print(name)


if __name__ == "__main__":
    main()
