"""Strongly connected components, without recursion."""


def components(edges):
    """The components of {node: [successors]}, successors' ones first."""
    index, low, stack, on_stack, result = {}, {}, [], set(), []
    for root in edges:
        if root in index:
            continue
        work = []

        def open_node(node):
            index[node] = low[node] = len(index)
            stack.append(node)
            on_stack.add(node)
            work.append((node, iter(edges[node])))

        open_node(root)
        while work:
            node, successors = work[-1]
            for other in successors:
                if other not in index:
                    open_node(other)
                    break
                if other in on_stack:
                    low[node] = min(low[node], index[other])
            else:
                work.pop()
                if work:
                    parent = work[-1][0]
                    low[parent] = min(low[parent], low[node])
                if low[node] == index[node]:
                    component = []
                    while not component or component[-1] is not node:
                        component.append(stack.pop())
                        on_stack.discard(component[-1])
                    result.append(component)
    return result
