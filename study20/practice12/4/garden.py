"""Garden planner on a rectangular grid.

Commands:

    garden WIDTH HEIGHT           start a new, empty garden
    path X Y W H                  pave a rectangle
    shade X Y W H                 mark a rectangle as shaded
    plant SPECIES X Y             plant one plant
    fill SPECIES X Y W H          plant wherever possible inside a rectangle
    remove X Y                    remove the plant at a square
    species NAME SYMBOL SUN SPACING DAYS
                                  define a species (SUN: full|shade|any)
    friends A B / foes A B        declare companion rules
    suggest SPECIES               best free square by companion score
    map | legend | report | harvest
    undo                          revert the last change

Coordinates start at 1,1 in the top left corner. SPACING is the minimum
Chebyshev distance between two plants of the same species.
"""

from __future__ import annotations

import copy
import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import Enum
from itertools import combinations


class GardenError(Exception):
    pass


class Sun(Enum):
    FULL = "full"
    SHADE = "shade"
    ANY = "any"


@dataclass(frozen=True)
class Species:
    name: str
    symbol: str
    sun: Sun
    spacing: int
    days: int


@dataclass(frozen=True, order=True)
class Point:
    y: int
    x: int

    def distance(self, other: Point) -> int:
        return max(abs(self.x - other.x), abs(self.y - other.y))

    def __str__(self) -> str:
        return f"({self.x},{self.y})"


DEFAULT_SPECIES = (
    Species("tomato", "T", Sun.FULL, 2, 75),
    Species("basil", "b", Sun.FULL, 1, 30),
    Species("lettuce", "l", Sun.ANY, 1, 45),
    Species("carrot", "c", Sun.FULL, 1, 70),
    Species("onion", "o", Sun.FULL, 1, 100),
    Species("fern", "f", Sun.SHADE, 2, 120),
)
DEFAULT_FRIENDS = (("tomato", "basil"), ("carrot", "onion"), ("lettuce", "carrot"))
DEFAULT_FOES = (("tomato", "lettuce"), ("basil", "fern"))


@dataclass
class Garden:
    width: int
    height: int
    paths: set[Point] = field(default_factory=set)
    shaded: set[Point] = field(default_factory=set)
    plants: dict[Point, str] = field(default_factory=dict)

    def __contains__(self, point: Point) -> bool:
        return 1 <= point.x <= self.width and 1 <= point.y <= self.height

    def points(self) -> Iterator[Point]:
        for y in range(1, self.height + 1):
            for x in range(1, self.width + 1):
                yield Point(y, x)

    def rectangle(self, x: int, y: int, w: int, h: int) -> list[Point]:
        if w < 1 or h < 1:
            raise GardenError("rectangle sides must be positive")
        if Point(y, x) not in self or Point(y + h - 1, x + w - 1) not in self:
            raise GardenError("rectangle leaves the garden")
        return [Point(row, col) for row in range(y, y + h) for col in range(x, x + w)]

    def neighbours(self, point: Point) -> Iterator[str]:
        """Species planted on the eight surrounding squares."""
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                other = Point(point.y + dy, point.x + dx)
                if other != point and other in self.plants:
                    yield self.plants[other]


class Planner:
    def __init__(self) -> None:
        self.species = {s.name: s for s in DEFAULT_SPECIES}
        self.relations: dict[frozenset[str], int] = {}
        for pairs, value in ((DEFAULT_FRIENDS, 1), (DEFAULT_FOES, -1)):
            for pair in pairs:
                self.relations[frozenset(pair)] = value
        self._garden: Garden | None = None
        self.history: list[Garden] = []

    @property
    def garden(self) -> Garden:
        if self._garden is None:
            raise GardenError("no garden yet")
        return self._garden

    def snapshot(self) -> None:
        self.history.append(copy.deepcopy(self.garden))

    def lookup(self, name: str) -> Species:
        try:
            return self.species[name]
        except KeyError:
            raise GardenError(f"unknown species '{name}'") from None

    def problem(self, species: Species, point: Point) -> str | None:
        """Explain why a plant cannot go here, or return None if it can."""
        garden = self.garden
        if point not in garden:
            return f"{point} is outside the garden"
        if point in garden.paths:
            return f"{point} is paved"
        if point in garden.plants:
            return f"{point} already holds {garden.plants[point]}"
        shaded = point in garden.shaded
        if species.sun is Sun.FULL and shaded:
            return f"{species.name} needs sun but {point} is shaded"
        if species.sun is Sun.SHADE and not shaded:
            return f"{species.name} needs shade but {point} is sunny"
        for other, name in garden.plants.items():
            if name == species.name and point.distance(other) < species.spacing:
                return f"too close to the {name} at {other}"
        return None

    def score(self, name: str, point: Point) -> int:
        return sum(
            self.relations.get(frozenset((name, other)), 0)
            for other in self.garden.neighbours(point)
        )

    def cmd_garden(self, width: str, height: str) -> str:
        w, h = int(width), int(height)
        if not (1 <= w <= 60 and 1 <= h <= 40):
            raise GardenError("size must be between 1x1 and 60x40")
        self._garden, self.history = Garden(w, h), []
        return f"new {w}x{h} garden"

    def cmd_path(self, *args: str) -> str:
        cells = self.garden.rectangle(*map(int, args))
        occupied = [p for p in cells if p in self.garden.plants]
        if occupied:
            raise GardenError(f"cannot pave over the plant at {occupied[0]}")
        self.snapshot()
        self.garden.paths.update(cells)
        return f"paved {len(cells)} square(s)"

    def cmd_shade(self, *args: str) -> str:
        cells = self.garden.rectangle(*map(int, args))
        self.snapshot()
        self.garden.shaded.update(cells)
        return f"shaded {len(cells)} square(s)"

    def cmd_plant(self, name: str, x: str, y: str) -> str:
        species = self.lookup(name)
        point = Point(int(y), int(x))
        if reason := self.problem(species, point):
            raise GardenError(reason)
        self.snapshot()
        self.garden.plants[point] = name
        score = self.score(name, point)
        note = "" if score == 0 else f" (companion score {score:+d})"
        return f"planted {name} at {point}{note}"

    def cmd_fill(self, name: str, *args: str) -> str:
        species = self.lookup(name)
        cells = self.garden.rectangle(*map(int, args))
        self.snapshot()
        count = 0
        for point in cells:
            if self.problem(species, point) is None:
                self.garden.plants[point] = name
                count += 1
        return f"filled {count} of {len(cells)} square(s) with {name}"

    def cmd_remove(self, x: str, y: str) -> str:
        point = Point(int(y), int(x))
        if point not in self.garden.plants:
            raise GardenError(f"nothing planted at {point}")
        self.snapshot()
        return f"removed {self.garden.plants.pop(point)} from {point}"

    def cmd_species(self, name: str, symbol: str, sun: str, spacing: str, days: str) -> str:
        if len(symbol) != 1 or symbol in ".#:":
            raise GardenError("symbol must be one character other than . # :")
        if any(s.symbol == symbol and s.name != name for s in self.species.values()):
            raise GardenError(f"symbol '{symbol}' is taken")
        if sun not in {s.value for s in Sun}:
            raise GardenError(f"sun must be full, shade or any, not '{sun}'")
        if int(spacing) < 1 or int(days) < 1:
            raise GardenError("spacing and days must be positive")
        self.species[name] = Species(name, symbol, Sun(sun), int(spacing), int(days))
        return f"defined {name}"

    def relate(self, a: str, b: str, value: int) -> str:
        self.lookup(a)
        self.lookup(b)
        self.relations[frozenset((a, b))] = value
        return f"{a} and {b} are now {'friends' if value > 0 else 'foes'}"

    def cmd_friends(self, a: str, b: str) -> str:
        return self.relate(a, b, 1)

    def cmd_foes(self, a: str, b: str) -> str:
        return self.relate(a, b, -1)

    def cmd_suggest(self, name: str) -> str:
        species = self.lookup(name)
        candidates = [p for p in self.garden.points() if self.problem(species, p) is None]
        if not candidates:
            return f"no room for {name}"
        best = max(candidates, key=lambda p: (self.score(name, p), -p.y, -p.x))
        return f"suggest {name} at {best} (score {self.score(name, best):+d})"

    def cmd_map(self) -> str:
        garden = self.garden
        header = "    " + "".join(str(x % 10) for x in range(1, garden.width + 1))
        rows = [header]
        for y in range(1, garden.height + 1):
            cells = []
            for x in range(1, garden.width + 1):
                point = Point(y, x)
                if point in garden.paths:
                    cells.append("#")
                elif point in garden.plants:
                    cells.append(self.species[garden.plants[point]].symbol)
                else:
                    cells.append(":" if point in garden.shaded else ".")
            rows.append(f"{y:>3} {''.join(cells)}")
        return "\n".join(rows)

    def cmd_legend(self) -> str:
        lines = ["#  path    :  shade    .  open"]
        for s in sorted(self.species.values(), key=lambda s: s.name):
            lines.append(
                f"{s.symbol}  {s.name:<10} sun={s.sun.value:<5} spacing={s.spacing} days={s.days}"
            )
        return "\n".join(lines)

    def cmd_report(self) -> str:
        garden = self.garden
        usable = garden.width * garden.height - len(garden.paths)
        lines = [f"usable squares: {usable}, planted: {len(garden.plants)}"]
        if usable:
            lines[0] += f" ({len(garden.plants) / usable:.0%})"
        for name, count in sorted(Counter(garden.plants.values()).items()):
            lines.append(f"  {name:<10} {count:>3}")
        good, bad = 0, []
        for (p, a), (q, b) in combinations(sorted(garden.plants.items()), 2):
            if p.distance(q) == 1:
                value = self.relations.get(frozenset((a, b)), 0)
                good += value > 0
                if value < 0:
                    bad.append(f"  conflict: {a} {p} next to {b} {q}")
        lines.append(f"friendly pairs: {good}, conflicts: {len(bad)}")
        return "\n".join(lines + bad)

    def cmd_harvest(self) -> str:
        counts = Counter(self.garden.plants.values())
        if not counts:
            return "nothing to harvest"
        order = sorted(counts, key=lambda n: (self.species[n].days, n))
        return "\n".join(
            f"day {self.species[n].days:>3}: {counts[n]} x {n}" for n in order
        )

    def cmd_undo(self) -> str:
        if not self.history:
            raise GardenError("nothing to undo")
        self._garden = self.history.pop()
        return "undone"

    def execute(self, words: list[str]) -> str:
        name, *args = words
        handler = getattr(self, f"cmd_{name}", None)
        if handler is None:
            raise GardenError(f"unknown command '{name}'")
        try:
            return handler(*args)
        except TypeError:
            raise GardenError(f"wrong number of arguments for '{name}'") from None
        except ValueError:
            raise GardenError("expected whole numbers") from None


def main() -> None:
    planner = Planner()
    for number, line in enumerate(sys.stdin, start=1):
        # Only whole lines can be comments, because '#' is also the map's path mark.
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            print(planner.execute(words))
        except GardenError as exc:
            print(f"line {number}: error: {exc}")


if __name__ == "__main__":
    main()
