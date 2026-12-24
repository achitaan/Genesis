"""Follow light on an optical bench that is described on standard input."""

import re
import sys
from collections import deque

MAX_SIZE = 60
MAX_TURNS = 3

NORTH, EAST, SOUTH, WEST = range(4)
DIRECTION_NAMES = ("north", "east", "south", "west")
OFFSETS = ((-1, 0), (0, 1), (1, 0), (0, -1))

COLOURS = "RGB"
MIXTURES = {
    "-": frozenset(),
    "R": frozenset("R"),
    "G": frozenset("G"),
    "B": frozenset("B"),
    "Y": frozenset("RG"),
    "M": frozenset("RB"),
    "C": frozenset("GB"),
    "W": frozenset("RGB"),
}
MIXTURE_LETTERS = {colours: letter for letter, colours in MIXTURES.items()}
WHITE = MIXTURES["W"]

EMPTY = "."
TARGET = "o"
PRISM = "P"
LAMPS = "^>v<"  # in the order of the directions
FILTERS = {"r": "R", "g": "G", "b": "B"}
FIBRES = "123456789"
# Where light goes that travels north, east, south, west.
SLASH = (EAST, NORTH, WEST, SOUTH)
BACKSLASH = (WEST, SOUTH, EAST, NORTH)
REFLECTIONS = {"/": SLASH, "%": SLASH, "\\": BACKSLASH, "&": BACKSLASH}
HALF_MIRRORS = "%&"
PRISM_TURNS = {"R": -1, "G": 0, "B": 1}

TURNED = {
    "/": "\\", "\\": "/", "%": "&", "&": "%",
    "^": ">", ">": "v", "v": "<", "<": "^",
}
PIECE_NAMES = {
    "X": "wall", "/": "mirror", "\\": "mirror", "%": "half mirror",
    "&": "half mirror", PRISM: "prism", TARGET: "target",
    **dict.fromkeys(FILTERS, "filter"),
    **dict.fromkeys(LAMPS, "lamp"),
    **dict.fromkeys(FIBRES, "fibre"),
}
MOVABLE_PIECES = {EMPTY, *PIECE_NAMES} - set(FIBRES)
ALL_PIECES = {EMPTY, *PIECE_NAMES}


class BenchError(Exception):
    """An error to report for the current command."""


def cell_text(cell):
    return f"{cell[0] + 1},{cell[1] + 1}"


# --- The bench ---------------------------------------------------------------


class Bench:
    """The pieces and what the targets want.  Cells are pairs counted from 0."""

    def __init__(self, rows):
        if (not 1 <= len(rows) <= MAX_SIZE
                or not 1 <= len(rows[0]) <= MAX_SIZE
                or any(len(row) != len(rows[0]) for row in rows)
                or not ALL_PIECES.issuperset("".join(rows))):
            raise BenchError("bad bench")
        self.grid = [list(row) for row in rows]
        self.height = len(rows)
        self.width = len(rows[0])
        self.wants = {cell: WHITE for cell in self.cells_with(TARGET)}
        self.other_ends = self._join_fibres()

    def _join_fibres(self):
        other_ends = {}
        for digit in FIBRES:
            ends = self.cells_with(digit)
            if not ends:
                continue
            if len(ends) != 2:
                raise BenchError(f"fibre {digit} needs two ends")
            first, second = ends
            other_ends[first] = second
            other_ends[second] = first
        return other_ends

    def __contains__(self, cell):
        return 0 <= cell[0] < self.height and 0 <= cell[1] < self.width

    def piece(self, cell):
        return self.grid[cell[0]][cell[1]]

    def cells_with(self, pieces):
        """The cells with one of these pieces, in reading order."""
        return [
            (row, column)
            for row, line in enumerate(self.grid)
            for column, piece in enumerate(line)
            if piece in pieces
        ]

    def replace(self, cell, piece, want=None):
        """Put a piece into a cell; a target wants the given mixture."""
        self.grid[cell[0]][cell[1]] = piece
        if piece == TARGET:
            self.wants[cell] = want
        else:
            self.wants.pop(cell, None)

    def run(self, cell, direction, colour):
        """Follow light that leaves a cell up to the next piece that matters.

        Returns the cells passed through and the cell with that piece, or None
        in its place if the light leaves the bench.
        """
        row_step, column_step = OFFSETS[direction]
        row, column = cell
        passed = []
        while True:
            row += row_step
            column += column_step
            if not (0 <= row < self.height and 0 <= column < self.width):
                return passed, None
            piece = self.grid[row][column]
            if piece != EMPTY and FILTERS.get(piece) != colour:
                return passed, (row, column)
            passed.append((row, column))

    def leaving(self, cell, direction, colour):
        """Where light goes on that arrives in a cell with a piece: a list of
        pairs (cell, direction)."""
        piece = self.piece(cell)
        if piece in REFLECTIONS:
            reflected = (cell, REFLECTIONS[piece][direction])
            if piece in HALF_MIRRORS:
                return [(cell, direction), reflected]
            return [reflected]
        if piece == PRISM:
            return [(cell, (direction + PRISM_TURNS[colour]) % 4)]
        if piece in FIBRES:
            return [(self.other_ends[cell], direction)]
        return []

    def lamp_starts(self):
        return [(cell, LAMPS.index(self.piece(cell))) for cell in self.cells_with(LAMPS)]

    def follow(self, starts, colour):
        """Follow light of one colour from (cell, direction) pairs.

        Yields (cell, direction, passed cells, end cell) for every run, first
        come first served.
        """
        waiting = deque(starts)
        known = set(waiting)
        while waiting:
            cell, direction = waiting.popleft()
            passed, end = self.run(cell, direction, colour)
            yield cell, direction, passed, end
            if end is None:
                continue
            for start in self.leaving(end, direction, colour):
                if start not in known:
                    known.add(start)
                    waiting.append(start)


class Light:
    """All light on a bench."""

    def __init__(self, bench):
        self.colours = {}  # empty cell: set of colours that pass through
        self.axes = {}  # empty cell: {0} north-south, {1} east-west, or both
        self.received = {target: set() for target in bench.wants}
        starts = bench.lamp_starts()
        for colour in COLOURS:
            for _, direction, passed, end in bench.follow(starts, colour):
                for cell in passed:
                    if bench.piece(cell) == EMPTY:
                        self.colours.setdefault(cell, set()).add(colour)
                        self.axes.setdefault(cell, set()).add(direction % 2)
                if end in self.received:
                    self.received[end].add(colour)


# --- Solving -----------------------------------------------------------------


class Solver:
    """Finds the least set of mirrors to turn so that all targets are right.

    The search adds one mirror at a time to a set of turned ones.  Take a
    target that gets a wrong colour with the present set.  If the colour is
    too much, one mirror on the present way of the light must be turned.  If
    it is missing, then on its way in the solution the first mirror still to
    be turned is lit already, and from the last one the target can be reached
    already.  So only few mirrors must be tried, and no solution is missed.
    """

    def __init__(self, bench):
        self.bench = bench
        self.mirrors = set(bench.cells_with(REFLECTIONS))
        self.starts = bench.lamp_starts()
        self.landings = {}  # memory of _landing
        self.visited = set()
        self.solutions = []

    def solve(self, max_turns):
        """Return the cells to turn in reading order, or None."""
        nothing = frozenset()
        lit = {colour: self._arrivals(nothing, colour) for colour in COLOURS}
        for turns in range(max_turns + 1):
            self.visited.clear()
            self._search(nothing, lit, turns)
            if self.solutions:
                return min(self.solutions)
        return None

    def _search(self, turned, lit, turns_left):
        if turned in self.visited:
            return
        self.visited.add(turned)
        faults = self._faults(lit)
        if not faults:
            self.solutions.append(sorted(turned))
            return
        if turns_left == 0:
            return
        if turns_left == 1:
            candidates = self._last_candidates(turned, lit, faults)
        else:
            candidates = self._candidates(turned, lit, faults)
        for mirror in candidates:
            now_turned = turned | {mirror}
            now_lit = {
                colour: self._arrivals(now_turned, colour)
                if self._is_lit(mirror, arrivals) else arrivals
                for colour, arrivals in lit.items()
            }
            self._search(now_turned, now_lit, turns_left - 1)

    def _faults(self, lit):
        """The (target, colour, whether it is missing) that are wrong."""
        return [
            (target, colour, colour in want)
            for target, want in self.bench.wants.items()
            for colour in COLOURS
            if self._is_lit(target, lit[colour]) != (colour in want)
        ]

    @staticmethod
    def _is_lit(cell, arrivals):
        return any((cell, direction) in arrivals for direction in range(4))

    def _candidates(self, turned, lit, faults):
        """Mirrors of which at least one must be turned."""
        choices = []
        for target, colour, missing in faults:
            if missing:
                choices.append(self._lit_mirrors(lit[colour]) - turned)
                choices.append(self._mirrors_before(target, turned, colour) - turned)
            else:
                choices.append(self._mirrors_on_way(target, lit[colour], turned))
        return min(choices, key=len)

    def _last_candidates(self, turned, lit, faults):
        """Mirrors that could mend all faults alone."""
        candidates = self.mirrors - turned
        # Too much light is the cheapest and strictest test, so it comes first.
        for target, colour, missing in sorted(faults, key=lambda fault: fault[2]):
            if missing:
                candidates &= self._lit_mirrors(lit[colour])
                if candidates:
                    candidates &= self._mirrors_before(target, turned, colour)
            else:
                candidates &= self._mirrors_on_way(target, lit[colour], turned)
            if not candidates:
                break
        return candidates

    def _lit_mirrors(self, arrivals):
        return {cell for cell, _ in arrivals if cell in self.mirrors}

    def _landing(self, cell, direction, colour):
        key = (cell, direction, colour)
        if key not in self.landings:
            self.landings[key] = self.bench.run(cell, direction, colour)[1]
        return self.landings[key]

    def _reflection(self, cell, turned):
        piece = self.bench.piece(cell)
        return REFLECTIONS[TURNED[piece] if cell in turned else piece]

    def _arrivals(self, turned, colour):
        """Follow one colour from all lamps.

        Returns a dict from each (cell, direction) in which light arrives at a
        piece to the arrival before it, or None if it comes from a lamp.
        """
        arrivals = {}
        waiting = deque((start, None) for start in self.starts)
        while waiting:
            (cell, direction), previous = waiting.popleft()
            end = self._landing(cell, direction, colour)
            arrival = (end, direction)
            if end is None or arrival in arrivals:
                continue
            arrivals[arrival] = previous
            if end in self.mirrors:
                waiting.append(
                    ((end, self._reflection(end, turned)[direction]), arrival))
                if self.bench.piece(end) in HALF_MIRRORS:
                    waiting.append((arrival, arrival))
            else:
                for start in self.bench.leaving(end, direction, colour):
                    waiting.append((start, arrival))
        return arrivals

    def _mirrors_on_way(self, target, arrivals, turned):
        """Mirrors not yet turned that reflect the light on one way from a lamp
        to the target."""
        arrival = next(
            (target, direction) for direction in range(4)
            if (target, direction) in arrivals)
        mirrors = set()
        while (previous := arrivals[arrival]) is not None:
            # At a half mirror, light that goes straight on does not matter.
            if previous[0] in self.mirrors and previous[1] != arrival[1]:
                mirrors.add(previous[0])
            arrival = previous
        return mirrors - turned

    def _mirrors_before(self, target, turned, colour):
        """Mirrors from which light can reach the target in some direction."""
        mirrors = set()
        waiting = [(target, direction) for direction in range(4)]
        known = set(waiting)
        while waiting:
            cell, direction = waiting.pop()
            # Light arriving here in this direction has left the next piece
            # that is found by going backwards.
            source = self._landing(cell, (direction + 2) % 4, colour)
            if source is None:
                continue
            if source in self.mirrors:
                mirrors.add(source)
            for arrival in self._arrivals_for(source, direction, turned, colour):
                if arrival not in known:
                    known.add(arrival)
                    waiting.append(arrival)
        return mirrors

    def _arrivals_for(self, cell, direction, turned, colour):
        """The arrivals that make light leave a cell in this direction."""
        piece = self.bench.piece(cell)
        if piece in REFLECTIONS:
            # A reflection is its own inverse.
            reflected = (cell, self._reflection(cell, turned)[direction])
            if piece in HALF_MIRRORS:
                return [(cell, direction), reflected]
            return [reflected]
        if piece == PRISM:
            return [(cell, (direction - PRISM_TURNS[colour]) % 4)]
        if piece in FIBRES:
            return [(self.bench.other_ends[cell], direction)]
        return []


# --- Commands ----------------------------------------------------------------


def number_field(low, high):
    """Return a parser for fields with a number in this range."""

    def parse(field):
        if not re.fullmatch("[0-9]+", field) or not low <= int(field) <= high:
            raise BenchError(f"bad field {field}")
        return int(field)

    return parse


def choice_field(choices):
    """Return a parser for fields with one of these words."""

    def parse(field):
        if field not in choices:
            raise BenchError(f"bad field {field}")
        return field

    return parse


COORDINATE = number_field(1, MAX_SIZE)


class Laboratory:
    """Holds the current bench and carries out the commands."""

    def __init__(self):
        self.bench = None
        self.history = []  # (cell, piece, want) before each change
        # command: (method, parsers of the fields)
        self.commands = {
            "put": (self.put, (choice_field(MOVABLE_PIECES), COORDINATE, COORDINATE)),
            "turn": (self.turn, (COORDINATE, COORDINATE)),
            "want": (self.want, (COORDINATE, COORDINATE, choice_field(MIXTURES))),
            "undo": (self.undo, ()),
            "show": (self.show, ()),
            "light": (self.light, ()),
            "cells": (self.cells, ()),
            "targets": (self.targets, ()),
            "follow": (self.follow, (COORDINATE, COORDINATE, choice_field(COLOURS))),
            "solve": (self.solve, (number_field(0, MAX_TURNS),)),
        }

    def set_bench(self, header, block, has_end):
        if len(header) != 1:
            raise BenchError("wrong number of fields")
        if not has_end:
            raise BenchError("missing end")
        self.bench = Bench([line.strip() for line in block])
        self.history = []

    def execute(self, fields):
        """Carry out a single-line command and return its output lines."""
        if fields[0] not in self.commands:
            raise BenchError(f"unknown command {fields[0]}")
        method, parsers = self.commands[fields[0]]
        if len(fields) != len(parsers) + 1:
            raise BenchError("wrong number of fields")
        arguments = [parse(field) for parse, field in zip(parsers, fields[1:])]
        if self.bench is None:
            raise BenchError("no bench")
        return method(*arguments) or []

    def _cell(self, row, column):
        cell = (row - 1, column - 1)
        if cell not in self.bench:
            raise BenchError(f"{row},{column} is outside the bench")
        return cell

    def _change(self, cell, piece, want=None):
        self.history.append((cell, self.bench.piece(cell), self.bench.wants.get(cell)))
        self.bench.replace(cell, piece, want)

    def put(self, piece, row, column):
        cell = self._cell(row, column)
        if self.bench.piece(cell) in FIBRES:
            raise BenchError(f"{cell_text(cell)} is a fibre")
        self._change(cell, piece, WHITE)

    def turn(self, row, column):
        cell = self._cell(row, column)
        piece = self.bench.piece(cell)
        if piece not in TURNED:
            raise BenchError(f"{cell_text(cell)} cannot be turned")
        self._change(cell, TURNED[piece])

    def want(self, row, column, letter):
        cell = self._cell(row, column)
        if self.bench.piece(cell) != TARGET:
            raise BenchError(f"{cell_text(cell)} is not a target")
        self._change(cell, TARGET, MIXTURES[letter])

    def undo(self):
        if not self.history:
            raise BenchError("nothing to undo")
        self.bench.replace(*self.history.pop())

    def show(self):
        return ["".join(line) for line in self.bench.grid]

    def light(self):
        picture = [list(line) for line in self.bench.grid]
        for (row, column), colours in Light(self.bench).colours.items():
            picture[row][column] = MIXTURE_LETTERS[frozenset(colours)]
        return ["".join(line) for line in picture]

    def cells(self):
        axes = Light(self.bench).axes
        lit = len(axes)
        dark = len(self.bench.cells_with(EMPTY)) - lit
        crossed = sum(1 for used in axes.values() if len(used) == 2)
        return [f"{lit} lit, {dark} dark, {crossed} crossed"]

    def targets(self):
        lines = []
        received = Light(self.bench).received
        right = 0
        for cell in sorted(received):
            gets, wants = frozenset(received[cell]), self.bench.wants[cell]
            line = (f"{cell_text(cell)}: gets {MIXTURE_LETTERS[gets]}, "
                    f"wants {MIXTURE_LETTERS[wants]}")
            if gets == wants:
                line += " - ok"
                right += 1
            lines.append(line)
        lines.append(f"{right} of {len(received)} ok")
        return lines

    def follow(self, row, column, hue):
        lamp = self._cell(row, column)
        if self.bench.piece(lamp) not in LAMPS:
            raise BenchError(f"{cell_text(lamp)} is not a lamp")
        start = (lamp, LAMPS.index(self.bench.piece(lamp)))
        lines = []
        for cell, direction, passed, end in self.bench.follow([start], hue):
            if end is None:
                ending = "out"
            else:
                ending = f"{PIECE_NAMES[self.bench.piece(end)]} at {cell_text(end)}"
            lines.append(f"{cell_text(cell)} {DIRECTION_NAMES[direction]}: "
                         f"{len(passed)} cells, {ending}")
        return lines

    def solve(self, max_turns):
        solution = Solver(self.bench).solve(max_turns)
        if solution is None:
            return [f"no way with {max_turns} turns"]
        if not solution:
            return ["nothing to turn"]
        return ["turn " + " ".join(map(cell_text, solution))]


def run(text):
    """Carry out all commands of the input and yield the output lines."""
    lines = [
        (number, line)
        for number, line in enumerate(text.split("\n"), 1)
        if line.strip() and not line.lstrip().startswith("#")
    ]
    laboratory = Laboratory()
    index = 0
    while index < len(lines):
        number, line = lines[index]
        fields = line.split()
        index += 1
        try:
            if fields[0] == "bench":
                end = index
                while end < len(lines) and lines[end][1].strip() != "end":
                    end += 1
                block = [row for _, row in lines[index:end]]
                index = end + 1
                laboratory.set_bench(fields, block, end < len(lines))
            else:
                yield from laboratory.execute(fields)
        except BenchError as error:
            yield f"line {number}: {error}"


def main():
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
