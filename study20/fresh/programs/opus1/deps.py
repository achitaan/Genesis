"""Print an install order for the package dependencies on stdin."""

import heapq
import sys


def read_dependencies(lines):
    dependencies = {}
    for line in lines:
        if not line.strip():
            continue
        package, _, rest = line.partition(":")
        needed = rest.split()
        dependencies.setdefault(package.strip(), set()).update(needed)
        for name in needed:
            dependencies.setdefault(name, set())
    return dependencies


def install_order(dependencies):
    """Return the installable packages in order; those on or behind a cycle
    are left out."""
    dependents = {package: [] for package in dependencies}
    for package, needed in dependencies.items():
        for name in needed:
            dependents[name].append(package)
    unmet = {package: len(needed) for package, needed in dependencies.items()}
    available = [package for package, count in unmet.items() if count == 0]
    heapq.heapify(available)
    order = []
    while available:
        package = heapq.heappop(available)
        order.append(package)
        for dependent in dependents[package]:
            unmet[dependent] -= 1
            if unmet[dependent] == 0:
                heapq.heappush(available, dependent)
    return order


def find_cycle(dependencies, blocked):
    """Return a cycle, each package depending on the next.

    Every blocked package has a blocked dependency, so following those
    must eventually revisit a package.
    """
    position = {}
    package = min(blocked)
    while package not in position:
        position[package] = len(position)
        package = min(dependencies[package] & blocked)
    return list(position)[position[package] :]


def main():
    dependencies = read_dependencies(sys.stdin)
    order = install_order(dependencies)
    blocked = dependencies.keys() - set(order)
    if blocked:
        print("cycle", *find_cycle(dependencies, blocked))
    else:
        for package in order:
            print(package)


if __name__ == "__main__":
    main()
