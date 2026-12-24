"""Draw contour lines through a grid of heights (marching squares).

Input:

    cell 10            distance between neighbouring grid points
    interval 5         one contour at every multiple of this height
    level 12.5         one more contour (may be repeated)
    grid               the rows of heights follow, north first
    1 2 3 ...          '-' marks a point which was not surveyed

A new 'grid' line starts another map with the same settings.  The program
reports summits and pits, then each contour with its length and, when it is
closed, its area; last comes a sketch of the height bands.
"""

import math
import sys
from collections import defaultdict
from typing import NamedTuple

BAND_CHARS = ".:-=+*#%@"
MAX_LEVELS = 60


class Point(NamedTuple):
    x: float
    y: float


class Edge(NamedTuple):
    """A side of a grid cell: from (row, col) one step right or one down.

    Contours cross edges, and neighbouring cells share them, so edges serve
    as exact names for the crossing points when segments are joined.
    """

    row: int
    col: int
    down: bool


Segment = tuple[Edge, Edge]
Grid = list[list[float | None]]


class Contour(NamedTuple):
    level: float
    points: list[Point]
    closed: bool

    def length(self) -> float:
        return sum(math.dist(p, q) for p, q in zip(self.points, self.points[1:]))

    def area(self) -> float:
        """Enclosed area by the shoelace formula; only for closed lines."""
        pairs = zip(self.points, self.points[1:])
        return abs(sum(p.x * q.y - q.x * p.y for p, q in pairs)) / 2


# --------------------------------------------------------------- the algorithm


def cell_segments(grid: Grid, row: int, col: int, level: float) -> list[Segment]:
    """The pieces of the contour inside the cell with this top left corner."""
    corners = [
        grid[row][col],
        grid[row][col + 1],
        grid[row + 1][col + 1],
        grid[row + 1][col],
    ]
    if any(height is None for height in corners):
        return []
    top = Edge(row, col, False)
    right = Edge(row, col + 1, True)
    bottom = Edge(row + 1, col, False)
    left = Edge(row, col, True)

    # A corner at exactly the level counts as above it, so a line never runs
    # through a corner in two different ways.
    above = tuple(height >= level for height in corners)
    match above:
        case (a, b, c, d) if a == b == c == d:
            return []
        case (a, b, c, d) if a == c and b == d:
            # Saddle: the height in the middle tells which corners connect.
            middle_above = sum(corners) / 4 >= level
            if middle_above == a:
                return [(top, right), (bottom, left)]
            return [(top, left), (bottom, right)]
        case _:
            sides = [top, right, bottom, left]
            crossed = [s for i, s in enumerate(sides) if above[i] != above[(i + 1) % 4]]
            return [(crossed[0], crossed[1])]


def crossing(grid: Grid, edge: Edge, level: float, cell: float) -> Point:
    """Where the contour crosses the edge, by linear interpolation."""
    row, col, down = edge
    start = grid[row][col]
    end = grid[row + 1][col] if down else grid[row][col + 1]
    assert start is not None and end is not None
    part = (level - start) / (end - start)
    if down:
        return Point(col * cell, (row + part) * cell)
    return Point((col + part) * cell, row * cell)


def join_segments(segments: list[Segment]) -> list[list[Edge]]:
    """Chain segments into lines.  A closed line ends where it started."""
    links: dict[Edge, list[Edge]] = defaultdict(list)
    for a, b in segments:
        links[a].append(b)
        links[b].append(a)

    def walk(start: Edge) -> list[Edge]:
        chain = [start]
        while links[chain[-1]]:
            here = chain[-1]
            following = links[here].pop()
            links[following].remove(here)
            chain.append(following)
        return chain

    # Every edge has one or two links.  Lines with loose ends must be walked
    # from an end, so they come first; what remains are rings.
    loose_ends = sorted(edge for edge, others in links.items() if len(others) == 1)
    chains = [walk(edge) for edge in loose_ends if links[edge]]
    chains += [walk(edge) for edge in sorted(links) if links[edge]]
    return chains


def trace(grid: Grid, level: float, cell: float) -> list[Contour]:
    segments = [
        segment
        for row in range(len(grid) - 1)
        for col in range(len(grid[0]) - 1)
        for segment in cell_segments(grid, row, col, level)
    ]
    contours = []
    for chain in join_segments(segments):
        points = [crossing(grid, edge, level, cell) for edge in chain]
        contours.append(Contour(level, points, chain[0] == chain[-1]))
    return contours


def find_extremes(grid: Grid) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """Inner points higher (or lower) than all their eight neighbours."""
    summits, pits = [], []
    for row in range(1, len(grid) - 1):
        for col in range(1, len(grid[0]) - 1):
            here = grid[row][col]
            around = [
                grid[r][c]
                for r in range(row - 1, row + 2)
                for c in range(col - 1, col + 2)
                if (r, c) != (row, col)
            ]
            if here is None or None in around:
                continue
            if all(here > other for other in around):
                summits.append((row, col))
            elif all(here < other for other in around):
                pits.append((row, col))
    return summits, pits


# --------------------------------------------------------------- output


def known_heights(grid: Grid) -> list[float]:
    return [height for row in grid for height in row if height is not None]


def choose_levels(grid: Grid, interval: float | None, extra: set[float]) -> list[float]:
    heights = known_heights(grid)
    low, high = min(heights), max(heights)
    levels = {level for level in extra if low < level <= high}
    if interval:
        first = math.floor(low / interval) + 1
        last = math.floor(high / interval)
        if last - first >= MAX_LEVELS:
            raise ValueError(f"interval {interval:g} gives more than {MAX_LEVELS} contours")
        levels |= {n * interval for n in range(first, last + 1)}
    return sorted(levels)


def sketch(grid: Grid, levels: list[float]) -> list[str]:
    """One pair of characters for each point, denser for higher bands."""
    lines = []
    for row in grid:
        text = ""
        for height in row:
            if height is None:
                text += "  "
                continue
            band = sum(height >= level for level in levels)
            position = band * (len(BAND_CHARS) - 1) // max(len(levels), 1)
            text += BAND_CHARS[position] * 2
        lines.append(text.rstrip())
    return lines


def print_contour(contour: Contour) -> None:
    first, last = contour.points[0], contour.points[-1]
    count = len(contour.points) - 1
    if contour.closed:
        shape = f"closed, area {contour.area():.1f}, around {describe_centre(contour)}"
    else:
        shape = f"open, ({first.x:.1f},{first.y:.1f}) to ({last.x:.1f},{last.y:.1f})"
    print(f"  {contour.level:g}: length {contour.length():.1f} in {count} pieces, {shape}")


def describe_centre(contour: Contour) -> str:
    ring = contour.points[1:]
    x = sum(p.x for p in ring) / len(ring)
    y = sum(p.y for p in ring) / len(ring)
    return f"({x:.1f},{y:.1f})"


def print_map(number: int, grid: Grid, cell: float, interval: float | None, extra: set[float]) -> None:
    print(f"map {number}: {len(grid)} rows of {len(grid[0])} points, cell {cell:g}")
    heights = known_heights(grid)
    if not heights:
        print("  nothing was surveyed\n")
        return
    mean = sum(heights) / len(heights)
    print(f"  heights {min(heights):g} to {max(heights):g}, mean {mean:.2f}")
    missing = len(grid) * len(grid[0]) - len(heights)
    if missing:
        print(f"  points not surveyed: {missing}")

    summits, pits = find_extremes(grid)
    for word, places in (("summit", summits), ("pit", pits)):
        for row, col in places:
            print(f"  {word} {grid[row][col]:g} at ({col * cell:g},{row * cell:g})")

    try:
        levels = choose_levels(grid, interval, extra)
    except ValueError as error:
        print(f"  error: {error}\n")
        return
    if not levels:
        print("  no contour level lies between these heights")
    for level in levels:
        contours = trace(grid, level, cell)
        for contour in contours:
            print_contour(contour)
        if not contours:
            print(f"  {level:g}: no line")
    print()
    for line in sketch(grid, levels):
        print(f"    {line}".rstrip())
    print()


# --------------------------------------------------------------- input


def positive_number(text: str) -> float:
    value = finite_number(text)
    if value <= 0:
        raise ValueError(f"{text} is not positive")
    return value


def finite_number(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise ValueError(f"{text!r} is not a number") from None
    if not math.isfinite(value):
        raise ValueError(f"{text!r} is not a height")
    return value


def parse_row(words: list[str], grid: Grid) -> list[float | None]:
    row = [None if word == "-" else finite_number(word) for word in words]
    if grid and len(row) != len(grid[0]):
        raise ValueError(f"row has {len(row)} points instead of {len(grid[0])}; skipped")
    return row


def main() -> None:
    cell = 1.0
    interval: float | None = None
    extra: set[float] = set()
    grid: Grid | None = None
    maps_done = 0

    def finish_map() -> None:
        nonlocal grid, maps_done
        if grid is None:
            return
        maps_done += 1
        if len(grid) < 2 or len(grid[0]) < 2:
            print(f"map {maps_done}: error: a map needs at least 2 rows of 2 points\n")
        else:
            print_map(maps_done, grid, cell, interval, extra)
        grid = None

    for number, line in enumerate(sys.stdin, 1):
        words = line.partition("#")[0].split()
        if not words:
            continue
        if words[0] in ("cell", "interval", "level", "clear", "grid"):
            finish_map()  # settings never change in the middle of a map
        try:
            match words:
                case ["cell", size]:
                    cell = positive_number(size)
                case ["interval", step]:
                    interval = positive_number(step)
                case ["level", height]:
                    extra.add(finite_number(height))
                case ["clear"]:
                    interval = None
                    extra.clear()
                case ["grid"]:
                    grid = []
                case _ if grid is not None:
                    grid.append(parse_row(words, grid))
                case _:
                    raise ValueError(f"cannot understand {' '.join(words)!r}")
        except ValueError as error:
            print(f"line {number}: {error}")
    finish_map()
    if not maps_done:
        print("no grid in the input")


if __name__ == "__main__":
    main()
