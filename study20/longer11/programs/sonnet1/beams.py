#!/usr/bin/env python3
"""Follow light on an optical bench described on standard input."""
import re
import sys
from collections import deque
from dataclasses import dataclass

MAX_SIZE = 60
MAX_TURNS = 3

NORTH, EAST, SOUTH, WEST = range(4)
DIRECTIONS = ("north", "east", "south", "west")
STEPS = ((-1, 0), (0, 1), (1, 0), (0, -1))

RED, GREEN, BLUE = 1, 2, 4
HUES = {"R": RED, "G": GREEN, "B": BLUE}
MIXTURES = "-RGYBMCW"  # indexed by the bit mask of the colours
WHITE = RED | GREEN | BLUE

# New direction by old direction.
MIRRORS = {
    "/": (EAST, NORTH, WEST, SOUTH),
    "\\": (WEST, SOUTH, EAST, NORTH),
}
HALF_MIRRORS = {"%": "/", "&": "\\"}
FILTERS = {"r": RED, "g": GREEN, "b": BLUE}
LAMPS = {"^": NORTH, ">": EAST, "v": SOUTH, "<": WEST}
TURNED = {"/": "\\", "\\": "/", "%": "&", "&": "%",
          "^": ">", ">": "v", "v": "<", "<": "^"}
TURNABLE_MIRRORS = frozenset("/\\%&")
PIECES = frozenset(".X/\\%&rgbP^>v<o")
DIGITS = frozenset("123456789")
PIECE_NAMES = {
    "X": "wall", "/": "mirror", "\\": "mirror", "%": "half mirror",
    "&": "half mirror", "P": "prism", "o": "target",
    **{c: "filter" for c in FILTERS},
    **{c: "lamp" for c in LAMPS},
    **{c: "fibre" for c in DIGITS},
}


class CommandError(Exception):
    """A command failed; the message is printed with its line number."""


def cell_text(cell):
    return f"{cell[0] + 1},{cell[1] + 1}"


@dataclass
class Run:
    """A straight stretch of light leaving a cell."""

    passed: list  # cells gone through
    end: tuple  # cell of the piece that was reached, or None for "out"
    following: list  # (cell, direction) of the runs that begin there


class Bench:
    def __init__(self, rows):
        self.grid = [list(row) for row in rows]
        self.height = len(rows)
        self.width = len(rows[0])
        ends = {}
        for cell in self.cells():
            if self.piece(cell) in DIGITS:
                ends.setdefault(self.piece(cell), []).append(cell)
        self.fibre_ends = {}
        for first, second in ends.values():
            self.fibre_ends[first] = second
            self.fibre_ends[second] = first
        self.wants = {
            c: WHITE for c in self.cells() if self.piece(c) == "o"}
        self.lamps = [c for c in self.cells() if self.piece(c) in LAMPS]

    def cells(self):
        return ((r, c) for r in range(self.height) for c in range(self.width))

    def piece(self, cell):
        return self.grid[cell[0]][cell[1]]

    def contains(self, cell):
        return 0 <= cell[0] < self.height and 0 <= cell[1] < self.width

    def set_piece(self, cell, piece, want):
        """Change a cell (never a fibre end); `want` applies to targets."""
        self.grid[cell[0]][cell[1]] = piece
        if piece == "o":
            self.wants[cell] = want
        else:
            self.wants.pop(cell, None)
        lamps = set(self.lamps) - {cell}
        if piece in LAMPS:
            lamps.add(cell)
        self.lamps = sorted(lamps)

    # -- light

    def run_from(self, cell, direction, colour):
        passed = []
        dr, dc = STEPS[direction]
        r, c = cell[0] + dr, cell[1] + dc
        while 0 <= r < self.height and 0 <= c < self.width:
            piece = self.grid[r][c]
            if piece != "." and FILTERS.get(piece) != colour:
                return Run(passed, (r, c),
                           self._onward((r, c), piece, direction, colour))
            passed.append((r, c))
            r, c = r + dr, c + dc
        return Run(passed, None, [])

    def _onward(self, cell, piece, direction, colour):
        if piece in MIRRORS:
            return [(cell, MIRRORS[piece][direction])]
        if piece in HALF_MIRRORS:
            mirror = MIRRORS[HALF_MIRRORS[piece]]
            return [(cell, direction), (cell, mirror[direction])]
        if piece == "P":
            turn = {RED: -1, GREEN: 0, BLUE: 1}[colour]
            return [(cell, (direction + turn) % 4)]
        if piece in DIGITS:
            return [(self.fibre_ends[cell], direction)]
        return []

    def trace(self, starts, colour):
        """All runs reached from `starts`, in the order they are followed.

        Returns a list of ((cell, direction), Run).
        """
        waiting = deque(starts)
        seen = set(waiting)
        runs = []
        while waiting:
            state = waiting.popleft()
            run = self.run_from(*state, colour)
            runs.append((state, run))
            for state in run.following:
                if state not in seen:
                    seen.add(state)
                    waiting.append(state)
        return runs

    def trace_colour(self, colour):
        """The runs of one colour from all lamps."""
        return self.trace(
            [(c, LAMPS[self.piece(c)]) for c in self.lamps], colour)

    def illumination(self):
        """Return (colour mask by lit cell, axes by lit cell, by target)."""
        colours, axes = {}, {}
        received = dict.fromkeys(self.wants, 0)
        for colour in HUES.values():
            for (_, direction), run in self.trace_colour(colour):
                for cell in run.passed:
                    if self.piece(cell) == ".":
                        colours[cell] = colours.get(cell, 0) | colour
                        axes.setdefault(cell, set()).add(direction % 2)
                if run.end in received:
                    received[run.end] |= colour
        return colours, axes, received

    def rows(self):
        return ["".join(row) for row in self.grid]


class Solver:
    """Finds the fewest mirrors to turn so that all targets are satisfied.

    In a solution that needs all its turns, every wrong colour at a target
    calls for one of the still missing turns among a known set of mirrors:

    * unwanted light: every current way to the target has to be broken, so in
      particular the shortest one;
    * missing light: the colour has to reach one of the missing mirrors now,
      or it could not change at all.

    The search branches on the smallest such set.
    """

    def __init__(self, bench):
        self.bench = bench
        self.turned = set()
        self.tried = set()
        self.solutions = []

    def solve(self, limit):
        """The cells of the best solution with at most `limit` turns, or None."""
        if not self._possible():
            return None
        for count in range(limit + 1):
            self.tried.clear()
            self._search(count)
            if self.solutions:
                return min(self.solutions)
        return None

    def _possible(self):
        """False if a wanted colour has no way even with any mirrors turned."""
        bench = self.bench
        for colour in HUES.values():
            missing = {t for t, want in bench.wants.items() if want & colour}
            waiting = [(c, LAMPS[bench.piece(c)]) for c in bench.lamps]
            seen = set(waiting)
            while waiting and missing:
                state = waiting.pop()
                run = bench.run_from(*state, colour)
                missing.discard(run.end)
                following = list(run.following)
                if run.end and bench.piece(run.end) in TURNABLE_MIRRORS:
                    self._flip(run.end)
                    following += bench.run_from(*state, colour).following
                    self._flip(run.end)
                for child in following:
                    if child not in seen:
                        seen.add(child)
                        waiting.append(child)
            if missing:
                return False
        return True

    def _search(self, remaining):
        candidates = self._candidates(remaining)
        if candidates is None:
            self.solutions.append(sorted(self.turned))
            return
        for cell in sorted(candidates):
            key = frozenset(self.turned | {cell})
            if key in self.tried:
                continue
            self.tried.add(key)
            self._flip(cell)
            self.turned.add(cell)
            self._search(remaining - 1)
            self.turned.remove(cell)
            self._flip(cell)

    def _candidates(self, remaining):
        """Mirrors to try next, or None if all targets are satisfied.

        The result is empty if `remaining` turns cannot be enough. The wrong
        colours are found one by one, so that this is noticed early.
        """
        best = None
        used = set()  # union of sets that share no mirror
        disjoint = 0  # their number, a lower bound on the turns needed
        for cells in self._needs():
            if not remaining:
                return set()
            if remaining == 1:
                best = cells if best is None else best & cells
            else:
                if used.isdisjoint(cells):
                    used |= cells
                    disjoint += 1
                    if disjoint > remaining:
                        return set()
                if best is None or len(cells) < len(best):
                    best = cells
            if not best:
                return set()
        return best

    def _flip(self, cell):
        grid = self.bench.grid
        grid[cell[0]][cell[1]] = TURNED[grid[cell[0]][cell[1]]]

    def _needs(self):
        """For every wrong colour at a target, the mirrors that could help."""
        bench = self.bench
        for colour in HUES.values():
            runs = bench.trace_colour(colour)
            reached = {run.end for _, run in runs}
            for target, want in bench.wants.items():
                gets = target in reached
                if gets == bool(want & colour):
                    continue
                cells = self._shortest_way(runs, target) if gets else reached
                yield {
                    c for c in cells
                    if c is not None and c not in self.turned
                    and bench.piece(c) in TURNABLE_MIRRORS}

    @staticmethod
    def _shortest_way(runs, target):
        """Cells where the runs of a shortest way to `target` start."""
        # The runs are in breadth first order, so the first parent is nearest.
        parents = {}
        for state, run in runs:
            for child in run.following:
                parents.setdefault(child, state)
        state = next(state for state, run in runs if run.end == target)
        cells = {state[0]}
        while state in parents:  # lamps have no parent
            state = parents[state]
            cells.add(state[0])
        return cells


# ---------------------------------------------------------------- fields

def coordinate(text):
    if re.fullmatch(r"[0-9]+", text) and 1 <= int(text) <= MAX_SIZE:
        return int(text)
    return None


def turn_limit(text):
    if re.fullmatch(r"[0-9]+", text) and int(text) <= MAX_TURNS:
        return int(text)
    return None


def piece_field(text):
    return text if text in PIECES else None


def hue_field(text):
    return HUES.get(text)


def mixture_field(text):
    if len(text) == 1 and text in MIXTURES:
        return MIXTURES.index(text)
    return None


# ---------------------------------------------------------------- commands

class App:
    """Carries out the input lines on the current bench."""

    def __init__(self, lines):
        self.lines = [
            (number, line.strip(" ")) for number, line in enumerate(lines, 1)
            if line.strip(" ") and not line.lstrip(" ").startswith("#")
        ]
        self.position = 0
        self.bench = None
        self.history = []  # (cell, piece, want) before each change
        # command -> (handler, field parsers)
        cell = (coordinate, coordinate)
        self.commands = {
            "put": (self.do_put, (piece_field, *cell)),
            "turn": (self.do_turn, cell),
            "want": (self.do_want, (*cell, mixture_field)),
            "undo": (self.do_undo, ()),
            "show": (self.do_show, ()),
            "light": (self.do_light, ()),
            "cells": (self.do_cells, ()),
            "targets": (self.do_targets, ()),
            "follow": (self.do_follow, (*cell, hue_field)),
            "solve": (self.do_solve, (turn_limit,)),
        }

    def run(self):
        while self.position < len(self.lines):
            number, line = self.lines[self.position]
            self.position += 1
            words = line.split()
            try:
                if words[0] == "bench":
                    self.load_bench(words)
                else:
                    self.command(words)
            except CommandError as error:
                print(f"line {number}: {error}")

    def load_bench(self, words):
        rows = []
        ended = False
        while self.position < len(self.lines) and not ended:
            line = self.lines[self.position][1]
            self.position += 1
            if line == "end":
                ended = True
            else:
                rows.append(line)
        if len(words) != 1:
            raise CommandError("wrong number of fields")
        if not ended:
            raise CommandError("missing end")
        allowed = PIECES | DIGITS
        if not (1 <= len(rows) <= MAX_SIZE
                and 1 <= len(rows[0]) <= MAX_SIZE
                and all(len(r) == len(rows[0]) and set(r) <= allowed
                        for r in rows)):
            raise CommandError("bad bench")
        text = "".join(rows)
        for digit in sorted(DIGITS):
            if text.count(digit) not in (0, 2):
                raise CommandError(f"fibre {digit} needs two ends")
        self.bench = Bench(rows)
        self.history = []

    def command(self, words):
        name, fields = words[0], words[1:]
        if name not in self.commands:
            raise CommandError(f"unknown command {name}")
        handler, parsers = self.commands[name]
        if len(fields) != len(parsers):
            raise CommandError("wrong number of fields")
        values = []
        for parse, field in zip(parsers, fields):
            value = parse(field)
            if value is None:
                raise CommandError(f"bad field {field}")
            values.append(value)
        if self.bench is None:
            raise CommandError("no bench")
        handler(*values)

    def _cell(self, row, column):
        cell = (row - 1, column - 1)
        if not self.bench.contains(cell):
            raise CommandError(f"{row},{column} is outside the bench")
        return cell

    def _change(self, cell, piece, want):
        bench = self.bench
        self.history.append((cell, bench.piece(cell), bench.wants.get(cell)))
        bench.set_piece(cell, piece, want)

    def do_put(self, piece, row, column):
        cell = self._cell(row, column)
        if self.bench.piece(cell) in DIGITS:
            raise CommandError(f"{cell_text(cell)} is a fibre")
        self._change(cell, piece, WHITE)

    def do_turn(self, row, column):
        cell = self._cell(row, column)
        piece = self.bench.piece(cell)
        if piece not in TURNED:
            raise CommandError(f"{cell_text(cell)} cannot be turned")
        self._change(cell, TURNED[piece], None)

    def do_want(self, row, column, mixture):
        cell = self._cell(row, column)
        if self.bench.piece(cell) != "o":
            raise CommandError(f"{cell_text(cell)} is not a target")
        self._change(cell, "o", mixture)

    def do_undo(self):
        if not self.history:
            raise CommandError("nothing to undo")
        self.bench.set_piece(*self.history.pop())

    def do_show(self):
        print("\n".join(self.bench.rows()))

    def do_light(self):
        picture = [list(row) for row in self.bench.rows()]
        for (r, c), mask in self.bench.illumination()[0].items():
            picture[r][c] = MIXTURES[mask]
        print("\n".join("".join(row) for row in picture))

    def do_cells(self):
        _, axes, _ = self.bench.illumination()
        empty = "".join(self.bench.rows()).count(".")
        crossed = sum(len(a) == 2 for a in axes.values())
        print(f"{len(axes)} lit, {empty - len(axes)} dark, {crossed} crossed")

    def do_targets(self):
        received = self.bench.illumination()[2]
        good = 0
        for cell in sorted(self.bench.wants):
            gets, wants = received[cell], self.bench.wants[cell]
            good += gets == wants
            suffix = " - ok" if gets == wants else ""
            print(f"{cell_text(cell)}: gets {MIXTURES[gets]}, "
                  f"wants {MIXTURES[wants]}{suffix}")
        print(f"{good} of {len(self.bench.wants)} ok")

    def do_follow(self, row, column, colour):
        cell = self._cell(row, column)
        piece = self.bench.piece(cell)
        if piece not in LAMPS:
            raise CommandError(f"{cell_text(cell)} is not a lamp")
        for (start, direction), run in self.bench.trace(
                [(cell, LAMPS[piece])], colour):
            if run.end is None:
                end = "out"
            else:
                name = PIECE_NAMES[self.bench.piece(run.end)]
                end = f"{name} at {cell_text(run.end)}"
            print(f"{cell_text(start)} {DIRECTIONS[direction]}: "
                  f"{len(run.passed)} cells, {end}")

    def do_solve(self, limit):
        cells = Solver(self.bench).solve(limit)
        if cells is None:
            print(f"no way with {limit} turns")
        elif not cells:
            print("nothing to turn")
        else:
            print("turn " + " ".join(cell_text(c) for c in cells))


def main():
    App(sys.stdin.read().splitlines()).run()


if __name__ == "__main__":
    main()
