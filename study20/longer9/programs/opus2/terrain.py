"""Answer questions about water, walkers and views on a map of heights.

Reads a map and commands from stdin. Cells are represented by their index in
reading order; Terrain knows how to turn them into rows and columns.
"""

import heapq
import re
import sys
from dataclasses import dataclass
from itertools import groupby

MAX_SIZE = 200
MAX_HEIGHT = 999
DIRECTIONS = "NESW"  # the order in which neighbours are looked at


class CommandError(Exception):
    """A command failed; the text is the message to print."""


# --------------------------------------------------------------- the map


class Terrain:
    """The heights of a map of fixed size."""

    def __init__(self, rows):
        self.row_count = len(rows)
        self.column_count = len(rows[0])
        self.heights = [height for row in rows for height in row]
        self.neighbours = [self._find_neighbours(cell) for cell in self.cells()]

    def _find_neighbours(self, cell):
        """Pairs of a direction and the neighbour there, in order."""
        row, column = divmod(cell, self.column_count)
        candidates = (
            ("N", row > 0, -self.column_count),
            ("E", column < self.column_count - 1, 1),
            ("S", row < self.row_count - 1, self.column_count),
            ("W", column > 0, -1),
        )
        return [
            (direction, cell + offset)
            for direction, exists, offset in candidates
            if exists
        ]

    def cells(self):
        return range(self.row_count * self.column_count)

    def contains(self, row, column):
        """Whether there is such a cell; rows and columns count from 1."""
        return 1 <= row <= self.row_count and 1 <= column <= self.column_count

    def cell_at(self, row, column):
        return (row - 1) * self.column_count + column - 1

    def name(self, cell):
        row, column = divmod(cell, self.column_count)
        return f"{row + 1},{column + 1}"

    def is_edge(self, cell):
        return len(self.neighbours[cell]) < 4

    def rectangle(self, corner, opposite):
        """All cells of the rectangle with these two opposite corners."""
        row1, column1 = divmod(corner, self.column_count)
        row2, column2 = divmod(opposite, self.column_count)
        columns = range(min(column1, column2), max(column1, column2) + 1)
        return [
            row * self.column_count + column
            for row in range(min(row1, row2), max(row1, row2) + 1)
            for column in columns
        ]

    def line_of_cells(self, cell, direction):
        """The cells from a cell to the edge, without the cell itself."""
        row, column = divmod(cell, self.column_count)
        row_start = row * self.column_count
        match direction:
            case "N":
                return range(cell - self.column_count, -1, -self.column_count)
            case "E":
                return range(cell + 1, row_start + self.column_count)
            case "S":
                return range(
                    cell + self.column_count, len(self.heights), self.column_count
                )
            case "W":
                return range(cell - 1, row_start - 1, -1)
        raise ValueError(direction)

    def connected(self, start, belongs):
        """All cells connected with the start for which `belongs` is true."""
        found = {start}
        pending = [start]
        while pending:
            for _, neighbour in self.neighbours[pending.pop()]:
                if neighbour not in found and belongs(neighbour):
                    found.add(neighbour)
                    pending.append(neighbour)
        return found

    def format_rows(self, values, separator):
        width = self.column_count
        return [
            separator.join(map(str, values[start : start + width]))
            for start in range(0, len(values), width)
        ]


# ----------------------------------------------------------------- water


class Water:
    """Levels, drains and flows under endless rain."""

    def __init__(self, terrain):
        self._terrain = terrain
        self.levels = [None] * len(terrain.heights)
        self.drains = [None] * len(terrain.heights)  # None: out of the map
        order = self._fill()
        self.flows = [1] * len(terrain.heights)
        for cell in reversed(order):
            if self.drains[cell] is not None:
                self.flows[self.drains[cell]] += self.flows[cell]

    def _fill(self):
        """Set levels and drains; returns the cells in the order taken."""
        heights, levels = self._terrain.heights, self.levels
        waiting = []
        for cell in filter(self._terrain.is_edge, self._terrain.cells()):
            levels[cell] = heights[cell]
            waiting.append((levels[cell], cell))
        heapq.heapify(waiting)
        order = []
        while waiting:
            level, cell = heapq.heappop(waiting)
            order.append(cell)
            for _, neighbour in self._terrain.neighbours[cell]:
                if levels[neighbour] is None:
                    levels[neighbour] = max(heights[neighbour], level)
                    self.drains[neighbour] = cell
                    heapq.heappush(waiting, (levels[neighbour], neighbour))
        return order

    def is_under_water(self, cell):
        return self.levels[cell] > self._terrain.heights[cell]

    def lakes(self):
        """The sets of cells of all lakes, in the order of their first cells."""
        lakes = []
        seen = set()
        for cell in self._terrain.cells():
            if cell not in seen and self.is_under_water(cell):
                lake = self._terrain.connected(cell, self.is_under_water)
                seen |= lake
                lakes.append(lake)
        return lakes

    def way_out(self, cell):
        """All cells on the way of the water of a cell, itself included."""
        way = []
        while cell is not None:
            way.append(cell)
            cell = self.drains[cell]
        return way


# ----------------------------------------------------------------- peaks


@dataclass
class Peak:
    first: int
    size: int
    height: int
    prominence: int = 0


@dataclass
class Region:
    """Connected cells that are not lower than some height."""

    top: int  # the greatest height
    peaks: list  # those of height `top`; no way to a higher cell is known yet


def find_peaks(terrain):
    """All peaks with a prominence above 0, in no special order.

    The cells are added from the highest to the lowest. When two regions grow
    together at a cell, the peaks of the one with the lower top have found
    their best way to a higher cell, and the cell is the lowest on this way.
    """
    heights = terrain.heights
    parents = {}  # union-find forest over the cells added so far
    regions = {}  # by the root of their tree
    finished = []

    def find_root(cell):
        root = cell
        while parents[root] != root:
            root = parents[root]
        while parents[cell] != root:
            parents[cell], cell = root, parents[cell]
        return root

    def join(root, other_root, height):
        region, other = regions[root], regions[other_root]
        if (region.top, len(region.peaks)) < (other.top, len(other.peaks)):
            root, other_root = other_root, root
            region, other = other, region
        parents[other_root] = root
        del regions[other_root]
        if region.top > other.top:
            # Groups with a higher neighbour end here too; they are no peaks.
            if other.top > height:
                for peak in other.peaks:
                    peak.prominence = peak.height - height
                    finished.append(peak)
        elif region.top > height:
            region.peaks.extend(other.peaks)
        else:
            # Both regions are parts of one group of equal height.
            peak, part = region.peaks[0], other.peaks[0]
            peak.first = min(peak.first, part.first)
            peak.size += part.size

    for cell in sorted(terrain.cells(), key=lambda cell: -heights[cell]):
        height = heights[cell]
        parents[cell] = cell
        regions[cell] = Region(height, [Peak(cell, 1, height)])
        for _, neighbour in terrain.neighbours[cell]:
            if neighbour in parents:
                root, other_root = find_root(cell), find_root(neighbour)
                if root != other_root:
                    join(root, other_root, height)

    (last_region,) = regions.values()
    for peak in last_region.peaks:
        peak.prominence = peak.height
        finished.append(peak)
    return [peak for peak in finished if peak.prominence > 0]


# --------------------------------------------------------------- walking


def step_cost(climb):
    """The cost of a step to a cell that is `climb` higher."""
    return 1 + max(climb, 0)


def costs_to(terrain, target, max_difference):
    """The least cost of a way to the target, for all cells that have one."""
    heights = terrain.heights
    costs = {}
    waiting = [(0, target)]
    while waiting:
        cost, cell = heapq.heappop(waiting)
        if cell in costs:
            continue
        costs[cell] = cost
        for _, neighbour in terrain.neighbours[cell]:
            climb = heights[cell] - heights[neighbour]
            if neighbour not in costs and abs(climb) <= max_difference:
                heapq.heappush(waiting, (cost + step_cost(climb), neighbour))
    return costs


def find_way(terrain, start, target, max_difference):
    """The cheapest way as pairs of a direction and a climb, or None.

    Among equally cheap ways it is the first in the order of the directions.
    """
    heights = terrain.heights
    costs = costs_to(terrain, target, max_difference)
    if start not in costs:
        return None
    steps = []
    cell = start
    while cell != target:
        for direction, neighbour in terrain.neighbours[cell]:
            climb = heights[neighbour] - heights[cell]
            if (
                abs(climb) <= max_difference
                and costs[neighbour] + step_cost(climb) == costs[cell]
            ):
                steps.append((direction, climb))
                cell = neighbour
                break
    return steps


# --------------------------------------------------------------- viewing


def count_seen(terrain, viewer, eyes, direction):
    """How many cells are seen from the viewer in one direction."""
    seen = 0
    best_rise, best_distance = None, 1  # the steepest slope so far
    cells = terrain.line_of_cells(viewer, direction)
    for distance, cell in enumerate(cells, start=1):
        rise = terrain.heights[cell] - eyes
        # Compare rise / distance with the best slope without fractions.
        if best_rise is None or rise * best_distance > best_rise * distance:
            seen += 1
            best_rise, best_distance = rise, distance
    return seen


# -------------------------------------------------------------- commands


@dataclass(frozen=True)
class Command:
    """How to run a command and what fields it needs."""

    run: object  # a function of the session and the arguments
    numbers: tuple = ()  # smallest and greatest value of the leading fields
    cell_count: int = 0  # the cells that follow, each given by two fields


class Session:
    def __init__(self, lines):
        self._lines = lines
        self._next = 0  # index of the next line to read
        self._terrain = None
        self._water_cache = None
        self._undo_stack = []  # lists of pairs of a cell and its old height

    # -- reading

    def run(self):
        """Execute all commands; yields the lines to print."""
        while (entry := self._next_line()) is not None:
            number, words = entry
            try:
                yield from self._execute(words)
            except CommandError as error:
                yield f"line {number}: {error}"

    def _next_line(self):
        """Number and words of the next line that is not ignored, or None."""
        while self._next < len(self._lines):
            words = self._lines[self._next].split()
            self._next += 1
            if words and not words[0].startswith("#"):
                return self._next, words
        return None

    def _execute(self, words):
        word, *fields = words
        if word == "map":
            self._read_map(fields)
            return []
        if word not in COMMANDS:
            raise CommandError(f"unknown command {word}")
        command = COMMANDS[word]
        ranges = [*command.numbers, *[(1, MAX_SIZE)] * (2 * command.cell_count)]
        if len(fields) != len(ranges):
            raise CommandError("wrong number of fields")
        values = [
            parse_field(text, low, high) for text, (low, high) in zip(fields, ranges)
        ]
        if self._terrain is None:
            raise CommandError("no map")
        numbers = values[: len(command.numbers)]
        coordinates = values[len(command.numbers) :]
        cells = [
            self._find_cell(row, column)
            for row, column in zip(coordinates[::2], coordinates[1::2])
        ]
        return command.run(self, *numbers, *cells) or []

    def _find_cell(self, row, column):
        if not self._terrain.contains(row, column):
            raise CommandError(f"{row},{column} is outside the map")
        return self._terrain.cell_at(row, column)

    def _read_map(self, fields):
        rows = []
        complete = False
        while not complete and (entry := self._next_line()) is not None:
            _, words = entry
            if words == ["end"]:
                complete = True
            else:
                rows.append(words)
        if fields:
            raise CommandError("wrong number of fields")
        if not complete:
            raise CommandError("missing end")
        self._terrain = Terrain(parse_heights(rows))
        self._water_cache = None
        self._undo_stack.clear()

    # -- changing the map

    def _change(self, cells, new_height):
        """Set the height of each cell to `new_height` of its old one."""
        heights = self._terrain.heights
        old = [(cell, heights[cell]) for cell in cells]
        new = [(cell, new_height(height)) for cell, height in old]
        if any(not 0 <= height <= MAX_HEIGHT for _, height in new):
            raise CommandError("height out of range")
        self._undo_stack.append(old)
        self._set_heights(new)

    def _set_heights(self, pairs):
        for cell, height in pairs:
            self._terrain.heights[cell] = height
        self._water_cache = None

    def raise_(self, amount, corner, opposite):
        cells = self._terrain.rectangle(corner, opposite)
        self._change(cells, lambda height: height + amount)

    def lower(self, amount, corner, opposite):
        cells = self._terrain.rectangle(corner, opposite)
        self._change(cells, lambda height: height - amount)

    def level(self, new_height, corner, opposite):
        cells = self._terrain.rectangle(corner, opposite)
        self._change(cells, lambda _: new_height)

    def undo(self):
        if not self._undo_stack:
            raise CommandError("nothing to undo")
        self._set_heights(self._undo_stack.pop())

    # -- questions

    @property
    def _water(self):
        if self._water_cache is None:
            self._water_cache = Water(self._terrain)
        return self._water_cache

    def show(self):
        return self._terrain.format_rows(self._terrain.heights, " ")

    def lakes(self):
        lines = []
        for number, lake in enumerate(self._water.lakes(), start=1):
            first = min(lake)
            level = self._water.levels[first]
            depths = [level - self._terrain.heights[cell] for cell in lake]
            lines.append(
                f"lake {number} at {self._terrain.name(first)}: {len(lake)} cells, "
                f"level {level}, volume {sum(depths)}, deepest {max(depths)}"
            )
        return lines or ["no lakes"]

    def rivers(self, min_flow):
        terrain, water = self._terrain, self._water

        def symbol(cell):
            if water.is_under_water(cell):
                return "~"
            return "+" if water.flows[cell] >= min_flow else "."

        # max returns the first one among equal cells.
        outlet = max(
            filter(terrain.is_edge, terrain.cells()), key=water.flows.__getitem__
        )
        return [
            *terrain.format_rows([symbol(cell) for cell in terrain.cells()], ""),
            f"greatest outflow at {terrain.name(outlet)}: {water.flows[outlet]}",
        ]

    def drain(self, cell):
        way = [self._terrain.name(step) for step in self._water.way_out(cell)]
        return [f"flow {self._water.flows[cell]}: {' > '.join([*way, 'out'])}"]

    def flood(self, level, start):
        terrain = self._terrain
        if terrain.heights[start] >= level:
            raise CommandError(f"{terrain.name(start)} is not below {level}")
        cells = terrain.connected(start, lambda cell: terrain.heights[cell] < level)
        volume = sum(level - terrain.heights[cell] for cell in cells)
        at_edge = any(map(terrain.is_edge, cells))
        ending = "reaches the edge" if at_edge else "stays inside"
        return [f"flood: {len(cells)} cells, volume {volume}, {ending}"]

    def peaks(self, min_prominence):
        peaks = [
            peak
            for peak in find_peaks(self._terrain)
            if peak.prominence >= min_prominence
        ]
        peaks.sort(key=lambda peak: (-peak.prominence, -peak.height, peak.first))
        return [
            f"peak at {self._terrain.name(peak.first)}: height {peak.height}, "
            f"prominence {peak.prominence}, {peak.size} cells"
            for peak in peaks
        ] or ["no peaks"]

    def walk(self, max_difference, start, target):
        steps = find_way(self._terrain, start, target, max_difference)
        if steps is None:
            return ["no way"]
        up = sum(climb for _, climb in steps if climb > 0)
        down = sum(-climb for _, climb in steps if climb < 0)
        line = f"cost {len(steps) + up}, {len(steps)} steps, up {up}, down {down}"
        if steps:
            runs = groupby(direction for direction, _ in steps)
            line += ": " + " ".join(
                f"{direction}{len(list(run))}" for direction, run in runs
            )
        return [line]

    def view(self, eye_height, viewer):
        eyes = self._terrain.heights[viewer] + eye_height
        north, east, south, west = (
            count_seen(self._terrain, viewer, eyes, direction)
            for direction in DIRECTIONS
        )
        return [
            f"sees {north + east + south + west} cells: "
            f"north {north}, east {east}, south {south}, west {west}"
        ]


ANY_HEIGHT = (0, MAX_HEIGHT)
POSITIVE_HEIGHT = (1, MAX_HEIGHT)

COMMANDS = {
    "raise": Command(Session.raise_, (POSITIVE_HEIGHT,), 2),
    "lower": Command(Session.lower, (POSITIVE_HEIGHT,), 2),
    "level": Command(Session.level, (ANY_HEIGHT,), 2),
    "undo": Command(Session.undo),
    "show": Command(Session.show),
    "lakes": Command(Session.lakes),
    "rivers": Command(Session.rivers, ((1, MAX_SIZE * MAX_SIZE),)),
    "drain": Command(Session.drain, (), 1),
    "flood": Command(Session.flood, (ANY_HEIGHT,), 1),
    "peaks": Command(Session.peaks, (POSITIVE_HEIGHT,)),
    "walk": Command(Session.walk, (ANY_HEIGHT,), 2),
    "view": Command(Session.view, (ANY_HEIGHT,), 1),
}


def parse_number(text, low, high):
    """The number, or None if it has a wrong form or is out of range."""
    if not re.fullmatch(r"[0-9]+", text):
        return None
    number = int(text)
    return number if low <= number <= high else None


def parse_field(text, low, high):
    number = parse_number(text, low, high)
    if number is None:
        raise CommandError(f"bad field {text}")
    return number


def parse_heights(rows):
    """Turn the words of the rows of a map into numbers."""
    heights = [[parse_number(word, 0, MAX_HEIGHT) for word in row] for row in rows]
    if (
        not 1 <= len(heights) <= MAX_SIZE
        or len(heights[0]) > MAX_SIZE
        or any(len(row) != len(heights[0]) or None in row for row in heights)
    ):
        raise CommandError("bad map")
    return heights


def main():
    sys.set_int_max_str_digits(0)  # numbers of any length may be typed
    for line in Session(sys.stdin.read().split("\n")).run():
        print(line)


if __name__ == "__main__":
    main()
