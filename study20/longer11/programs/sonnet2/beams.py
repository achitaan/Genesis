"""Follow light on an optical bench (reads commands from stdin)."""

import re
import sys
from collections import deque
from typing import NamedTuple

MAX_SIZE = 60
NORTH, EAST, SOUTH, WEST = range(4)
STEPS = ((-1, 0), (0, 1), (1, 0), (0, -1))
DIRECTION_NAMES = ("north", "east", "south", "west")
LAMPS = "^>v<"  # indexed by direction
TURNS = {"/": "\\", "\\": "/", "%": "&", "&": "%", "^": ">", ">": "v", "v": "<", "<": "^"}
MIRRORS = "/\\%&"
PUT_PIECES = ".X/\\%&rgbP^>v<o"
DIGITS = "123456789"
HUES = "RGB"
RED, GREEN, BLUE = range(3)
MIXTURES = ("-", "R", "G", "Y", "B", "M", "C", "W")  # indexed by bit mask R=1 G=2 B=4
WHITE = 7
NAMES = {"X": "wall", "/": "mirror", "\\": "mirror", "%": "half mirror", "&": "half mirror",
         "r": "filter", "g": "filter", "b": "filter", "P": "prism", "o": "target",
         **{d: "fibre" for d in DIGITS}, **{a: "lamp" for a in LAMPS}}


class CommandError(Exception):
    """An error message to print for the current line."""


def reflect(mirror, direction):
    return direction ^ 1 if mirror == "/" else 3 - direction


def passes(piece, hue):
    """Whether light goes through this piece as part of the same straight run."""
    return piece == "." or (piece in "rgb" and "rgb"[hue] == piece)


def leaving_directions(piece, direction, hue):
    """Directions in which light goes on after arriving at a piece that ends a run."""
    if piece in "/\\":
        return (reflect(piece, direction),)
    if piece in "%&":
        return (direction, reflect("/" if piece == "%" else "\\", direction))
    if piece == "P":
        return ((direction + (-1, 0, 1)[hue]) % 4,)
    if piece in DIGITS:
        return (direction,)
    return ()


class Run(NamedTuple):
    passed: list   # cells passed through
    end: object    # cell of the piece that ends the run, None if the light left the bench
    onward: list   # (cell, direction) of the runs that start there


class Bench:
    """Cells are numbered row by row, so cell order is reading order."""

    def __init__(self, rows):
        self.height = len(rows)
        self.width = len(rows[0])
        self.grid = [piece for row in rows for piece in row]
        self.wants = {cell: WHITE for cell, piece in enumerate(self.grid) if piece == "o"}
        self.history = []  # (cell, piece, want or None)
        ends = {}
        for cell, piece in enumerate(self.grid):
            if piece in DIGITS:
                ends.setdefault(piece, []).append(cell)
        self.other_end = {}
        for first, second in ends.values():
            self.other_end[first], self.other_end[second] = second, first

    def name(self, cell):
        row, column = divmod(cell, self.width)
        return f"{row + 1},{column + 1}"

    def rows(self, grid):
        return ["".join(grid[i:i + self.width]) for i in range(0, len(grid), self.width)]

    def neighbour(self, cell, direction):
        row, column = divmod(cell, self.width)
        row += STEPS[direction][0]
        column += STEPS[direction][1]
        if 0 <= row < self.height and 0 <= column < self.width:
            return row * self.width + column
        return None

    def run_from(self, cell, direction, hue):
        passed = []
        while True:
            cell = self.neighbour(cell, direction)
            if cell is None:
                return Run(passed, None, [])
            piece = self.grid[cell]
            if not passes(piece, hue):
                break
            passed.append(cell)
        start = self.other_end[cell] if piece in DIGITS else cell
        return Run(passed, cell, [(start, d) for d in leaving_directions(piece, direction, hue)])

    def lamps(self):
        return [(cell, LAMPS.index(p)) for cell, p in enumerate(self.grid) if p in LAMPS]

    # -- changes

    def remember(self, cell):
        self.history.append((cell, self.grid[cell], self.wants.get(cell)))

    def put(self, cell, piece):
        if self.grid[cell] in DIGITS:
            raise CommandError(f"{self.name(cell)} is a fibre")
        self.remember(cell)
        self.grid[cell] = piece
        self.wants.pop(cell, None)
        if piece == "o":
            self.wants[cell] = WHITE

    def turn(self, cell):
        if self.grid[cell] not in TURNS:
            raise CommandError(f"{self.name(cell)} cannot be turned")
        self.remember(cell)
        self.grid[cell] = TURNS[self.grid[cell]]

    def want(self, cell, mask):
        if cell not in self.wants:
            raise CommandError(f"{self.name(cell)} is not a target")
        self.remember(cell)
        self.wants[cell] = mask

    def undo(self):
        if not self.history:
            raise CommandError("nothing to undo")
        cell, piece, want = self.history.pop()
        self.grid[cell] = piece
        if want is None:
            self.wants.pop(cell, None)
        else:
            self.wants[cell] = want


class Light:
    """Where the light of all lamps goes on a bench as it is now."""

    def __init__(self, bench):
        self.lit = {}       # "." cell -> colour mask
        self.axes = {}      # "." cell -> bits 1 vertical, 2 horizontal
        self.received = {}  # target cell -> colour mask
        self.states = []    # per hue: set of (cell, outgoing direction) followed
        self.lit_pieces = []  # per hue: list of (cell of a piece, arriving direction)
        for hue in range(3):
            self._trace(bench, hue)

    def _trace(self, bench, hue):
        bit = 1 << hue
        pending = bench.lamps()
        seen = set(pending)
        arrivals = []
        grid = bench.grid
        while pending:
            cell, direction = pending.pop()
            run = bench.run_from(cell, direction, hue)
            axis = 2 if direction in (EAST, WEST) else 1
            for passed in run.passed:
                if grid[passed] == ".":
                    self.lit[passed] = self.lit.get(passed, 0) | bit
                    self.axes[passed] = self.axes.get(passed, 0) | axis
            if run.end is None:
                continue
            arrivals.append((run.end, direction))
            if grid[run.end] == "o":
                self.received[run.end] = self.received.get(run.end, 0) | bit
            for state in run.onward:
                if state not in seen:
                    seen.add(state)
                    pending.append(state)
        self.states.append(seen)
        self.lit_pieces.append(arrivals)

    def satisfies(self, wants):
        return all(self.received.get(cell, 0) == mask for cell, mask in wants.items())


class Solver:
    """Finds the fewest mirrors to turn so that every target gets what it wants.

    Turning a mirror that no light reaches changes nothing. So in a smallest
    solution, after turning any part of it, one of the remaining mirrors is lit;
    only lit mirrors need to be tried.
    """

    def __init__(self, bench):
        self.bench = bench

    def solve(self, limit):
        """The cells of the best smallest solution, or None."""
        if Light(self.bench).satisfies(self.bench.wants):
            return []
        for size in range(1, limit + 1):
            self.solutions = []
            self.visited = set()
            self._search(frozenset(), size)
            if self.solutions:
                return min(self.solutions)
        return None

    def _turn(self, cell):
        self.bench.grid[cell] = TURNS[self.bench.grid[cell]]

    def _search(self, turned, remaining):
        light = Light(self.bench)
        grid = self.bench.grid
        candidates = {cell for arrivals in light.lit_pieces for cell, _ in arrivals
                      if grid[cell] in MIRRORS and cell not in turned}
        if remaining == 1:
            candidates = self._last_candidates(light, candidates)
        for cell in candidates:
            chosen = turned | {cell}
            if chosen in self.visited:
                continue
            self.visited.add(chosen)
            self._turn(cell)
            if remaining > 1:
                self._search(chosen, remaining - 1)
            elif Light(self.bench).satisfies(self.bench.wants):
                self.solutions.append(sorted(chosen))
            self._turn(cell)

    def _last_candidates(self, light, candidates):
        """Drop mirrors which cannot, alone, correct every wrong target."""
        for target, mask in self.bench.wants.items():
            for hue in range(3):
                wanted = bool(mask & (1 << hue))
                if wanted == bool(light.received.get(target, 0) & (1 << hue)):
                    continue
                reaching = self._states_reaching(light, target, hue)
                useful = set()
                for cell, direction in light.lit_pieces[hue]:
                    if cell not in candidates:
                        continue
                    if wanted:
                        # The turned mirror must send light on a way to the
                        # target. It may be hit again from a new side, so
                        # every direction counts.
                        outgoing = range(4)
                    else:
                        # The mirror must be on a way to the target now.
                        outgoing = leaving_directions(self.bench.grid[cell], direction, hue)
                    if any((cell, d) in reaching for d in outgoing):
                        useful.add(cell)
                candidates = useful
                if not candidates:
                    return candidates
        return candidates

    def _states_reaching(self, light, target, hue):
        """The (cell, direction) states from which light of this hue gets to the target.

        Covers the states lit now and those that leave any lit piece in any direction.
        """
        pending = list(light.states[hue])
        pending += [(cell, d) for cell, _ in light.lit_pieces[hue] for d in range(4)]
        seen, before, reaching = set(), {}, []
        while pending:
            state = pending.pop()
            if state in seen:
                continue
            seen.add(state)
            run = self.bench.run_from(*state, hue)
            if run.end == target:
                reaching.append(state)
            for following in run.onward:
                before.setdefault(following, []).append(state)
                pending.append(following)
        found = set(reaching)
        while reaching:
            for state in before.get(reaching.pop(), ()):
                if state not in found:
                    found.add(state)
                    reaching.append(state)
        return found


def follow(bench, lamp, hue):
    """The lines of the "follow" command."""
    start = (lamp, LAMPS.index(bench.grid[lamp]))
    waiting, listed = deque([start]), {start}
    while waiting:
        cell, direction = waiting.popleft()
        run = bench.run_from(cell, direction, hue)
        if run.end is None:
            ending = "out"
        else:
            ending = f"{NAMES[bench.grid[run.end]]} at {bench.name(run.end)}"
        yield f"{bench.name(cell)} {DIRECTION_NAMES[direction]}: {len(run.passed)} cells, {ending}"
        for state in run.onward:
            if state not in listed:
                listed.add(state)
                waiting.append(state)


# ---------------------------------------------------------------- program

def coordinate(field):
    if re.fullmatch(r"[0-9]+", field) and 1 <= int(field) <= MAX_SIZE:
        return int(field)
    return None


def one_of(choices):
    def check(field):
        return field if len(field) == 1 and field in choices else None
    return check


def turns_limit(field):
    if re.fullmatch(r"[0-9]+", field) and int(field) <= 3:
        return int(field)
    return None


# command -> field parsers; "R" and "C" are coordinates
COMMANDS = {
    "put": (one_of(PUT_PIECES), coordinate, coordinate),
    "turn": (coordinate, coordinate),
    "want": (coordinate, coordinate, one_of("".join(MIXTURES))),
    "undo": (),
    "show": (),
    "light": (),
    "cells": (),
    "targets": (),
    "follow": (coordinate, coordinate, one_of(HUES)),
    "solve": (turns_limit,),
}


class Program:
    def __init__(self):
        self.bench = None

    def run(self, lines):
        numbered = iter(
            (number, line.split()) for number, line in enumerate(lines, 1)
            if line.split() and not line.split()[0].startswith("#")
        )
        for number, words in numbered:
            try:
                if words[0] == "bench":
                    self.load(words, numbered)
                else:
                    yield from self.command(words)
            except CommandError as error:
                yield f"line {number}: {error}"

    def load(self, header, numbered):
        rows, closed = [], False
        for _, words in numbered:
            if words == ["end"]:
                closed = True
                break
            rows.append(words)
        if len(header) > 1:
            raise CommandError("wrong number of fields")
        if not closed:
            raise CommandError("missing end")
        allowed = set(PUT_PIECES + DIGITS)
        valid = (1 <= len(rows) <= MAX_SIZE
                 and all(len(row) == 1 and set(row[0]) <= allowed for row in rows)
                 and len({len(row[0]) for row in rows}) == 1
                 and len(rows[0][0]) <= MAX_SIZE)
        if not valid:
            raise CommandError("bad bench")
        text = "".join(row[0] for row in rows)
        for digit in DIGITS:
            if text.count(digit) not in (0, 2):
                raise CommandError(f"fibre {digit} needs two ends")
        self.bench = Bench([row[0] for row in rows])

    def command(self, words):
        name, fields = words[0], words[1:]
        if name not in COMMANDS:
            raise CommandError(f"unknown command {name}")
        if len(fields) != len(COMMANDS[name]):
            raise CommandError("wrong number of fields")
        values = []
        for check, field in zip(COMMANDS[name], fields):
            value = check(field)
            if value is None:
                raise CommandError(f"bad field {field}")
            values.append(value)
        if self.bench is None:
            raise CommandError("no bench")
        # Replace a pair of coordinates by the cell number.
        checks = COMMANDS[name]
        if checks.count(coordinate) == 2:
            first = checks.index(coordinate)
            row, column = values[first:first + 2]
            if row > self.bench.height or column > self.bench.width:
                raise CommandError(f"{row},{column} is outside the bench")
            values[first:first + 2] = [(row - 1) * self.bench.width + column - 1]
        return list(getattr(self, "do_" + name)(*values) or ())

    def do_put(self, piece, cell):
        self.bench.put(cell, piece)

    def do_turn(self, cell):
        self.bench.turn(cell)

    def do_want(self, cell, colour):
        self.bench.want(cell, MIXTURES.index(colour))

    def do_undo(self):
        self.bench.undo()

    def do_show(self):
        return self.bench.rows(self.bench.grid)

    def do_light(self):
        grid = list(self.bench.grid)
        for cell, mask in Light(self.bench).lit.items():
            grid[cell] = MIXTURES[mask]
        return self.bench.rows(grid)

    def do_cells(self):
        light = Light(self.bench)
        lit = len(light.lit)
        dark = self.bench.grid.count(".") - lit
        crossed = sum(1 for axes in light.axes.values() if axes == 3)
        return [f"{lit} lit, {dark} dark, {crossed} crossed"]

    def do_targets(self):
        light = Light(self.bench)
        good = 0
        for cell, wanted in sorted(self.bench.wants.items()):
            got = light.received.get(cell, 0)
            mark = " - ok" if got == wanted else ""
            good += got == wanted
            yield f"{self.bench.name(cell)}: gets {MIXTURES[got]}, wants {MIXTURES[wanted]}{mark}"
        yield f"{good} of {len(self.bench.wants)} ok"

    def do_follow(self, lamp, hue):
        if self.bench.grid[lamp] not in LAMPS:
            raise CommandError(f"{self.bench.name(lamp)} is not a lamp")
        return follow(self.bench, lamp, HUES.index(hue))

    def do_solve(self, limit):
        cells = Solver(self.bench).solve(limit)
        if cells is None:
            return [f"no way with {limit} turns"]
        if not cells:
            return ["nothing to turn"]
        return ["turn " + " ".join(self.bench.name(cell) for cell in cells)]


def main():
    for line in Program().run(sys.stdin.read().split("\n")):
        print(line)


if __name__ == "__main__":
    main()
