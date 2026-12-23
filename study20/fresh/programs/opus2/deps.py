"""Print an install order for the package dependencies on stdin."""

import heapq
import sys


def read_dependencies(lines):
    dependencies = {}
    for line in lines:
        if not line.strip():
            continue
        package, _, rest = line.partition(":")
        names = rest.split()
        dependencies.setdefault(package.strip(), set()).update(names)
        for name in names:
            dependencies.setdefault(name, set())
    return dependencies


def install_order(dependencies):
    """Return the installable packages in order; those stuck on a cycle are left out."""
    dependents = {package: [] for package in dependencies}
    for package, needed in dependencies.items():
        for name in needed:
            dependents[name].append(package)
    missing = {package: len(needed) for package, needed in dependencies.items()}
    available = [package for package, count in missing.items() if count == 0]
    heapq.heapify(available)
    order = []
    while available:
        package = heapq.heappop(available)
        order.append(package)
        for dependent in dependents[package]:
            missing[dependent] -= 1
            if missing[dependent] == 0:
                heapq.heappush(available, dependent)
    return order


def find_cycle(dependencies, stuck):
    """Return a cycle, each package followed by one it depends on.

    Every stuck package has a stuck dependency, so following those must
    eventually revisit a package.
    """
    position = {}
    package = min(stuck)
    while package not in position:
        position[package] = len(position)
        package = min(dependencies[package] & stuck)
    return list(position)[position[package]:]


def main():
    dependencies = read_dependencies(sys.stdin)
    order = install_order(dependencies)
    stuck = dependencies.keys() - set(order)
    if stuck:
        print("cycle", *find_cycle(dependencies, stuck))
    else:
        for package in order:
            print(package)


if __name__ == "__main__":
    main()
