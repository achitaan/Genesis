"""Keep the levels of a game with crates, play it, and find solutions.

Reads commands from standard input and prints their results.  The parts are:

  Board           the fixed part of a level, with everything that can be said
                  about ways of the man and of crates on it
  Position        where the man and the crates are
  Solver          looks for the solution with the fewest pushes
  Level, Score    what is kept for every level
  Game            a position with the moves that led to it
  Session         the commands

A cell is a number: rows and columns are counted from 1, and the map has a
frame of walls around it, so that a step in a direction adds a fixed number.
Sets of cells are often kept as integers with one bit for each cell.
"""

import re
import sys
from collections import deque, namedtuple
from functools import cached_property
from itertools import combinations, groupby
from operator import add, itemgetter

MAX_ROWS = 20
MAX_COLUMNS = 20
MAX_CRATES = 8

NAME_FORM = re.compile(r"[a-z][a-z0-9]{0,11}")
NUMBER_FORM = re.compile(r"[0-9]+")
ROW_FORM = re.compile(r"[X_ocCmM]{1,%d}" % MAX_COLUMNS)
MOVE_FORM = re.compile(r"([0-9]*)([udlrUDLR])")

UNREACHABLE = 1_000_000  # more than any sum of distances


class CommandError(Exception):
    """An error to be reported for a line of the input."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


def format_moves(moves):
    """Write moves with numbers, as in 2r3Ru."""
    parts = []
    for letter, group in groupby(moves):
        count = len(list(group))
        parts.append(f"{count}{letter}" if count > 1 else letter)
    return "".join(parts)


def count_pushes(moves):
    return sum(1 for move in moves if move.isupper())


def cells_of(bits):
    """The cells in a set of bits, by rows and then by columns."""
    cells = []
    while bits:
        lowest = bits & -bits
        cells.append(lowest.bit_length() - 1)
        bits ^= lowest
    return cells


def bits_of(cells):
    return sum(1 << cell for cell in cells)


# ---------------------------------------------------------------- the board

class Position(namedtuple("Position", "man crates")):
    """The cell of the man and the frozenset of the cells of the crates."""

    def after_push(self, crate, step):
        return Position(crate, self.crates - {crate} | {crate + step})


class Board:
    """Walls, floor and goals."""

    def __init__(self, height, width, floor, goals):
        self.height = height
        self.width = width
        self.row_length = width + 2
        self.floor = frozenset(floor)
        self.goals = frozenset(goals)
        # All ways are compared in this order of the directions.
        self.steps = {"d": self.row_length, "l": -1, "r": 1, "u": -self.row_length}

    def cell(self, row, column):
        """The cell with these numbers, or None if it is not on the map."""
        if 1 <= row <= self.height and 1 <= column <= self.width:
            return row * self.row_length + column
        return None

    def describe(self, cell):
        row, column = divmod(cell, self.row_length)
        return f"{row} {column}"

    def draw(self, marks):
        """The rows of the map; marks are the characters for some cells."""
        rows = []
        for row in range(1, self.height + 1):
            start = row * self.row_length + 1
            rows.append("".join(
                marks.get(cell) or self._ground(cell)
                for cell in range(start, start + self.width)))
        return rows

    def _ground(self, cell):
        if cell not in self.floor:
            return "X"
        return "o" if cell in self.goals else "_"

    # Ways of the man.

    def ways(self, position):
        """How the man gets to every cell without pushing.

        Gives {cell: (cell before, direction)}, with None for his own cell.
        As cells are found in the order of their first ways, these are the
        first shortest ways.
        """
        found = {position.man: None}
        queue = deque([position.man])
        while queue:
            cell = queue.popleft()
            for direction, step in self.steps.items():
                target = cell + step
                if (target in self.floor and target not in found
                        and target not in position.crates):
                    found[target] = cell, direction
                    queue.append(target)
        return found

    def walk(self, position, target):
        """The moves of the first shortest way to a cell, or None."""
        ways = self.ways(position)
        if target not in ways:
            return None
        moves = []
        while ways[target]:
            target, direction = ways[target]
            moves.append(direction)
        return "".join(reversed(moves))

    def moves_for_pushes(self, position, pushes):
        """All moves, with walking, for pushes given as (crate, direction)."""
        moves = []
        for crate, direction in pushes:
            step = self.steps[direction]
            moves.append(self.walk(position, crate - step))
            moves.append(direction.upper())
            position = position.after_push(crate, step)
        return "".join(moves)

    # Ways of a crate.

    def find_pushes(self, position, crate, target):
        """The first shortest pushes of one crate to a cell, or None."""
        others = position.crates - {crate}
        start = crate, position.man
        found = {start: None}  # (crate, man): (state before, direction)
        queue = deque([start])
        while queue:
            state = queue.popleft()
            crate, man = state
            reached = self.ways(Position(man, others | {crate}))
            for direction, step in self.steps.items():
                moved = crate + step
                after = moved, crate
                if (moved not in self.floor or moved in others
                        or crate - step not in reached or after in found):
                    continue
                found[after] = state, direction
                if moved == target:
                    return self._trace_pushes(found, after)
                queue.append(after)
        return None

    @staticmethod
    def _trace_pushes(found, state):
        pushes = []
        while found[state]:
            state, direction = found[state]
            pushes.append((state[0], direction))
        return pushes[::-1]

    @cached_property
    def distances(self):
        """For every goal, the pushes that a lone crate needs to get there.

        A list of dicts {cell: pushes}, without the cells that have no way.
        """
        return [self._distances_to(goal) for goal in sorted(self.goals)]

    def _distances_to(self, goal):
        distances = {goal: 0}
        queue = deque([goal])
        while queue:
            cell = queue.popleft()
            for step in self.steps.values():
                before = cell - step
                if (before in self.floor and before - step in self.floor
                        and before not in distances):
                    distances[before] = distances[cell] + 1
                    queue.append(before)
        return distances

    @cached_property
    def dead_cells(self):
        return self.floor.difference(*self.distances)

    # Trouble.

    def is_blocked(self, square, crates):
        """Has it only walls and crates, one of them not on a goal?"""
        return (all(cell in crates or cell not in self.floor for cell in square)
                and any(cell in crates and cell not in self.goals for cell in square))

    def square(self, cell):
        """The 2 by 2 cells with this one at the top left."""
        return cell, cell + 1, cell + self.row_length, cell + self.row_length + 1

    def blocked_squares(self, crates):
        """The top left cells of all blocked squares on the map."""
        return [cell
                for row in range(1, self.height)
                for cell in range(row * self.row_length + 1,
                                  row * self.row_length + self.width)
                if self.is_blocked(self.square(cell), crates)]

    @cached_property
    def lower_bound(self):
        return LowerBound(self.distances)


class LowerBound:
    """The smallest sum of distances if every crate gets its own goal.

    The crates are cut into two halves.  For each half the best sums for all
    sets of goals of the right size are kept, as the solver asks for many
    positions that have one half in common.
    """

    def __init__(self, distances):
        self._distances = distances
        self._count = len(distances)
        self._all_goals = (1 << self._count) - 1
        self._half = self._count // 2
        self._known_sums = {}
        self._known_first_sums = {}
        self._known_second_sums = {}
        self._first_sets = [bits_of(goals) for goals in
                            combinations(range(self._count), self._half)]

    def pushes(self, crates):
        """The bound for a sorted tuple of crates, or None if there is no way."""
        bound = min(map(add, self._first_sums(crates[:self._half]),
                        self._second_sums(crates[self._half:])))
        return bound if bound < UNREACHABLE else None

    def _sums(self, crates):
        if crates not in self._known_sums:
            self._known_sums[crates] = self._find_sums(crates)
        return self._known_sums[crates]

    def _first_sums(self, crates):
        if crates not in self._known_first_sums:
            self._known_first_sums[crates] = self._find_first_sums(crates)
        return self._known_first_sums[crates]

    def _second_sums(self, crates):
        if crates not in self._known_second_sums:
            self._known_second_sums[crates] = self._find_second_sums(crates)
        return self._known_second_sums[crates]

    def _find_first_sums(self, crates):
        sums = self._sums(crates)
        return [sums[goals] for goals in self._first_sets]

    def _find_second_sums(self, crates):
        sums = self._sums(crates)
        return [sums[self._all_goals ^ goals] for goals in self._first_sets]

    def _find_sums(self, crates):
        """{set of goals: smallest sum} for all sets of the right size."""
        if not crates:
            return {0: 0}
        result = {}
        for goals, pushes in self._sums(crates[:-1]).items():
            for goal in range(self._count):
                bit = 1 << goal
                if goals & bit:
                    continue
                total = pushes + self._distances[goal].get(crates[-1], UNREACHABLE)
                if total < result.get(goals | bit, total + 1):
                    result[goals | bit] = total
        return result


# ---------------------------------------------------------------- the solver

class Solver:
    """Looks for the first solution with the fewest pushes.

    States are pairs (crates, region) of bits, region being the cells that
    the man can reach.  The search tries the pushes in their order and gives
    up where more pushes are needed than allowed.  It begins with the fewest
    pushes that may be enough and allows more as long as it fails (this is
    the IDA* search), so its first solution has the fewest pushes and is the
    first of these.  What it learns about the pushes needed from a state is
    kept, so that no state is searched twice in vain.
    """

    def __init__(self, board):
        self._board = board
        self._floor = bits_of(board.floor)
        self._live = bits_of(board.floor - board.dead_cells)
        self._goals = bits_of(board.goals)
        self._bounds = {}  # see _bound
        self._needed = {}  # state: pushes needed at least, as far as known
        self._corners = [  # from a cell to the top left ones of its squares
            0, -1, -board.row_length, -board.row_length - 1]

    def solve(self, position, max_pushes):
        """The pushes as a list of (crate, direction), or None."""
        crates = bits_of(position.crates)
        start = crates, self._region(1 << position.man, crates)
        bound = self._bound(crates)
        if bound is None:
            return None
        self._needed[start] = bound
        while self._needed[start] <= max_pushes:
            path = []
            if self._search(start, self._needed[start], path):
                return path[::-1]
        return None

    def _search(self, state, allowed, path):
        """Solve the state with the allowed number of pushes.

        Adds the pushes to the path, the last one first.  If there is no
        solution, more is known about the pushes needed afterwards.
        """
        if state[0] == self._goals:
            return True
        needed = self._needed
        # Coming back to this state with fewer pushes left is of no use.
        needed[state] = allowed + 1
        fewest = UNREACHABLE
        for crate, direction, crates, man in self._pushes(state):
            bound = self._bound(crates)
            if bound is None:
                continue
            if bound < allowed:
                after = crates, self._region(man, crates)
                bound = needed.get(after, bound)
                if bound < allowed:
                    if self._search(after, allowed - 1, path):
                        path.append((crate, direction))
                        return True
                    bound = needed[after]
            fewest = min(fewest, bound + 1)
        needed[state] = max(fewest, allowed + 1)
        return False

    def _pushes(self, state):
        """All pushes as (crate, direction, crates after it, bit of the man).

        They are in the order in which solutions are compared.
        """
        crates, region = state
        free = self._live & ~crates
        result = []
        for direction, step in self._board.steps.items():
            if step > 0:
                movable = crates & (region << step) & (free >> step)
            else:
                movable = crates & (region >> -step) & (free << -step)
            while movable:
                bit = movable & -movable
                movable ^= bit
                moved = bit << step if step > 0 else bit >> -step
                result.append((bit.bit_length() - 1, direction, crates ^ bit ^ moved, bit))
        # Sorting by the crate keeps the order of the directions.
        result.sort(key=itemgetter(0))
        return result

    def _region(self, region, crates):
        """All cells to which the man can walk from those in the region."""
        free = self._floor & ~crates
        row = self._board.row_length
        while True:
            wider = (region | region << 1 | region >> 1
                     | region << row | region >> row) & free
            if wider == region:
                return region
            region = wider

    def _bound(self, crates):
        """How many pushes are needed at least; None if there is no solution."""
        if crates in self._bounds:
            return self._bounds[crates]
        cells = tuple(cells_of(crates))
        bound = None
        if not self._has_block(cells):
            bound = self._board.lower_bound.pushes(cells)
        self._bounds[crates] = bound
        return bound

    def _has_block(self, cells):
        """Is there a crate that can never be moved and is not on a goal?"""
        board = self._board
        crates = set(cells)
        return any(board.is_blocked(board.square(cell + corner), crates)
                   for cell in cells if cell not in board.goals
                   for corner in self._corners)


# ---------------------------------------------------------------- levels

class Score:
    def __init__(self):
        self.times = 0
        self.best = None  # (moves, pushes)

    def add(self, moves, pushes):
        self.times += 1
        result = moves, pushes
        self.best = min(self.best, result) if self.best else result


class Level:
    def __init__(self, name, board, start):
        self.name = name
        self.board = board
        self.start = start
        self.score = Score()

    @classmethod
    def read(cls, name, block):
        """Make a level from the lines of a block, as (number, text)."""
        if not block:
            raise CommandError("map is empty")
        rows = [text.strip() for _, text in block]
        for (number, _), row in zip(block, rows):
            if not ROW_FORM.fullmatch(row):
                raise CommandError(f"bad row {row}", number)
        if len(rows) > MAX_ROWS:
            raise CommandError(f"more than {MAX_ROWS} rows")
        width = max(map(len, rows))
        cells = {(row + 1) * (width + 2) + column + 1: character
                 for row, text in enumerate(rows)
                 for column, character in enumerate(text)}

        def cells_with(characters):
            return [cell for cell, character in cells.items() if character in characters]

        men, crates, goals = cells_with("mM"), cells_with("cC"), cells_with("oCM")
        if len(men) != 1:
            raise CommandError(f"{len(men)} men instead of 1")
        if not crates:
            raise CommandError("no crates")
        if len(crates) > MAX_CRATES:
            raise CommandError(f"more than {MAX_CRATES} crates")
        if len(crates) != len(goals):
            raise CommandError(f"{len(crates)} crates but {len(goals)} goals")
        board = Board(len(rows), width, cells_with("_ocCmM"), goals)
        return cls(name, board, Position(men[0], frozenset(crates)))

    def __str__(self):
        return (f"level {self.name}: {self.board.height} rows,"
                f" {self.board.width} columns, {len(self.start.crates)} crates")


# ---------------------------------------------------------------- the game

class Blocked(Exception):
    """A move that is not possible, with the reason."""


# What is kept with mark.
Mark = namedtuple("Mark", "position moves")


class Game:
    """A position together with the moves that led to it.

    Pushes are kept as capital letters, so that they can be taken back.
    """

    def __init__(self, level):
        self.level = level
        self.board = level.board
        self.position = level.start
        self.moves = []
        self._undone = []  # the move to be done again first is the last one

    @property
    def pushes(self):
        return count_pushes(self.moves)

    @property
    def is_solved(self):
        return self.position.crates == self.board.goals

    def move(self, direction):
        """Do a new move; tells if it was a push."""
        pushed = self._do(direction)
        self._undone.clear()
        return pushed

    def _do(self, direction):
        step = self.board.steps[direction]
        man, crates = self.position
        target = man + step
        if target not in self.board.floor:
            raise Blocked("wall")
        pushed = target in crates
        if pushed:
            if target + step not in self.board.floor or target + step in crates:
                raise Blocked("crate cannot move")
            self.position = self.position.after_push(target, step)
            self.moves.append(direction.upper())
        else:
            self.position = Position(target, crates)
            self.moves.append(direction)
        return pushed

    def undo(self, count):
        if count > len(self.moves):
            raise CommandError(f"only {len(self.moves)} moves to take back")
        for _ in range(count):
            move = self.moves.pop()
            self._undone.append(move)
            step = self.board.steps[move.lower()]
            man, crates = self.position
            if move.isupper():
                crates = crates - {man + step} | {man}
            self.position = Position(man - step, crates)

    def redo(self, count):
        if count > len(self._undone):
            raise CommandError(f"only {len(self._undone)} moves to do again")
        for _ in range(count):
            self._do(self._undone.pop().lower())

    def mark(self):
        return Mark(self.position, tuple(self.moves))

    def go_back(self, mark):
        self.position = mark.position
        self.moves = list(mark.moves)
        self._undone.clear()

    def visits(self):
        """How often the man has entered every cell."""
        cell = self.level.start.man
        visits = {cell: 1}
        for move in self.moves:
            cell += self.board.steps[move.lower()]
            visits[cell] = visits.get(cell, 0) + 1
        return visits


# ---------------------------------------------------------------- fields

def number_field(lowest, highest):
    def read(text):
        if NUMBER_FORM.fullmatch(text) and lowest <= int(text) <= highest:
            return int(text)
        raise ValueError
    return read


def name_field(text):
    if NAME_FORM.fullmatch(text):
        return text
    raise ValueError


def moves_field(text):
    """Moves as (number, small letter); they are too many to write them out."""
    moves = []
    position = 0
    while position < len(text):
        found = MOVE_FORM.match(text, position)
        if not found:
            raise ValueError
        count = found[1] or "1"
        moves.append((number_field(1, 999)(count), found[2].lower()))
        position = found.end()
    return moves


ROW = number_field(1, MAX_ROWS)
COLUMN = number_field(1, MAX_COLUMNS)
COUNT = number_field(1, 999)


# ---------------------------------------------------------------- commands

Command = namedtuple("Command", "action fields needs_game is_block",
                     defaults=(True, False))


class Session:
    """Carries out the commands and collects the output."""

    def __init__(self, text):
        self._lines = [(number, line)
                       for number, line in enumerate(text.split("\n"), 1)
                       if line.strip() and not line.lstrip().startswith("#")]
        self._next = 0
        self.output = []
        self._levels = {}
        self._game = None
        self._marks = {}
        self._commands = {
            "level": Command(self._level, [name_field], needs_game=False, is_block=True),
            "levels": Command(self._list_levels, [], needs_game=False),
            "play": Command(self._play, [name_field], needs_game=False),
            "try": Command(self._try, [name_field, moves_field], needs_game=False),
            "scores": Command(self._scores, [], needs_game=False),
            "go": Command(self._go, [moves_field]),
            "walk": Command(self._walk, [ROW, COLUMN]),
            "push": Command(self._push, [ROW, COLUMN, ROW, COLUMN]),
            "undo": Command(self._undo, [COUNT]),
            "redo": Command(self._redo, [COUNT]),
            "mark": Command(self._mark, [name_field]),
            "back": Command(self._back, [name_field]),
            "show": Command(self._show, []),
            "moves": Command(self._moves, []),
            "reach": Command(self._reach, []),
            "trail": Command(self._trail, []),
            "dead": Command(self._dead, []),
            "check": Command(self._check, []),
            "bound": Command(self._bound, []),
            "solve": Command(self._solve, [number_field(1, 60)]),
        }

    def run(self):
        while self._next < len(self._lines):
            number, line = self._lines[self._next]
            self._next += 1
            try:
                self._execute(line)
            except CommandError as error:
                self._print(f"line {error.line or number}: {error}")

    def _print(self, text):
        self.output.append(text)

    def _execute(self, line):
        word, *fields = line.split()
        command = self._commands.get(word)
        if command is None:
            raise CommandError(f"unknown command {word}")
        block = self._take_block() if command.is_block else None
        if len(fields) != len(command.fields):
            raise CommandError("wrong number of fields")
        values = []
        for reader, field in zip(command.fields, fields):
            try:
                values.append(reader(field))
            except ValueError:
                raise CommandError(f"bad field {field}") from None
        if command.is_block:
            if block is None:
                raise CommandError(f"{word} without end")
            values.append(block)
        if command.needs_game and self._game is None:
            raise CommandError("no level is open")
        command.action(*values)

    def _take_block(self):
        """The lines up to the next end, or None if there is no end."""
        first = self._next
        for index in range(first, len(self._lines)):
            if self._lines[index][1].split() == ["end"]:
                self._next = index + 1
                return self._lines[first:index]
        self._next = len(self._lines)
        return None

    # Levels.

    def _find_level(self, name):
        if name not in self._levels:
            raise CommandError(f"no level {name}")
        return self._levels[name]

    def _sorted_levels(self):
        if not self._levels:
            self._print("no levels")
        return [level for _, level in sorted(self._levels.items())]

    def _level(self, name, block):
        if name in self._levels:
            raise CommandError(f"level {name} is there already")
        self._levels[name] = Level.read(name, block)
        self._print(str(self._levels[name]))

    def _list_levels(self):
        for level in self._sorted_levels():
            self._print(str(level))

    def _scores(self):
        for level in self._sorted_levels():
            score = level.score
            if score.times:
                moves, pushes = score.best
                self._print(f"{level.name}: solved {score.times} times,"
                            f" best {moves} moves, {pushes} pushes")
            else:
                self._print(f"{level.name}: not solved")

    def _play(self, name):
        self._game = Game(self._find_level(name))
        self._marks = {}

    # Moving.

    def _try(self, name, moves):
        game = Game(self._find_level(name))
        stopped = self._do_moves(game, moves)
        if stopped:
            self._print(stopped)
        else:
            state = "solved" if game.is_solved else "not solved"
            self._print(f"{state} after {len(game.moves)} moves, {game.pushes} pushes")

    def _go(self, moves):
        stopped = self._do_moves(self._game, moves, self._notice_solution)
        if stopped:
            self._print(stopped)

    @staticmethod
    def _do_moves(game, moves, after_push=lambda: None):
        """Do the moves; gives the message if they cannot all be done."""
        done = 0
        for count, direction in moves:
            for _ in range(count):
                try:
                    pushed = game.move(direction)
                except Blocked as reason:
                    return f"stopped at move {done + 1}: {reason}"
                done += 1
                if pushed:
                    after_push()
        return None

    def _notice_solution(self):
        """To be called after every push."""
        # There are as many goals as crates.  So no push leads from one
        # solved position to another, and this one was not solved before.
        game = self._game
        if game.is_solved:
            moves, pushes = len(game.moves), game.pushes
            self._print(f"solved with {moves} moves, {pushes} pushes")
            game.level.score.add(moves, pushes)

    def _do_found_moves(self, moves):
        self._do_moves(self._game, [(1, move.lower()) for move in moves],
                       self._notice_solution)

    def _find_cell(self, row, column):
        cell = self._game.board.cell(row, column)
        if cell is None:
            raise CommandError(f"no cell {row} {column}")
        return cell

    def _check_free(self, cell):
        game = self._game
        if cell not in game.board.floor or cell in game.position.crates:
            raise CommandError(f"cell {game.board.describe(cell)} is not free")

    def _walk(self, row, column):
        target = self._find_cell(row, column)
        self._check_free(target)
        moves = self._game.board.walk(self._game.position, target)
        if moves is None:
            raise CommandError(f"no way to {row} {column}")
        self._print_moves(moves)
        self._do_found_moves(moves)

    def _push(self, from_row, from_column, to_row, to_column):
        crate = self._find_cell(from_row, from_column)
        target = self._find_cell(to_row, to_column)
        board, position = self._game.board, self._game.position
        if crate not in position.crates:
            raise CommandError(f"no crate at {from_row} {from_column}")
        self._check_free(target)
        pushes = board.find_pushes(position, crate, target)
        if pushes is None:
            raise CommandError(f"crate cannot get to {to_row} {to_column}")
        self._do_found_moves(self._print_pushes(pushes))

    def _print_moves(self, moves):
        text = f": {format_moves(moves)}" if moves else ""
        self._print(f"{len(moves)} moves{text}")

    def _print_pushes(self, pushes):
        """Print pushes with the moves for them, and give the moves."""
        moves = self._game.board.moves_for_pushes(self._game.position, pushes)
        self._print(f"{len(pushes)} pushes, {len(moves)} moves: {format_moves(moves)}")
        return moves

    def _undo(self, count):
        self._game.undo(count)

    def _redo(self, count):
        self._game.redo(count)

    def _mark(self, name):
        self._marks[name] = self._game.mark()

    def _back(self, name):
        if name not in self._marks:
            raise CommandError(f"no mark {name}")
        self._game.go_back(self._marks[name])

    # Showing.

    def _print_map(self, marks):
        self.output += self._game.board.draw(marks)

    def _marks_of_position(self):
        """The characters of the crates and the man."""
        goals = self._game.board.goals
        man, crates = self._game.position
        marks = {crate: "C" if crate in goals else "c" for crate in crates}
        marks[man] = "M" if man in goals else "m"
        return marks

    def _show(self):
        game = self._game
        crates = game.position.crates
        self._print_map(self._marks_of_position())
        self._print(f"{len(game.moves)} moves, {game.pushes} pushes,"
                    f" {len(crates & game.board.goals)} of {len(crates)} crates on goals")

    def _moves(self):
        self._print_moves(self._game.moves)

    def _reach(self):
        reached = self._game.board.ways(self._game.position)
        self._print_map(dict.fromkeys(reached, "+") | self._marks_of_position())
        self._print(f"{len(reached) - 1} cells")

    def _trail(self):
        self._print_map({cell: str(min(count, 9))
                         for cell, count in self._game.visits().items()})

    # Thinking.

    def _dead(self):
        dead = self._game.board.dead_cells
        self._print_map(dict.fromkeys(dead, "x"))
        self._print(f"{len(dead)} dead cells")

    def _check(self):
        board, crates = self._game.board, self._game.position.crates
        dead = sorted(crates & board.dead_cells)
        blocks = board.blocked_squares(crates)
        for crate in dead:
            self._print(f"crate at {board.describe(crate)} is on a dead cell")
        for cell in blocks:
            self._print(f"block at {board.describe(cell)}")
        if not dead and not blocks:
            self._print("no trouble")

    def _bound(self):
        crates = tuple(sorted(self._game.position.crates))
        pushes = self._game.board.lower_bound.pushes(crates)
        if pushes is None:
            self._print("cannot be solved")
        else:
            self._print(f"at least {pushes} pushes")

    def _solve(self, max_pushes):
        game = self._game
        if game.is_solved:
            self._print("solved already")
            return
        pushes = Solver(game.board).solve(game.position, max_pushes)
        if pushes is None:
            self._print(f"no solution with {max_pushes} pushes")
        else:
            self._print_pushes(pushes)


def main():
    session = Session(sys.stdin.read())
    session.run()
    if session.output:
        print("\n".join(session.output))


if __name__ == "__main__":
    main()
