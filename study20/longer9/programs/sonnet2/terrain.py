"""Answer questions about water, walkers and views on a map of heights.

Reads `map ... end` blocks and single-line commands from standard input.
"""

import heapq
import math
import re
import sys
from itertools import groupby

MAX_SIZE = 200
MAX_HEIGHT = 999
NUMBER_PATTERN = re.compile(r"[0-9]+")
# North, east, south, west: the order in which neighbours are looked at.
DIRECTIONS = (("N", -1, 0), ("E", 0, 1), ("S", 1, 0), ("W", 0, -1))


class CommandError(Exception):
    """A command failed; the message is printed after the line number."""


def number_in(word, low, high):
    """The value of word if it is a number in range, else None."""
    if NUMBER_PATTERN.fullmatch(word) and low <= int(word) <= high:
        return int(word)
    return None


class Terrain:
    """A grid of heights. Cells are indices in reading order."""

    def __init__(self, rows):
        self.row_count = len(rows)
        self.column_count = len(rows[0])
        self.heights = [h for row in rows for h in row]
        self.neighbours = [self._neighbours(i)
                           for i in range(len(self.heights))]
        self.history = []  # one list of (cell, old height) per change
        self._water = None

    def _neighbours(self, cell):
        row, column = divmod(cell, self.column_count)
        return [
            (row + dr) * self.column_count + column + dc
            for _, dr, dc in DIRECTIONS
            if 0 <= row + dr < self.row_count
            and 0 <= column + dc < self.column_count
        ]

    def is_edge(self, cell):
        row, column = divmod(cell, self.column_count)
        return (row in (0, self.row_count - 1)
                or column in (0, self.column_count - 1))

    def cell(self, row, column):
        """The index of the cell at 1-based row and column."""
        if row > self.row_count or column > self.column_count:
            raise CommandError(f"{row},{column} is outside the map")
        return (row - 1) * self.column_count + column - 1

    def label(self, cell):
        row, column = divmod(cell, self.column_count)
        return f"{row + 1},{column + 1}"

    def rows(self, values):
        width = self.column_count
        return [values[i:i + width] for i in range(0, len(values), width)]

    # --- changing the map ---------------------------------------------------

    def change(self, first, second, new_height):
        """Apply new_height to all cells of the rectangle."""
        width = self.column_count
        top, bottom = sorted((first // width, second // width))
        left, right = sorted((first % width, second % width))
        changes = [(r * width + c, new_height(self.heights[r * width + c]))
                   for r in range(top, bottom + 1)
                   for c in range(left, right + 1)]
        if not all(0 <= h <= MAX_HEIGHT for _, h in changes):
            raise CommandError("height out of range")
        self.history.append([(cell, self.heights[cell])
                             for cell, _ in changes])
        self._assign(changes)

    def undo(self):
        if not self.history:
            raise CommandError("nothing to undo")
        self._assign(self.history.pop())

    def _assign(self, changes):
        for cell, height in changes:
            self.heights[cell] = height
        self._water = None

    def show(self):
        return [" ".join(map(str, row)) for row in self.rows(self.heights)]

    # --- water --------------------------------------------------------------

    def water(self):
        """(level, parent, flow) of every cell, computed once per map."""
        if self._water is None:
            self._water = self._compute_water()
        return self._water

    def _compute_water(self):
        size = len(self.heights)
        level = [None] * size
        parent = [None] * size
        waiting = []
        for cell in range(size):
            if self.is_edge(cell):
                level[cell] = self.heights[cell]
                waiting.append((level[cell], cell))
        heapq.heapify(waiting)
        order = []
        while waiting:
            current_level, cell = heapq.heappop(waiting)
            order.append(cell)
            for other in self.neighbours[cell]:
                if level[other] is None:
                    parent[other] = cell
                    level[other] = max(self.heights[other], current_level)
                    heapq.heappush(waiting, (level[other], other))
        flow = [1] * size
        for cell in reversed(order):  # children come after their parents
            if parent[cell] is not None:
                flow[parent[cell]] += flow[cell]
        return level, parent, flow

    def component(self, start, belongs, seen):
        """Cells connected to start through cells satisfying `belongs`."""
        seen.add(start)
        cells = [start]
        for cell in cells:  # the list grows while we walk over it
            for other in self.neighbours[cell]:
                if other not in seen and belongs(other):
                    seen.add(other)
                    cells.append(other)
        return cells

    def lakes(self):
        level = self.water()[0]
        heights = self.heights

        def under_water(cell):
            return level[cell] > heights[cell]

        lines, seen = [], set()
        for cell in range(len(heights)):
            if cell in seen or not under_water(cell):
                continue
            cells = self.component(cell, under_water, seen)
            depths = [level[c] - heights[c] for c in cells]
            lines.append(
                f"lake {len(lines) + 1} at {self.label(cell)}: "
                f"{len(cells)} cells, level {level[cell]}, "
                f"volume {sum(depths)}, deepest {max(depths)}")
        return lines or ["no lakes"]

    def rivers(self, threshold):
        level, _, flow = self.water()
        symbols = [
            "~" if level[c] > h else "+" if flow[c] >= threshold else "."
            for c, h in enumerate(self.heights)
        ]
        outlet = max((c for c in range(len(flow)) if self.is_edge(c)),
                     key=flow.__getitem__)  # max keeps the first of equals
        return ["".join(row) for row in self.rows(symbols)] + [
            f"greatest outflow at {self.label(outlet)}: {flow[outlet]}"]

    def drain(self, cell):
        _, parent, flow = self.water()
        path, current = [], cell
        while current is not None:
            path.append(self.label(current))
            current = parent[current]
        return [f"flow {flow[cell]}: {' > '.join(path)} > out"]

    def flood(self, limit, cell):
        if self.heights[cell] >= limit:
            raise CommandError(f"{self.label(cell)} is not below {limit}")
        cells = self.component(cell, lambda c: self.heights[c] < limit, set())
        volume = sum(limit - self.heights[c] for c in cells)
        ending = ("reaches the edge" if any(map(self.is_edge, cells))
                  else "stays inside")
        return [f"flood: {len(cells)} cells, volume {volume}, {ending}"]

    # --- peaks --------------------------------------------------------------

    def find_peaks(self):
        """All peaks as (prominence, height, first cell, size).

        Cells are added from the highest level down and joined into regions.
        A peak gets its prominence when its region first meets a higher one.
        """
        heights = self.heights
        root = [None] * len(heights)  # union-find; None means not yet added
        top = list(heights)  # highest cell of the region with this root
        open_peaks = {}  # root -> peaks still without a higher neighbour
        result = []

        def find(cell):
            while root[cell] != cell:
                root[cell] = root[root[cell]]
                cell = root[cell]
            return cell

        def join(a, b, level):
            a, b = find(a), find(b)
            if a == b:
                return
            if top[a] < top[b]:
                a, b = b, a
            lower_peaks = open_peaks.pop(b, [])
            if top[b] < top[a]:
                result.extend((height - level, height, first, size)
                              for height, first, size in lower_peaks)
            elif lower_peaks:
                open_peaks.setdefault(a, []).extend(lower_peaks)
            root[b] = a

        descending = sorted(range(len(heights)), key=lambda c: -heights[c])
        for level, group in groupby(descending, key=heights.__getitem__):
            added = list(group)
            for cell in added:
                root[cell] = cell
                for other in self.neighbours[cell]:
                    if root[other] is not None:
                        join(cell, other, level)
            new_peaks = {}
            for cell in added:
                region = find(cell)
                if top[region] == level:
                    new_peaks.setdefault(region, []).append(cell)
            for region, cells in new_peaks.items():
                open_peaks.setdefault(region, []).append(
                    (level, min(cells), len(cells)))
        for peaks in open_peaks.values():
            result.extend((height, height, first, size)
                          for height, first, size in peaks)
        return result

    def peaks(self, minimum):
        chosen = sorted((p for p in self.find_peaks() if p[0] >= minimum),
                        key=lambda p: (-p[0], -p[1], p[2]))
        return [f"peak at {self.label(first)}: height {height}, "
                f"prominence {prominence}, {size} cells"
                for prominence, height, first, size in chosen] or ["no peaks"]

    # --- walking and looking ------------------------------------------------

    def step_cost(self, source, target, climb):
        """Cost of one step, or None if it is too steep."""
        rise = self.heights[target] - self.heights[source]
        return None if abs(rise) > climb else 1 + max(rise, 0)

    def costs_to(self, goal, climb):
        """Cheapest cost from each cell to the goal (Dijkstra backwards)."""
        costs = {goal: 0}
        queue = [(0, goal)]
        while queue:
            cost, cell = heapq.heappop(queue)
            if cost > costs[cell]:
                continue
            for other in self.neighbours[cell]:
                step = self.step_cost(other, cell, climb)
                if (step is not None
                        and cost + step < costs.get(other, math.inf)):
                    costs[other] = cost + step
                    heapq.heappush(queue, (cost + step, other))
        return costs

    def walk(self, climb, start, goal):
        costs = self.costs_to(goal, climb)
        if start not in costs:
            return ["no way"]
        letters, up, down, cell = [], 0, 0, start
        while cell != goal:
            # The first direction on a cheapest way gives the wanted order.
            row, column = divmod(cell, self.column_count)
            for letter, dr, dc in DIRECTIONS:
                r, c = row + dr, column + dc
                if not (0 <= r < self.row_count
                        and 0 <= c < self.column_count):
                    continue
                other = r * self.column_count + c
                step = self.step_cost(cell, other, climb)
                if (step is not None and other in costs
                        and step + costs[other] == costs[cell]):
                    break
            rise = self.heights[other] - self.heights[cell]
            up += max(rise, 0)
            down += max(-rise, 0)
            letters.append(letter)
            cell = other
        line = (f"cost {costs[start]}, {len(letters)} steps, "
                f"up {up}, down {down}")
        if letters:
            runs = []
            for letter, group in groupby(letters):
                length = len(list(group))
                runs.append(letter + (str(length) if length > 1 else ""))
            line += ": " + " ".join(runs)
        return [line]

    def view(self, eye_height, cell):
        eyes = self.heights[cell] + eye_height
        row, column = divmod(cell, self.column_count)
        counts = []
        for _, dr, dc in DIRECTIONS:
            count, distance, best = 0, 1, None
            r, c = row + dr, column + dc
            while 0 <= r < self.row_count and 0 <= c < self.column_count:
                rise = self.heights[r * self.column_count + c] - eyes
                # Compare the slopes rise/distance without fractions.
                if best is None or rise * best[1] > best[0] * distance:
                    count += 1
                    best = (rise, distance)
                r, c, distance = r + dr, c + dc, distance + 1
            counts.append(count)
        north, east, south, west = counts
        return [f"sees {sum(counts)} cells: north {north}, east {east}, "
                f"south {south}, west {west}"]


# --- Commands ---------------------------------------------------------------

COORDINATE = (1, MAX_SIZE)
HEIGHT = (0, MAX_HEIGHT)
AMOUNT = (1, MAX_HEIGHT)
CELL = (COORDINATE, COORDINATE)

# command -> (ranges of the numbers before the cells, number of cells)
SIGNATURES = {
    "raise": ((AMOUNT,), 2),
    "lower": ((AMOUNT,), 2),
    "level": ((HEIGHT,), 2),
    "undo": ((), 0),
    "show": ((), 0),
    "lakes": ((), 0),
    "rivers": (((1, 40000),), 0),
    "drain": ((), 1),
    "flood": ((HEIGHT,), 1),
    "peaks": ((AMOUNT,), 0),
    "walk": ((HEIGHT,), 2),
    "view": ((HEIGHT,), 1),
}


def execute(terrain, words):
    """Check and run one command; return the lines it prints."""
    command, *fields = words
    if command not in SIGNATURES:
        raise CommandError(f"unknown command {command}")
    leading, cell_count = SIGNATURES[command]
    ranges = list(leading) + list(CELL) * cell_count
    if len(fields) != len(ranges):
        raise CommandError("wrong number of fields")
    values = []
    for field, (low, high) in zip(fields, ranges):
        value = number_in(field, low, high)
        if value is None:
            raise CommandError(f"bad field {field}")
        values.append(value)
    if terrain is None:
        raise CommandError("no map")
    pairs = values[len(leading):]
    cells = [terrain.cell(r, c) for r, c in zip(pairs[::2], pairs[1::2])]
    args = values[:len(leading)]

    if command in ("raise", "lower", "level"):
        amount = args[0]
        new_height = {"raise": lambda h: h + amount,
                      "lower": lambda h: h - amount,
                      "level": lambda h: amount}[command]
        terrain.change(*cells, new_height)
        return []
    if command == "undo":
        terrain.undo()
        return []
    return getattr(terrain, command)(*args, *cells)


def read_map(header, rows, terminated):
    """Build a Terrain from the lines of a map block."""
    if len(header) != 1:
        raise CommandError("wrong number of fields")
    if not terminated:
        raise CommandError("missing end")
    grid = [[number_in(word, *HEIGHT) for word in row] for row in rows]
    if not (1 <= len(grid) <= MAX_SIZE
            and 1 <= len(grid[0]) <= MAX_SIZE
            and all(len(row) == len(grid[0]) for row in grid)
            and all(h is not None for row in grid for h in row)):
        raise CommandError("bad map")
    return Terrain(grid)


def relevant_lines(text):
    """Yield (number, words) for lines that are neither blank nor comments."""
    for number, line in enumerate(text.split("\n"), start=1):
        words = line.split()
        if words and not words[0].startswith("#"):
            yield number, words


def main():
    sys.set_int_max_str_digits(0)
    terrain = None
    lines = relevant_lines(sys.stdin.read())
    for number, words in lines:
        try:
            if words[0] == "map":
                rows, terminated = [], False
                for _, row in lines:
                    if row == ["end"]:
                        terminated = True
                        break
                    rows.append(row)
                terrain = read_map(words, rows, terminated)
            else:
                for output in execute(terrain, words):
                    print(output)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
