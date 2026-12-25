"""Orders the formula cells and finds those that use themselves."""


class Ordering:
    """`order` lists every cell after those it uses, circles apart."""

    def __init__(self):
        self.order: list[int] = []
        self.circular: set[int] = set()


class Search:
    """Tarjan's search for strongly connected parts, without recursion."""

    def __init__(self, uses: dict[int, list[int]]):
        self.uses = uses
        self.number: dict[int, int] = {}
        self.low: dict[int, int] = {}
        self.stack: list[int] = []
        self.stacked: set[int] = set()
        self.result = Ordering()

    def enter(self, key: int) -> None:
        count = len(self.number)
        self.number[key] = count
        self.low[key] = count
        self.stack.append(key)
        self.stacked.add(key)

    def close_part(self, root: int) -> None:
        part: list[int] = []
        while True:
            key = self.stack.pop()
            self.stacked.remove(key)
            part.append(key)
            if key == root:
                break
        if len(part) > 1 or root in self.uses[root]:
            for key in part:
                self.result.circular.add(key)
        for key in part:
            self.result.order.append(key)

    def walk(self, start: int) -> None:
        path: list[int] = [start]
        next_index: list[int] = [0]
        self.enter(start)
        while len(path) > 0:
            key = path[-1]
            targets = self.uses[key]
            index = next_index[-1]
            if index < len(targets):
                next_index[-1] = index + 1
                target = targets[index]
                if target not in self.number:
                    self.enter(target)
                    path.append(target)
                    next_index.append(0)
                elif target in self.stacked:
                    self.low[key] = min(self.low[key], self.number[target])
                continue
            path.pop()
            next_index.pop()
            if self.low[key] == self.number[key]:
                self.close_part(key)
            if len(path) > 0:
                parent = path[-1]
                self.low[parent] = min(self.low[parent], self.low[key])


def order_cells(uses: dict[int, list[int]]) -> Ordering:
    """uses maps each formula cell to the formula cells it refers to."""
    search = Search(uses)
    for key in uses:
        if key not in search.number:
            search.walk(key)
    return search.result
