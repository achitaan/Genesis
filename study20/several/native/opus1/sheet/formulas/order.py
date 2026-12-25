"""The order in which cells can be worked out, and the cells on circles."""

from cells.positions import Position


class Visit:
    """A cell whose references are being followed."""

    def __init__(self, cell: Position) -> None:
        self.cell = cell
        self.next = 0


class CalculationOrder:
    """Finds the strongly connected groups of cells (Tarjan's algorithm).

    A group of several cells, or a cell that refers to itself, is a circle.
    The groups are found in an order in which every cell comes after those
    to which it refers. Chains of references can be long, so the visits are
    kept in a list instead of calling a function for each.
    """

    def __init__(self, references: dict[Position, list[Position]]) -> None:
        self.references = references
        self.order: list[Position] = []
        self.on_circle: set[Position] = set()
        self.numbers: dict[Position, int] = {}
        self.lowest: dict[Position, int] = {}
        self.open_cells: list[Position] = []
        self.is_open: set[Position] = set()
        for cell in references.keys():
            if cell not in self.numbers:
                self._visit(cell)

    def _enter(self, cell: Position) -> Visit:
        self.numbers[cell] = len(self.numbers)
        self.lowest[cell] = self.numbers[cell]
        self.open_cells.append(cell)
        self.is_open.add(cell)
        return Visit(cell)

    def _visit(self, start: Position) -> None:
        visits = [self._enter(start)]
        while visits:
            visit = visits[-1]
            cell = visit.cell
            targets = self.references[cell]
            if visit.next < len(targets):
                target = targets[visit.next]
                visit.next += 1
                if target not in self.numbers:
                    visits.append(self._enter(target))
                elif target in self.is_open:
                    self.lowest[cell] = min(self.lowest[cell], self.numbers[target])
                continue
            visits.pop()
            if visits:
                caller = visits[-1].cell
                self.lowest[caller] = min(self.lowest[caller], self.lowest[cell])
            if self.lowest[cell] == self.numbers[cell]:
                self._close_group(cell)

    def _close_group(self, first: Position) -> None:
        group: list[Position] = []
        while first in self.is_open:
            cell = self.open_cells.pop()
            self.is_open.remove(cell)
            group.append(cell)
        self.order.extend(group)
        if len(group) > 1 or first in self.references[first]:
            for cell in group:
                self.on_circle.add(cell)
