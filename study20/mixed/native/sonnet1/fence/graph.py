"""Names that refer to other names."""


def reachable(starts: list[str], edges: dict[str, list[str]]) -> set[str]:
    found: set[str] = set()
    waiting = list(starts)
    while len(waiting) > 0:
        node = waiting.pop()
        if node not in found:
            found.add(node)
            waiting.extend(edges[node])
    return found


def dependency_order(edges: dict[str, list[str]]) -> list[str]:
    """Every node after those it refers to; there must be no circle."""
    order: list[str] = []
    done: set[str] = set()
    for first in edges:
        waiting = [first]
        while len(waiting) > 0:
            node = waiting[-1]
            if node in done:
                waiting.pop()
                continue
            missing = [other for other in edges[node] if other not in done]
            if len(missing) > 0:
                waiting.extend(missing)
            else:
                waiting.pop()
                done.add(node)
                order.append(node)
    return order
