"""Strongly connected components, without recursion (Tarjan)."""


def components(edges):
    """The components of {node: set of nodes}, those used before the users."""
    index, low = {}, {}
    stack, on_stack = [], set()
    for root in edges:
        if root in index:
            continue
        work = [(root, None)]
        while work:
            node, pending = work.pop()
            if pending is None:
                index[node] = low[node] = len(index)
                stack.append(node)
                on_stack.add(node)
                pending = iter(edges[node])
            for other in pending:
                if other not in index:
                    work.append((node, pending))
                    work.append((other, None))
                    break
                if other in on_stack:
                    low[node] = min(low[node], index[other])
            else:
                if work:
                    parent = work[-1][0]
                    low[parent] = min(low[parent], low[node])
                if low[node] == index[node]:
                    group = []
                    while not group or group[-1] != node:
                        group.append(stack.pop())
                        on_stack.remove(group[-1])
                    yield group
