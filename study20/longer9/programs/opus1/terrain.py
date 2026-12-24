"""Answer questions about water, walkers and views on a map of heights.

Terrain holds the map and its edits, the functions after it answer one kind of
question each, and Session reads the commands. Cells are numbered in reading
order from 0, so "the first cell" is always the one with the lowest number.
"""

import heapq
import sys
from collections import namedtuple
from dataclasses import dataclass
from itertools import groupby

MAX_SIDE = 200
MAX_HEIGHT = 999


class CommandError(Exception):
    """A user-visible error; the command that raised it changes nothing."""


# --------------------------------------------------------------------------
# The map
# --------------------------------------------------------------------------


class Terrain:
    """A map of heights that can be edited, with undo."""

    def __init__(self, rows):
        self.row_count = len(rows)
        self.column_count = len(rows[0])
        self.heights = [height for row in rows for height in row]
        self.neighbours = [self._find_neighbours(cell) for cell in range(len(self.heights))]
        self.edge = [cell for cell in range(len(self.heights)) if self._on_edge(cell)]
        self._undo_stack = []  # for each edit a list of (first cell, old heights)
        self._drainage = None
        self._peaks = None

    def _on_edge(self, cell):
        row, column = divmod(cell, self.column_count)
        return row in (0, self.row_count - 1) or column in (0, self.column_count - 1)

    def _find_neighbours(self, cell):
        """The neighbours of a cell in the order north, east, south, west."""
        row, column = divmod(cell, self.column_count)
        near = []
        if row > 0:
            near.append(cell - self.column_count)
        if column < self.column_count - 1:
            near.append(cell + 1)
        if row < self.row_count - 1:
            near.append(cell + self.column_count)
        if column > 0:
            near.append(cell - 1)
        return tuple(near)

    # Cells and their names

    def cell_at(self, row, column):
        """The cell for a row and a column counted from 1."""
        if row > self.row_count or column > self.column_count:
            raise CommandError(f"{row},{column} is outside the map")
        return (row - 1) * self.column_count + column - 1

    def name(self, cell):
        row, column = divmod(cell, self.column_count)
        return f"{row + 1},{column + 1}"

    def rows(self, values):
        """Cut a sequence with one value for each cell into rows."""
        width = self.column_count
        return [values[start : start + width] for start in range(0, len(values), width)]

    def component(self, start, belongs):
        """All cells connected with start through cells for which belongs() holds."""
        cells = [start]
        seen = {start}
        for cell in cells:  # grows while it is read
            for near in self.neighbours[cell]:
                if near not in seen and belongs(near):
                    seen.add(near)
                    cells.append(near)
        return seen

    # Edits

    def edit(self, corner, opposite, change):
        """Replace every height in a rectangle by change(height)."""
        top, bottom = sorted(cell // self.column_count for cell in (corner, opposite))
        left, right = sorted(cell % self.column_count for cell in (corner, opposite))
        old, new = [], []
        for row in range(top, bottom + 1):
            start = row * self.column_count + left
            heights = self.heights[start : start + right - left + 1]
            old.append((start, heights))
            new.append((start, [change(height) for height in heights]))
        if any(not 0 <= min(part) <= max(part) <= MAX_HEIGHT for _, part in new):
            raise CommandError("height out of range")
        self._replace(new)
        self._undo_stack.append(old)

    def undo(self):
        if not self._undo_stack:
            raise CommandError("nothing to undo")
        self._replace(self._undo_stack.pop())

    def _replace(self, parts):
        for start, heights in parts:
            self.heights[start : start + len(heights)] = heights
        self._drainage = None
        self._peaks = None

    # Results that are kept until the next edit

    @property
    def drainage(self):
        if self._drainage is None:
            self._drainage = find_drainage(self)
        return self._drainage

    @property
    def peaks(self):
        if self._peaks is None:
            self._peaks = find_peaks(self)
        return self._peaks


# --------------------------------------------------------------------------
# Water
# --------------------------------------------------------------------------

OUT = -1  # where the cells of the edge drain to


@dataclass(frozen=True)
class Drainage:
    """Lists with one entry for each cell."""

    levels: list
    targets: list  # the cell that a cell drains to, or OUT
    flows: list


def find_drainage(terrain):
    """Let the water in from the edge, always at the lowest waiting cell."""
    heights = terrain.heights
    levels = [None] * len(heights)
    targets = [OUT] * len(heights)
    waiting = []
    for cell in terrain.edge:
        levels[cell] = heights[cell]
        waiting.append((heights[cell], cell))
    heapq.heapify(waiting)

    order = []
    while waiting:
        level, cell = heapq.heappop(waiting)
        order.append(cell)
        for near in terrain.neighbours[cell]:
            if levels[near] is None:
                levels[near] = max(heights[near], level)
                targets[near] = cell
                heapq.heappush(waiting, (levels[near], near))

    # A cell is taken after the one it drains to, so go backwards.
    flows = [1] * len(heights)
    for cell in reversed(order):
        if targets[cell] != OUT:
            flows[targets[cell]] += flows[cell]
    return Drainage(levels, targets, flows)


def describe_lakes(terrain):
    heights, levels = terrain.heights, terrain.drainage.levels

    def is_under_water(cell):
        return levels[cell] > heights[cell]

    lines = []
    seen = set()
    for first in range(len(heights)):
        if first in seen or not is_under_water(first):
            continue
        lake = terrain.component(first, is_under_water)
        seen |= lake
        depths = [levels[cell] - heights[cell] for cell in lake]
        lines.append(
            f"lake {len(lines) + 1} at {terrain.name(first)}: {len(lake)} cells, "
            f"level {levels[first]}, volume {sum(depths)}, deepest {max(depths)}"
        )
    return lines or ["no lakes"]


def describe_rivers(terrain, least_flow):
    drainage = terrain.drainage

    def symbol(height, level, flow):
        if level > height:
            return "~"
        return "+" if flow >= least_flow else "."

    symbols = "".join(map(symbol, terrain.heights, drainage.levels, drainage.flows))
    outlet = max(terrain.edge, key=drainage.flows.__getitem__)  # the first of equal ones
    return [
        *terrain.rows(symbols),
        f"greatest outflow at {terrain.name(outlet)}: {drainage.flows[outlet]}",
    ]


def describe_drain(terrain, start):
    drainage = terrain.drainage
    way = []
    cell = start
    while cell != OUT:
        way.append(terrain.name(cell))
        cell = drainage.targets[cell]
    return [f"flow {drainage.flows[start]}: {' > '.join(way)} > out"]


def describe_flood(terrain, level, start):
    heights = terrain.heights
    if heights[start] >= level:
        raise CommandError(f"{terrain.name(start)} is not below {level}")
    flooded = terrain.component(start, lambda cell: heights[cell] < level)
    volume = sum(level - heights[cell] for cell in flooded)
    ending = "stays inside" if flooded.isdisjoint(terrain.edge) else "reaches the edge"
    return [f"flood: {len(flooded)} cells, volume {volume}, {ending}"]


# --------------------------------------------------------------------------
# Peaks
# --------------------------------------------------------------------------


@dataclass
class Peak:
    first: int
    height: int
    size: int
    prominence: int


def find_summits(terrain):
    """All peaks, with their height as prominence for now."""
    heights = terrain.heights
    summits = []
    seen = set()
    for first, height in enumerate(heights):
        if first in seen:
            continue
        group = terrain.component(first, lambda cell: heights[cell] == height)
        seen |= group
        if all(heights[near] <= height for cell in group for near in terrain.neighbours[cell]):
            summits.append(Peak(first, height, len(group), height))
    return summits


def find_peaks(terrain):
    """All peaks with their prominence, the most prominent first.

    Imagine a sea that sinks from the top: cells come out of it from the
    highest to the lowest and form islands. When two islands meet at some
    height, that height is the best saddle on the way from the highest peaks of
    the lower island to a higher cell.
    """
    heights = terrain.heights
    summits = find_summits(terrain)
    parents = list(range(len(heights)))  # union-find forest of the islands
    tops = list(heights)  # for the root of an island: its greatest height
    highest_peaks = [[] for _ in heights]  # for a root: the peaks of that height
    for peak in summits:
        highest_peaks[peak.first].append(peak)

    def find_root(cell):
        while parents[cell] != cell:
            parents[cell] = parents[parents[cell]]
            cell = parents[cell]
        return cell

    def join(one, other, saddle):
        high, low = find_root(one), find_root(other)
        if high == low:
            return
        if (tops[high], len(highest_peaks[high])) < (tops[low], len(highest_peaks[low])):
            high, low = low, high
        parents[low] = high
        if tops[low] == tops[high]:
            highest_peaks[high] += highest_peaks[low]
        else:
            for peak in highest_peaks[low]:
                peak.prominence = peak.height - saddle
        highest_peaks[low] = []

    risen = [False] * len(heights)
    for cell in sorted(range(len(heights)), key=heights.__getitem__, reverse=True):
        risen[cell] = True
        for near in terrain.neighbours[cell]:
            if risen[near]:
                join(near, cell, heights[cell])
    return sorted(summits, key=lambda peak: (-peak.prominence, -peak.height, peak.first))


def describe_peaks(terrain, least_prominence):
    lines = [
        f"peak at {terrain.name(peak.first)}: height {peak.height}, "
        f"prominence {peak.prominence}, {peak.size} cells"
        for peak in terrain.peaks
        if peak.prominence >= least_prominence
    ]
    return lines or ["no peaks"]


# --------------------------------------------------------------------------
# Walks and views
# --------------------------------------------------------------------------


def costs_to(terrain, start, goal, max_step):
    """The least cost from cells to the goal, as far as a walk from start needs it.

    The search runs backwards from the goal and stops at start. All cells with
    a lower cost than start then have their final cost.
    """
    heights = terrain.heights
    costs = {goal: 0}
    waiting = [(0, goal)]
    while waiting:
        cost, cell = heapq.heappop(waiting)
        if cell == start:
            break
        if cost > costs[cell]:
            continue
        for before in terrain.neighbours[cell]:
            climb = heights[cell] - heights[before]
            if abs(climb) > max_step:
                continue
            new_cost = cost + 1 + max(climb, 0)
            if before not in costs or new_cost < costs[before]:
                costs[before] = new_cost
                heapq.heappush(waiting, (new_cost, before))
    return costs


def describe_walk(terrain, max_step, start, goal):
    heights = terrain.heights
    costs = costs_to(terrain, start, goal, max_step)
    if start not in costs:
        return ["no way"]

    letters = {-terrain.column_count: "N", terrain.column_count: "S"}
    # On a map with one column a step of 1 means south, and there is no east.
    if terrain.column_count > 1:
        letters |= {1: "E", -1: "W"}

    # Neighbours come in the preferred order, so the first good one is right.
    steps = []
    up = down = 0
    cell = start
    while cell != goal:
        for near in terrain.neighbours[cell]:
            climb = heights[near] - heights[cell]
            step_cost = 1 + max(climb, 0)
            if abs(climb) <= max_step and costs.get(near) == costs[cell] - step_cost:
                break
        else:
            raise AssertionError("a cell with a cost has a next step")
        up += max(climb, 0)
        down += max(-climb, 0)
        steps.append(letters[near - cell])
        cell = near

    line = f"cost {costs[start]}, {len(steps)} steps, up {up}, down {down}"
    if steps:
        runs = (f"{letter}{len(list(run))}" for letter, run in groupby(steps))
        line += f": {' '.join(runs)}"
    return [line]


def count_seen(heights, eyes):
    """How many cells of a line are seen, given their heights from near to far."""
    seen = 0
    best_rise, best_distance = None, 1
    for distance, height in enumerate(heights, start=1):
        rise = height - eyes
        # Compare the slopes rise / distance without rounding.
        if best_rise is None or rise * best_distance > best_rise * distance:
            seen += 1
            best_rise, best_distance = rise, distance
    return seen


def describe_view(terrain, eye_height, cell):
    heights = terrain.heights
    width = terrain.column_count
    eyes = heights[cell] + eye_height
    row_start = cell - cell % width
    lines = {
        "north": range(cell - width, -1, -width),
        "east": range(cell + 1, row_start + width),
        "south": range(cell + width, len(heights), width),
        "west": range(cell - 1, row_start - 1, -1),
    }
    counts = {
        side: count_seen([heights[other] for other in line], eyes)
        for side, line in lines.items()
    }
    sides = ", ".join(f"{side} {count}" for side, count in counts.items())
    return [f"sees {sum(counts.values())} cells: {sides}"]


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

Range = namedtuple("Range", "low high")

AMOUNT = Range(1, MAX_HEIGHT)
HEIGHT = Range(0, MAX_HEIGHT)
FLOW = Range(1, MAX_SIDE * MAX_SIDE)
CELL = (Range(1, MAX_SIDE), Range(1, MAX_SIDE))


def parse_number(word, allowed):
    """The number a word stands for, or None if it is none or out of range."""
    if not (word.isascii() and word.isdigit()):
        return None
    digits = word.lstrip("0") or "0"
    if len(digits) > len(str(allowed.high)):
        return None
    number = int(digits)
    return number if allowed.low <= number <= allowed.high else None


def parse_map(lines):
    """The rows of heights in the lines of a map block."""
    rows = [[parse_number(word, HEIGHT) for word in line.split()] for line in lines]
    if (
        not 1 <= len(rows) <= MAX_SIDE
        or not 1 <= len(rows[0]) <= MAX_SIDE
        or any(len(row) != len(rows[0]) or None in row for row in rows)
    ):
        raise CommandError("bad map")
    return rows


def raise_heights(terrain, amount, corner, opposite):
    terrain.edit(corner, opposite, lambda height: height + amount)
    return []


def lower_heights(terrain, amount, corner, opposite):
    terrain.edit(corner, opposite, lambda height: height - amount)
    return []


def level_heights(terrain, new_height, corner, opposite):
    terrain.edit(corner, opposite, lambda height: new_height)
    return []


def undo(terrain):
    terrain.undo()
    return []


def show(terrain):
    return [" ".join(map(str, row)) for row in terrain.rows(terrain.heights)]


# For each command its function and its fields: at most one plain number, then
# cells. The function gets the terrain, the number and the cells.
COMMANDS = {
    "raise": (raise_heights, (AMOUNT, *CELL, *CELL)),
    "lower": (lower_heights, (AMOUNT, *CELL, *CELL)),
    "level": (level_heights, (HEIGHT, *CELL, *CELL)),
    "undo": (undo, ()),
    "show": (show, ()),
    "lakes": (describe_lakes, ()),
    "rivers": (describe_rivers, (FLOW,)),
    "drain": (describe_drain, CELL),
    "flood": (describe_flood, (HEIGHT, *CELL)),
    "peaks": (describe_peaks, (AMOUNT,)),
    "walk": (describe_walk, (HEIGHT, *CELL, *CELL)),
    "view": (describe_view, (HEIGHT, *CELL)),
}


class Session:
    """Runs the commands of one input."""

    def __init__(self, lines):
        self._lines = iter(lines)  # (line number, line) for all lines that count
        self._terrain = None

    def run(self):
        for number, line in self._lines:
            word, *fields = line.split()
            try:
                output = self._read_map(fields) if word == "map" else self._execute(word, fields)
            except CommandError as error:
                output = [f"line {number}: {error}"]
            for text in output:
                print(text)

    def _read_map(self, fields):
        block = []
        complete = False
        for _, line in self._lines:
            if line.split() == ["end"]:
                complete = True
                break
            block.append(line)
        if fields:
            raise CommandError("wrong number of fields")
        if not complete:
            raise CommandError("missing end")
        self._terrain = Terrain(parse_map(block))
        return []

    def _execute(self, word, fields):
        if word not in COMMANDS:
            raise CommandError(f"unknown command {word}")
        function, ranges = COMMANDS[word]
        if len(fields) != len(ranges):
            raise CommandError("wrong number of fields")
        numbers = []
        for text, allowed in zip(fields, ranges):
            number = parse_number(text, allowed)
            if number is None:
                raise CommandError(f"bad field {text}")
            numbers.append(number)
        if self._terrain is None:
            raise CommandError("no map")
        plain_count = len(numbers) % 2
        arguments = numbers[:plain_count]
        for index in range(plain_count, len(numbers), 2):
            arguments.append(self._terrain.cell_at(numbers[index], numbers[index + 1]))
        return function(self._terrain, *arguments)


def significant_lines(text):
    """The numbered lines that are neither blank nor comments."""
    for number, line in enumerate(text.split("\n"), start=1):
        line = line.strip()
        if line and not line.startswith("#"):
            yield number, line


def main():
    Session(significant_lines(sys.stdin.read())).run()


if __name__ == "__main__":
    main()
