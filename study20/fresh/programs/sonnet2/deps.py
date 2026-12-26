#!/usr/bin/env python3
"""Print an install order for the "PACKAGE: DEP ..." lines on stdin."""
import heapq
import sys


def parse(text):
    graph = {}
    for line in text.splitlines():
        package, _, rest = line.partition(":")
        deps = rest.split()
        graph.setdefault(package.strip(), set()).update(deps)
        for dep in deps:
            graph.setdefault(dep, set())
    return graph


def install_order(graph):
    """Return the order; packages in or behind a cycle are left out."""
    waiting = {package: len(deps) for package, deps in graph.items()}
    dependents = {package: [] for package in graph}
    for package, deps in graph.items():
        for dep in deps:
            dependents[dep].append(package)
    available = [package for package, count in waiting.items() if not count]
    heapq.heapify(available)
    order = []
    while available:
        package = heapq.heappop(available)
        order.append(package)
        for dependent in dependents[package]:
            waiting[dependent] -= 1
            if not waiting[dependent]:
                heapq.heappush(available, dependent)
    return order


def find_cycle(graph, blocked):
    """Return one cycle among blocked packages, each depending on the next.

    Every blocked package has a blocked dependency, so following them must
    eventually revisit a package.
    """
    package = min(blocked)
    seen = {}
    while package not in seen:
        seen[package] = len(seen)
        package = min(graph[package] & blocked)
    return list(seen)[seen[package] :]


def main():
    graph = parse(sys.stdin.read())
    order = install_order(graph)
    blocked = graph.keys() - set(order)
    if blocked:
        order = ["cycle", *find_cycle(graph, blocked)]
    for item in order:
        print(item)


if __name__ == "__main__":
    main()
