"""An order of evaluation for cells that refer to one another.

This is Tarjan's search for strongly connected parts, without recursion, as
chains of references can be long.
"""


class Search:
    def __init__(self, graph):
        self.graph = graph
        self.number = {}
        self.low = {}
        self.stack = []
        self.stacked = set()
        self.order = []
        self.circular = set()

    def enter(self, cell):
        self.number[cell] = len(self.number)
        self.low[cell] = self.number[cell]
        self.stack.append(cell)
        self.stacked.add(cell)

    def close(self, cell):
        """Take the part that ends at `cell` off the stack."""
        part = []
        while True:
            member = self.stack.pop()
            self.stacked.discard(member)
            part.append(member)
            if member == cell:
                break
        if len(part) > 1 or cell in self.graph[cell]:
            for member in part:
                self.circular.add(member)
        self.order.extend(part)

    def visit(self, start):
        self.enter(start)
        path = [start]
        progress = [0]
        while len(path) > 0:
            cell = path[-1]
            index = progress[-1]
            targets = self.graph[cell]
            if index < len(targets):
                progress[-1] = index + 1
                target = targets[index]
                if target not in self.number:
                    self.enter(target)
                    path.append(target)
                    progress.append(0)
                elif target in self.stacked:
                    self.low[cell] = min(self.low[cell], self.number[target])
                continue
            path.pop()
            progress.pop()
            if len(path) > 0:
                self.low[path[-1]] = min(self.low[path[-1]], self.low[cell])
            if self.low[cell] == self.number[cell]:
                self.close(cell)


def search(graph):
    """Visit every cell of `graph`, a dict from cell to the cells it refers to.

    In the order of the result each cell comes after those it refers to, unless
    they are on a circle.
    """
    result = Search(graph)
    for cell in graph:
        if cell not in result.number:
            result.visit(cell)
    return result
