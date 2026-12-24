#!/usr/bin/env python3
"""Questions about water, walkers and views on a map of heights.

Cells are handled as indexes into a flat list (row * width + column), so that
increasing index order is the reading order.
"""

import heapq
import sys
from functools import cached_property
from itertools import groupby


class CommandError(Exception):
    """An error message to be printed for an input line."""


MAX_SIDE = 200
MAX_HEIGHT = 999
DIRECTIONS = (("N", -1, 0), ("E", 0, 1), ("S", 1, 0), ("W", 0, -1))


class Grid:
    """The heights of a map and the geometry of its cells."""

    def __init__(self, rows):
        self.height = len(rows)
        self.width = len(rows[0])
        self.cells = [h for row in rows for h in row]
        self.neighbours = [
            [(r + dr) * self.width + c + dc
             for _, dr, dc in DIRECTIONS
             if 0 <= r + dr < self.height and 0 <= c + dc < self.width]
            for r in range(self.height) for c in range(self.width)
        ]

    def __len__(self):
        return len(self.cells)

    def index(self, row, column):
        """The index of a cell given with coordinates counted from 1."""
        if row > self.height or column > self.width:
            raise CommandError(f"{row},{column} is outside the map")
        return (row - 1) * self.width + column - 1

    def name(self, cell):
        row, column = divmod(cell, self.width)
        return f"{row + 1},{column + 1}"

    def is_edge(self, cell):
        return len(self.neighbours[cell]) < 4

    def group(self, start, accepts, seen):
        """The connected cells around start for which accepts(cell) holds."""
        seen.add(start)
        cells = [start]
        for cell in cells:      # the list grows while being walked
            for other in self.neighbours[cell]:
                if other not in seen and accepts(other):
                    seen.add(other)
                    cells.append(other)
        return cells


class Water:
    """Water levels, drainage and flow under endless rain."""

    def __init__(self, grid):
        size = len(grid)
        self.level = [None] * size
        self.target = [None] * size     # None: drains out of the map
        waiting = []
        for cell in range(size):
            if grid.is_edge(cell):
                self.level[cell] = grid.cells[cell]
                waiting.append((grid.cells[cell], cell))
        heapq.heapify(waiting)
        order = []
        while waiting:
            level, cell = heapq.heappop(waiting)
            order.append(cell)
            for other in grid.neighbours[cell]:
                if self.level[other] is None:
                    self.level[other] = max(grid.cells[other], level)
                    self.target[other] = cell
                    heapq.heappush(waiting, (self.level[other], other))
        self.flow = [1] * size
        for cell in reversed(order):
            if self.target[cell] is not None:
                self.flow[self.target[cell]] += self.flow[cell]


def find_peaks(grid):
    """All peaks as (prominence, height, first cell, number of cells)."""
    heights = grid.cells
    peaks_at = {}       # height -> [(first cell, size)]
    seen = set()
    for cell, height in enumerate(heights):
        if cell in seen:
            continue
        flat = grid.group(cell, lambda c: heights[c] == height, seen)
        if all(heights[n] <= height for c in flat for n in grid.neighbours[c]):
            peaks_at.setdefault(height, []).append((cell, len(flat)))

    # Lower the "sea level" step by step and join the islands that appear.
    # An island keeps its highest peaks that have not yet reached higher land.
    parent = [None] * len(grid)
    top = {}            # island root -> greatest height
    pending = {}        # island root -> [(height, first cell, size)]
    result = []

    def root(cell):
        while parent[cell] != cell:
            parent[cell] = parent[parent[cell]]
            cell = parent[cell]
        return cell

    by_height = sorted(range(len(grid)), key=lambda c: -heights[c])
    for level, cells in groupby(by_height, key=lambda c: heights[c]):
        for cell in cells:
            parent[cell] = cell
            top[cell] = level
            pending[cell] = []
            for other in grid.neighbours[cell]:
                if parent[other] is None:
                    continue
                low, high = root(cell), root(other)
                if low == high:
                    continue
                if top[low] > top[high]:
                    low, high = high, low
                if top[low] < top[high]:
                    result.extend((h - level, h, first, size)
                                  for h, first, size in pending[low])
                    pending[low] = []
                pending[high].extend(pending.pop(low))
                parent[low] = high
        for first, size in peaks_at.get(level, []):
            pending[root(first)].append((level, first, size))

    for waiting in pending.values():
        result.extend((h, h, first, size) for h, first, size in waiting)
    return result


def walk_costs(grid, climb, goal):
    """The cheapest cost from every cell to goal (None if there is no way)."""
    heights = grid.cells
    cost = [None] * len(grid)
    queue = [(0, goal)]
    while queue:
        total, cell = heapq.heappop(queue)
        if cost[cell] is not None:
            continue
        cost[cell] = total
        for other in grid.neighbours[cell]:
            rise = heights[cell] - heights[other]   # going other -> cell
            if cost[other] is None and abs(rise) <= climb:
                heapq.heappush(queue, (total + 1 + max(0, rise), other))
    return cost


class Terrain:
    """The current map, its undo history and all commands."""

    # command -> allowed range of every field
    HEIGHT = (0, MAX_HEIGHT)
    COORDINATE = (1, MAX_SIDE)
    CELL = (COORDINATE, COORDINATE)
    CHANGE = ((1, MAX_HEIGHT), *CELL, *CELL)
    FIELDS = {
        "raise": CHANGE,
        "lower": CHANGE,
        "level": (HEIGHT, *CELL, *CELL),
        "undo": (),
        "show": (),
        "lakes": (),
        "rivers": ((1, MAX_SIDE * MAX_SIDE),),
        "drain": CELL,
        "flood": (HEIGHT, *CELL),
        "peaks": ((1, MAX_HEIGHT),),
        "walk": (HEIGHT, *CELL, *CELL),
        "view": (HEIGHT, *CELL),
    }
    # how many cells (row, column pairs) end each command
    CELL_COUNT = {"raise": 2, "lower": 2, "level": 2, "walk": 2,
                  "drain": 1, "flood": 1, "view": 1}

    def __init__(self):
        self.grid = None
        self.history = []

    def load(self, rows):
        """Replace the map by the rows (lists of words) of a block."""
        def is_height(word):
            return word.isdigit() and int(word) <= MAX_HEIGHT

        valid = (
            1 <= len(rows) <= MAX_SIDE
            and 1 <= len(rows[0]) <= MAX_SIDE
            and all(len(row) == len(rows[0]) for row in rows)
            and all(is_height(word) for row in rows for word in row)
        )
        if not valid:
            raise CommandError("bad map")
        self.grid = Grid([[int(word) for word in row] for row in rows])
        self.history = []
        self._changed()

    def execute(self, words):
        """Run a single-line command and return its output lines."""
        command, fields = words[0], words[1:]
        if command not in self.FIELDS:
            raise CommandError(f"unknown command {command}")
        ranges = self.FIELDS[command]
        if len(fields) != len(ranges):
            raise CommandError("wrong number of fields")
        numbers = []
        for word, (low, high) in zip(fields, ranges):
            if not word.isdigit() or not low <= int(word) <= high:
                raise CommandError(f"bad field {word}")
            numbers.append(int(word))
        if self.grid is None:
            raise CommandError("no map")

        split = len(numbers) - 2 * self.CELL_COUNT.get(command, 0)
        cells = [self.grid.index(*numbers[i:i + 2])
                 for i in range(split, len(numbers), 2)]
        return getattr(self, "do_" + command)(*numbers[:split], *cells) or []

    # -- changes

    def _changed(self):
        self.__dict__.pop("water", None)

    @cached_property
    def water(self):
        return Water(self.grid)

    def _change(self, first, second, new_height):
        width = self.grid.width
        rows = sorted((first // width, second // width))
        columns = sorted((first % width, second % width))
        cells = [r * width + c
                 for r in range(rows[0], rows[1] + 1)
                 for c in range(columns[0], columns[1] + 1)]
        old = [(c, self.grid.cells[c]) for c in cells]
        new = [new_height(height) for _, height in old]
        if not all(0 <= height <= MAX_HEIGHT for height in new):
            raise CommandError("height out of range")
        for cell, height in zip(cells, new):
            self.grid.cells[cell] = height
        self.history.append(old)
        self._changed()

    def do_raise(self, amount, first, second):
        self._change(first, second, lambda h: h + amount)

    def do_lower(self, amount, first, second):
        self._change(first, second, lambda h: h - amount)

    def do_level(self, height, first, second):
        self._change(first, second, lambda _: height)

    def do_undo(self):
        if not self.history:
            raise CommandError("nothing to undo")
        for cell, height in self.history.pop():
            self.grid.cells[cell] = height
        self._changed()

    # -- questions

    def _rows(self, items):
        width = self.grid.width
        return [items[i:i + width] for i in range(0, len(items), width)]

    def do_show(self):
        return [" ".join(map(str, row)) for row in self._rows(self.grid.cells)]

    def do_lakes(self):
        grid, level = self.grid, self.water.level

        def wet(cell):
            return level[cell] > grid.cells[cell]

        seen, lines = set(), []
        for cell in range(len(grid)):
            if cell in seen or not wet(cell):
                continue
            lake = grid.group(cell, wet, seen)
            depths = [level[c] - grid.cells[c] for c in lake]
            lines.append(
                f"lake {len(lines) + 1} at {grid.name(cell)}: "
                f"{len(lake)} cells, level {level[cell]}, "
                f"volume {sum(depths)}, deepest {max(depths)}")
        return lines or ["no lakes"]

    def do_rivers(self, threshold):
        grid, water = self.grid, self.water
        symbols = [
            "~" if water.level[c] > grid.cells[c]
            else "+" if water.flow[c] >= threshold
            else "."
            for c in range(len(grid))
        ]
        # max() keeps the first of equal cells, in reading order
        outlet = max(filter(grid.is_edge, range(len(grid))),
                     key=water.flow.__getitem__)
        return ["".join(row) for row in self._rows(symbols)] + [
            f"greatest outflow at {grid.name(outlet)}: {water.flow[outlet]}"]

    def do_drain(self, cell):
        way = [cell]
        while self.water.target[way[-1]] is not None:
            way.append(self.water.target[way[-1]])
        names = " > ".join(map(self.grid.name, way))
        return [f"flow {self.water.flow[cell]}: {names} > out"]

    def do_flood(self, height, cell):
        grid = self.grid
        if grid.cells[cell] >= height:
            raise CommandError(f"{grid.name(cell)} is not below {height}")
        flooded = grid.group(cell, lambda c: grid.cells[c] < height, set())
        volume = sum(height - grid.cells[c] for c in flooded)
        ending = ("reaches the edge" if any(map(grid.is_edge, flooded))
                  else "stays inside")
        return [f"flood: {len(flooded)} cells, volume {volume}, {ending}"]

    def do_peaks(self, least):
        chosen = sorted(
            (p for p in find_peaks(self.grid) if p[0] >= least),
            key=lambda p: (-p[0], -p[1], p[2]))
        return [
            f"peak at {self.grid.name(first)}: height {height}, "
            f"prominence {prominence}, {size} cells"
            for prominence, height, first, size in chosen
        ] or ["no peaks"]

    def do_walk(self, climb, start, goal):
        grid = self.grid
        cost = walk_costs(grid, climb, goal)
        if cost[start] is None:
            return ["no way"]
        steps, up, down = [], 0, 0
        cell = start
        while cell != goal:
            # neighbours come in the order N, E, S, W
            for other in grid.neighbours[cell]:
                rise = grid.cells[other] - grid.cells[cell]
                if (abs(rise) <= climb and cost[other] is not None
                        and cost[other] + 1 + max(0, rise) == cost[cell]):
                    break
            steps.append(self._direction(cell, other))
            up += max(0, rise)
            down += max(0, -rise)
            cell = other
        line = (f"cost {cost[start]}, {len(steps)} steps, "
                f"up {up}, down {down}")
        if steps:
            line += ": " + " ".join(
                f"{letter}{len(list(run))}" for letter, run in groupby(steps))
        return [line]

    def _direction(self, cell, other):
        row, column = divmod(cell, self.grid.width)
        other_row, other_column = divmod(other, self.grid.width)
        offset = (other_row - row, other_column - column)
        return next(name for name, dr, dc in DIRECTIONS if (dr, dc) == offset)

    def do_view(self, eye_height, cell):
        grid = self.grid
        row, column = divmod(cell, grid.width)
        eyes = grid.cells[cell] + eye_height
        counts = []
        for _, dr, dc in DIRECTIONS:
            count, distance = 0, 1
            best_rise, best_distance = None, 1
            r, c = row + dr, column + dc
            while 0 <= r < grid.height and 0 <= c < grid.width:
                rise = grid.cells[r * grid.width + c] - eyes
                # compare rise / distance without using fractions
                if (best_rise is None
                        or rise * best_distance > best_rise * distance):
                    count += 1
                    best_rise, best_distance = rise, distance
                distance += 1
                r, c = r + dr, c + dc
            counts.append(count)
        north, east, south, west = counts
        return [f"sees {sum(counts)} cells: north {north}, east {east}, "
                f"south {south}, west {west}"]


def process(text):
    terrain = Terrain()
    lines = (
        (number, [w for w in line.split(" ") if w])
        for number, line in enumerate(text.split("\n"), start=1)
    )
    meaningful = ((n, w) for n, w in lines if w and not w[0].startswith("#"))
    for number, words in meaningful:
        try:
            if words[0] != "map":
                for output in terrain.execute(words):
                    print(output)
                continue
            rows, terminated = [], False
            # Consumes the block from the same iterator as the outer loop.
            for _, row in meaningful:
                if row == ["end"]:
                    terminated = True
                    break
                rows.append(row)
            if len(words) > 1:
                raise CommandError("wrong number of fields")
            if not terminated:
                raise CommandError("missing end")
            terrain.load(rows)
        except CommandError as error:
            print(f"line {number}: {error}")


def main():
    sys.set_int_max_str_digits(0)
    process(sys.stdin.read())


if __name__ == "__main__":
    main()
