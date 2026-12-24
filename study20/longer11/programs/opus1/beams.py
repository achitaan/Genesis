"""Follow light on an optical bench; the bench and commands come from standard input."""

import re
import sys
from collections import deque
from dataclasses import dataclass

MAX_SIZE = 60
MAX_TURNS = 3

# Directions are numbered clockwise, so that +1 is a turn to the right.
NORTH, EAST, SOUTH, WEST = range(4)
DIRECTION_NAMES = ("north", "east", "south", "west")
STEPS = ((-1, 0), (0, 1), (1, 0), (0, -1))

# Mixtures are sets of colours, stored as sums of these bits.
RED, GREEN, BLUE = COLOURS = (1, 2, 4)
WHITE = RED | GREEN | BLUE
MIXTURE_LETTERS = "-RGYBMCW"  # indexed by mixture
HUES = {"R": RED, "G": GREEN, "B": BLUE}

FILTERS = {"r": RED, "g": GREEN, "b": BLUE}
LAMPS = "^>v<"  # indexed by direction
FIBRES = "123456789"
SINGLE_PIECES = "./\\%&XPorgb" + LAMPS  # all but the fibres
TURNED = {"/": "\\", "\\": "/", "%": "&", "&": "%"}
TURNED_LAMPS = dict(zip(LAMPS, LAMPS[1:] + LAMPS[0]))

PIECE_NAMES = {
    "X": "wall",
    "/": "mirror",
    "\\": "mirror",
    "%": "half mirror",
    "&": "half mirror",
    "P": "prism",
    "o": "target",
    **dict.fromkeys(FILTERS, "filter"),
    **dict.fromkeys(FIBRES, "fibre"),
    **dict.fromkeys(LAMPS, "lamp"),
}


class BenchError(Exception):
    """An error for the user."""


def cell_name(cell):
    row, column = cell
    return f"{row + 1},{column + 1}"


def leaving_directions(piece, direction, colour):
    """The directions in which light goes on after arriving at a piece.

    This is for pieces that end a run; filters that let the colour pass do not.
    """
    if piece in "/\\":
        return (reflect(piece, direction),)
    if piece in "%&":
        return (direction, reflect(piece, direction))
    if piece == "P":
        return ((direction + {RED: -1, GREEN: 0, BLUE: 1}[colour]) % 4,)
    if piece in FIBRES:
        return (direction,)
    return ()


def reflect(piece, direction):
    """Where a mirror or half mirror sends light of this direction."""
    return direction ^ 1 if piece in "/%" else 3 - direction


# ---------------------------------------------------------------- the bench


class Bench:
    """The pieces and what the targets want. Cells are (row, column) from 0."""

    def __init__(self, rows):
        self.height = len(rows)
        self.width = len(rows[0])
        self.pieces = {
            (r, c): piece for r, row in enumerate(rows) for c, piece in enumerate(row)
        }
        self.wants = {
            cell: WHITE for cell, piece in self.pieces.items() if piece == "o"
        }
        self._fibre_ends = {}
        for digit in FIBRES:
            ends = [cell for cell, piece in self.pieces.items() if piece == digit]
            if len(ends) not in (0, 2):
                raise BenchError(f"fibre {digit} needs two ends")
            if ends:
                first, second = ends
                self._fibre_ends[first] = second
                self._fibre_ends[second] = first

    def rows(self, overlay=None):
        """The bench as text; `overlay` maps cells to other characters."""
        shown = {**self.pieces, **(overlay or {})}
        return [
            "".join(shown[r, c] for c in range(self.width)) for r in range(self.height)
        ]

    def lamps(self):
        """(cell, direction) of every lamp."""
        return [
            (cell, LAMPS.index(piece))
            for cell, piece in self.pieces.items()
            if piece in LAMPS
        ]

    def run(self, start, colour):
        """Follow light from a (cell, direction) to the next piece that matters.

        Returns the cells passed through and the cell of the piece that ends the
        run, which is None if the light leaves the bench.
        """
        (row, column), direction = start
        row_step, column_step = STEPS[direction]
        passed = []
        while True:
            row += row_step
            column += column_step
            cell = (row, column)
            piece = self.pieces.get(cell)
            if piece is None:
                return passed, None
            if piece != "." and FILTERS.get(piece) != colour:
                return passed, cell
            passed.append(cell)

    def other_end(self, cell):
        """The other end of the fibre in this cell; without a fibre, the cell itself."""
        return self._fibre_ends.get(cell, cell)

    def continuations(self, cell, direction, colour, turned=()):
        """The runs, as (cell, direction), that begin when light arrives at a cell.

        `turned` holds the cells of mirrors that count as turned.
        """
        piece = self.pieces[cell]
        if cell in turned:
            piece = TURNED[piece]
        source = self.other_end(cell)
        return [
            (source, leaving)
            for leaving in leaving_directions(piece, direction, colour)
        ]

    def trace(self, starts, colour):
        """Yield every run that light of a colour makes, breadth first, once each.

        Each run comes as (start, cells passed, end cell or None).
        """
        waiting = deque(starts)
        known = set(waiting)
        while waiting:
            start = waiting.popleft()
            passed, end = self.run(start, colour)
            yield start, passed, end
            if end is None:
                continue
            for following in self.continuations(end, start[1], colour):
                if following not in known:
                    known.add(following)
                    waiting.append(following)


class Illumination:
    """What the light of all lamps does on a bench."""

    def __init__(self, bench):
        self.received = dict.fromkeys(bench.wants, 0)  # target -> mixture
        self.passing = {}  # cell with "." -> mixture
        self.crossed = set()  # cells with light both along rows and columns
        axes = {}
        lamps = bench.lamps()
        for colour in COLOURS:
            for (_, direction), passed, end in bench.trace(lamps, colour):
                for cell in passed:
                    if bench.pieces[cell] != ".":
                        continue
                    self.passing[cell] = self.passing.get(cell, 0) | colour
                    if axes.setdefault(cell, direction % 2) != direction % 2:
                        self.crossed.add(cell)
                if end in self.received:
                    self.received[end] |= colour


# ---------------------------------------------------------------- solving


class LightGraph:
    """The bench reduced to runs, for tracing it quickly with mirrors turned.

    Runs are identified by their start, a (cell, direction). Turning mirrors
    changes which run follows on which, but never where a run ends.
    """

    def __init__(self, bench):
        self.bench = bench
        self.lamps = bench.lamps()
        self._ends = {colour: {} for colour in COLOURS}
        # colour -> cell -> starts of all the runs that could end there
        self._arrivals = {colour: {} for colour in COLOURS}
        sources = [
            (cell, direction)
            for cell, piece in bench.pieces.items()
            if piece in PIECE_NAMES and piece not in "Xo" and piece not in FILTERS
            for direction in range(4)
            if piece not in LAMPS or LAMPS[direction] == piece
        ]
        for colour in COLOURS:
            for start in sources:
                _, end = bench.run(start, colour)
                self._ends[colour][start] = end
                if end is not None:
                    self._arrivals[colour].setdefault(end, []).append(start)

    def forward(self, colour, turned):
        """All lit runs, each mapped to the run it was first reached from."""
        ends = self._ends[colour]
        origins = dict.fromkeys(self.lamps)
        waiting = list(origins)
        for start in waiting:  # grows while it is worked off
            end = ends[start]
            if end is None:
                continue
            for following in self.bench.continuations(end, start[1], colour, turned):
                if following not in origins:
                    origins[following] = start
                    waiting.append(following)
        return origins

    def backward(self, target, colour, turned):
        """All runs from which light would get to the target."""
        arrivals = self._arrivals[colour]
        waiting = list(arrivals.get(target, ()))
        found = set(waiting)
        for start in waiting:  # grows while it is worked off
            source, _ = start
            end = self.bench.other_end(source)
            for earlier in arrivals.get(end, ()):
                if earlier not in found and start in self.bench.continuations(
                    end, earlier[1], colour, turned
                ):
                    found.add(earlier)
                    waiting.append(earlier)
        return found

    def end(self, start, colour):
        return self._ends[colour][start]


class Solver:
    """Finds the fewest mirrors to turn so that every target gets what it wants.

    The search turns one mirror after the other. At each step it takes something
    that is still wrong at a target and tries only mirrors of which at least one
    must be turned to put that right:
      - for a colour too many, the mirrors that reflect it on one way to the target
      - for a colour missing, the way to be made must leave the present light at
        some mirror, and must join the ways that lead to the target at some mirror.
        For the last turn these are the same mirror.
    So no solution with the least number of turns is missed.
    """

    def __init__(self, bench):
        self.wants = bench.wants
        self.pieces = bench.pieces
        self.graph = LightGraph(bench)

    def solve(self, most):
        """The cells to turn in reading order, or None if `most` are not enough."""
        for count in range(most + 1):
            solutions = self._solutions(count)
            if solutions:
                return min(sorted(turned) for turned in solutions)
        return None

    def _solutions(self, count):
        """All solutions with `count` turns, if there is none with fewer."""
        level = {frozenset()}
        for remaining in range(count, 0, -1):
            level = {
                turned | {cell}
                for turned in level
                for cell in self._candidates(turned, remaining)
            }
        return [turned for turned in level if self._is_solved(turned)]

    def _is_solved(self, turned):
        return not any(
            missing or extra for _, _, missing, extra in self._differences(turned)
        )

    def _differences(self, turned):
        """Yield (colour, lit runs, targets lacking it, targets with it unwanted)."""
        for colour in COLOURS:
            lit = self.graph.forward(colour, turned)
            reached = {self.graph.end(start, colour) for start in lit}
            wanting = {cell for cell, want in self.wants.items() if want & colour}
            extra = (reached & self.wants.keys()) - wanting
            yield colour, lit, wanting - reached, extra

    def _candidates(self, turned, remaining):
        """Mirrors of which at least one is in every solution that extends `turned`."""
        smallest = None
        for colour, lit, missing, extra in self._differences(turned):
            choices = [self._on_way(lit, target, colour, turned) for target in extra]
            if missing:
                openings = self._openings(lit, colour, turned)
                for target in missing:
                    ways = self.graph.backward(target, colour, turned)
                    choices += [openings, self._mirrors_before(ways, turned)]
            for cells in choices:
                if smallest is None:
                    smallest = cells
                elif remaining == 1:
                    smallest = smallest & cells  # one turn must put all right
                elif len(cells) < len(smallest):
                    smallest = cells
                if not smallest:
                    return smallest
        return smallest or set()

    def _can_turn(self, cell, turned):
        return cell not in turned and self.pieces.get(cell) in TURNED

    def _on_way(self, lit, target, colour, turned):
        """The mirrors that reflect the light on one way from a lamp to the target."""
        start = next(run for run in lit if self.graph.end(run, colour) == target)
        cells = set()
        while (origin := lit[start]) is not None:
            cell, direction = start
            if direction != origin[1] and self._can_turn(cell, turned):
                cells.add(cell)
            start = origin
        return cells

    def _openings(self, lit, colour, turned):
        """The mirrors that would send light on a new run if they were turned."""
        openings = set()
        for start in lit:
            cell = self.graph.end(start, colour)
            if self._can_turn(cell, turned):
                new = (cell, reflect(TURNED[self.pieces[cell]], start[1]))
                if new not in lit:
                    openings.add(cell)
        return openings

    def _mirrors_before(self, ways, turned):
        """The mirrors at which light could join these ways if they were turned."""
        return {cell for cell, _ in ways if self._can_turn(cell, turned)}


# ---------------------------------------------------------------- commands


@dataclass(frozen=True)
class Field:
    """A kind of command field: which texts are good and what they mean."""

    accepts: object
    convert: object

    def parse(self, text):
        if not self.accepts(text):
            raise BenchError(f"bad field {text}")
        return self.convert(text)


def number_field(low, high):
    return Field(
        lambda text: re.fullmatch("[0-9]+", text) and low <= int(text) <= high, int
    )


def letter_field(letters, convert):
    return Field(lambda text: len(text) == 1 and text in letters, convert)


POSITION = number_field(1, MAX_SIZE)
PIECE = letter_field(SINGLE_PIECES, str)
MIXTURE = letter_field(MIXTURE_LETTERS, MIXTURE_LETTERS.index)
HUE = letter_field(HUES, HUES.get)
TURNS = number_field(0, MAX_TURNS)


class Workbench:
    """The current bench with its history, and the commands."""

    def __init__(self):
        self.bench = None
        self.history = []  # (cell, piece, wanted mixture or None) before each change
        # command -> (method, kinds of its fields)
        self.commands = {
            "put": (self.put, (PIECE, POSITION, POSITION)),
            "turn": (self.turn, (POSITION, POSITION)),
            "want": (self.want, (POSITION, POSITION, MIXTURE)),
            "undo": (self.undo, ()),
            "show": (self.show, ()),
            "light": (self.light, ()),
            "cells": (self.cells, ()),
            "targets": (self.targets, ()),
            "follow": (self.follow, (POSITION, POSITION, HUE)),
            "solve": (self.solve, (TURNS,)),
        }

    def run(self, text):
        """Execute the whole input and yield the lines of the output."""
        lines = (
            (number, line.split())
            for number, line in enumerate(text.split("\n"), 1)
            if line.strip() and not line.lstrip().startswith("#")
        )
        for number, fields in lines:
            try:
                if fields[0] == "bench":
                    self._read_bench(fields, lines)
                else:
                    yield from self._execute(*fields)
            except BenchError as error:
                yield f"line {number}: {error}"

    def _read_bench(self, header, following):
        block = []
        ended = False
        for _, fields in following:
            if fields == ["end"]:
                ended = True
                break
            block.append(fields)
        if len(header) != 1:
            raise BenchError("wrong number of fields")
        if not ended:
            raise BenchError("missing end")
        rows = [fields[0] for fields in block]
        if (
            not 1 <= len(rows) <= MAX_SIZE
            or any(len(fields) != 1 for fields in block)
            or len({len(row) for row in rows}) != 1
            or len(rows[0]) > MAX_SIZE
            or not set("".join(rows)) <= set(SINGLE_PIECES + FIBRES)
        ):
            raise BenchError("bad bench")
        self.bench = Bench(rows)
        self.history = []

    def _execute(self, word, *texts):
        if word not in self.commands:
            raise BenchError(f"unknown command {word}")
        method, kinds = self.commands[word]
        if len(texts) != len(kinds):
            raise BenchError("wrong number of fields")
        arguments = [kind.parse(text) for kind, text in zip(kinds, texts)]
        if self.bench is None:
            raise BenchError("no bench")
        return method(*arguments) or []

    def _cell(self, row, column):
        cell = (row - 1, column - 1)
        if cell not in self.bench.pieces:
            raise BenchError(f"{row},{column} is outside the bench")
        return cell

    def _change(self, cell, piece, want):
        """Set a piece and, for a target, what it wants; remember the old state."""
        self.history.append(
            (cell, self.bench.pieces[cell], self.bench.wants.get(cell))
        )
        self._set(cell, piece, want)

    def _set(self, cell, piece, want):
        self.bench.pieces[cell] = piece
        if want is None:
            self.bench.wants.pop(cell, None)
        else:
            self.bench.wants[cell] = want

    def put(self, piece, row, column):
        cell = self._cell(row, column)
        if self.bench.pieces[cell] in FIBRES:
            raise BenchError(f"{cell_name(cell)} is a fibre")
        self._change(cell, piece, WHITE if piece == "o" else None)

    def turn(self, row, column):
        cell = self._cell(row, column)
        piece = self.bench.pieces[cell]
        turned = TURNED.get(piece) or TURNED_LAMPS.get(piece)
        if turned is None:
            raise BenchError(f"{cell_name(cell)} cannot be turned")
        self._change(cell, turned, None)

    def want(self, row, column, mixture):
        cell = self._cell(row, column)
        if self.bench.pieces[cell] != "o":
            raise BenchError(f"{cell_name(cell)} is not a target")
        self._change(cell, "o", mixture)

    def undo(self):
        if not self.history:
            raise BenchError("nothing to undo")
        self._set(*self.history.pop())

    def show(self):
        return self.bench.rows()

    def light(self):
        passing = Illumination(self.bench).passing
        return self.bench.rows(
            {cell: MIXTURE_LETTERS[mixture] for cell, mixture in passing.items()}
        )

    def cells(self):
        light = Illumination(self.bench)
        empty = sum(piece == "." for piece in self.bench.pieces.values())
        lit = len(light.passing)
        return [f"{lit} lit, {empty - lit} dark, {len(light.crossed)} crossed"]

    def targets(self):
        received = Illumination(self.bench).received
        lines = []
        satisfied = 0
        for cell, want in sorted(self.bench.wants.items()):
            line = (
                f"{cell_name(cell)}: gets {MIXTURE_LETTERS[received[cell]]}, "
                f"wants {MIXTURE_LETTERS[want]}"
            )
            if received[cell] == want:
                satisfied += 1
                line += " - ok"
            lines.append(line)
        return [*lines, f"{satisfied} of {len(lines)} ok"]

    def follow(self, row, column, colour):
        lamp = self._cell(row, column)
        piece = self.bench.pieces[lamp]
        if piece not in LAMPS:
            raise BenchError(f"{cell_name(lamp)} is not a lamp")
        lines = []
        runs = self.bench.trace([(lamp, LAMPS.index(piece))], colour)
        for (cell, direction), passed, end in runs:
            if end is None:
                goal = "out"
            else:
                goal = f"{PIECE_NAMES[self.bench.pieces[end]]} at {cell_name(end)}"
            lines.append(
                f"{cell_name(cell)} {DIRECTION_NAMES[direction]}: "
                f"{len(passed)} cells, {goal}"
            )
        return lines

    def solve(self, most):
        cells = Solver(self.bench).solve(most)
        if cells is None:
            return [f"no way with {most} turns"]
        if not cells:
            return ["nothing to turn"]
        return ["turn " + " ".join(map(cell_name, cells))]


def main():
    for line in Workbench().run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
