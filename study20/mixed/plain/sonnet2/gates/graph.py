"""Ordering of dependency graphs without recursion."""


class Cycle(Exception):
    pass


def topological_order(edges):
    """All nodes of {node: [nodes it depends on]}, dependencies first."""
    order = []
    state = {}   # node -> False while open, True when done
    for root in edges:
        if root in state:
            continue
        state[root] = False
        stack = [(root, iter(edges[root]))]
        while stack:
            node, waiting = stack[-1]
            for other in waiting:
                if other not in state:
                    state[other] = False
                    stack.append((other, iter(edges.get(other, ()))))
                    break
                if not state[other]:
                    raise Cycle
            else:
                state[node] = True
                order.append(node)
                stack.pop()
    return order
