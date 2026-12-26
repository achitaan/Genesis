"""Keep, play and solve levels of a game in which a man pushes crates.

Commands are read from stdin, results are written to stdout.

  Board         walls and goals of a level, with all that follows from them
  read_level    from the rows of a map to a Level
  Game          a position with the moves that led to it
  find_push_way, Solver    the two searches
  Interpreter   the commands, their errors and their output

A cell is a number: row * stride + column.  Around the map there is a border
of wall, so that every neighbour of a cell on the map is a cell, too.  A set
of cells is mostly kept as an integer with one bit for each cell ("mask").
"""

import re
import sys
from collections import deque
from itertools import groupby

DIRECTIONS = "dlru"  # in the order in which ways are compared
MAX_ROWS = 20
MAX_COLUMNS = 20
MAX_CRATES = 8

WALL = "X"
FLOOR = "_"
GOAL = "o"
ROW = re.compile(r"[X_ocCmM]{1,%d}" % MAX_COLUMNS)


class CommandError(Exception):
    """A message for a line; for the line of the command if none is given."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


# ---------------------------------------------------------------- board


def cells_of(mask):
    """The cells of a mask, by rows from the top, each from the left."""
    while mask:
        lowest = mask & -mask
        yield lowest.bit_length() - 1
        mask ^= lowest


def mask_of(cells):
    mask = 0
    for cell in cells:
        mask |= 1 << cell
    return mask


class Board:
    def __init__(self, height, width, floor_cells, goal_cells):
        self.height = height
        self.width = width
        self.stride = width + 2
        self.floor = mask_of(floor_cells)
        self.goals = mask_of(goal_cells)
        self.offsets = {"d": self.stride, "l": -1, "r": 1, "u": -self.stride}
        self._push_distances = [self._pushes_to(goal) for goal in goal_cells]
        self.dead = mask_of(
            cell for cell in floor_cells
            if not any(cell in distances for distances in self._push_distances))
        # the cheapest ways to give goals to the first crates, by these crates
        self._assignments = {(): {0: 0}}

    def cell(self, row, column):
        """The cell, or None if it is outside the map."""
        if 1 <= row <= self.height and 1 <= column <= self.width:
            return row * self.stride + column
        return None

    def place(self, cell):
        """The text "ROW COLUMN" for a cell."""
        row, column = divmod(cell, self.stride)
        return f"{row} {column}"

    def is_floor(self, cell):
        return self.floor >> cell & 1

    def _pushes_to(self, goal):
        """Pushes needed to bring a single crate to the goal, by its cell."""
        distances = {goal: 0}
        queue = deque([goal])
        while queue:
            cell = queue.popleft()
            for offset in self.offsets.values():
                before = cell - offset
                if (before not in distances and self.is_floor(before)
                        and self.is_floor(before - offset)):
                    distances[before] = distances[cell] + 1
                    queue.append(before)
        return distances

    def least_pushes(self, crates):
        """A lower bound for the pushes to solve; None if it is impossible.

        `crates` is a mask.  Every crate gets a goal of its own with the least
        sum of distances.  Results for the first crates are kept, because the
        solver asks for many positions that differ only in one crate.
        """
        return min(self._assign(tuple(cells_of(crates))).values(), default=None)

    def _assign(self, crates):
        """The least sums for these crates, by the mask of the goals used."""
        known = self._assignments.get(crates)
        if known is not None:
            return known
        sums = {}
        options = [(1 << number, distances[crates[-1]])
                   for number, distances in enumerate(self._push_distances)
                   if crates[-1] in distances]
        for used, total in self._assign(crates[:-1]).items():
            for goal, distance in options:
                if not used & goal:
                    new_used = used | goal
                    new_total = total + distance
                    if new_total < sums.get(new_used, new_total + 1):
                        sums[new_used] = new_total
        self._assignments[crates] = sums
        return sums

    def region(self, man, crates):
        """The mask of all cells that the man can walk to, and his own."""
        free = self.floor & ~crates
        stride = self.stride
        region = 1 << man
        while True:
            wider = (region | region << 1 | region >> 1
                     | region << stride | region >> stride) & free
            if wider == region:
                return region
            region = wider

    def walk(self, man, target, crates):
        """The moves of the first shortest way without a push, or None."""
        free = self.floor & ~crates
        distances = {target: 0}
        queue = deque([target])
        while queue and man not in distances:
            cell = queue.popleft()
            for offset in self.offsets.values():
                neighbour = cell + offset
                if free >> neighbour & 1 and neighbour not in distances:
                    distances[neighbour] = distances[cell] + 1
                    queue.append(neighbour)
        if man not in distances:
            return None
        moves = []
        while man != target:
            for direction in DIRECTIONS:
                neighbour = man + self.offsets[direction]
                if distances.get(neighbour) == distances[man] - 1:
                    moves.append(direction)
                    man = neighbour
                    break
        return "".join(moves)

    def draw(self, marks):
        """The rows of the map; `marks` gives other characters for cells."""
        rows = []
        for row in range(1, self.height + 1):
            start = row * self.stride + 1
            rows.append("".join(
                marks.get(cell) or self._ground(cell)
                for cell in range(start, start + self.width)))
        return rows

    def _ground(self, cell):
        if not self.is_floor(cell):
            return WALL
        return GOAL if self.goals >> cell & 1 else FLOOR


# --------------------------------------------------------------- levels


class Level:
    def __init__(self, name, board, crates, man):
        self.name = name
        self.board = board
        self.crates = crates
        self.man = man
        self.times_solved = 0
        self.best = None  # (moves, pushes)

    def add_solution(self, moves, pushes):
        self.times_solved += 1
        if self.best is None or (moves, pushes) < self.best:
            self.best = (moves, pushes)

    def describe(self):
        return (f"level {self.name}: {self.board.height} rows, "
                f"{self.board.width} columns, {self.crates.bit_count()} crates")

    def describe_score(self):
        if self.best is None:
            return f"{self.name}: not solved"
        moves, pushes = self.best
        return (f"{self.name}: solved {self.times_solved} times, "
                f"best {moves} moves, {pushes} pushes")


def read_level(name, lines):
    """Make a Level from the (line number, text) of its rows."""
    if not lines:
        raise CommandError("map is empty")
    rows = []
    for number, text in lines:
        if not ROW.fullmatch(text):
            raise CommandError(f"bad row {text}", number)
        rows.append(text)
    if len(rows) > MAX_ROWS:
        raise CommandError(f"more than {MAX_ROWS} rows")
    width = max(map(len, rows))
    cells = {character: [] for character in "X_ocCmM"}
    for row, text in enumerate(rows, 1):
        for column, character in enumerate(text, 1):
            cells[character].append(row * (width + 2) + column)
    men = cells["m"] + cells["M"]
    crates = cells["c"] + cells["C"]
    goals = sorted(cells["o"] + cells["C"] + cells["M"])
    if len(men) != 1:
        raise CommandError(f"{len(men)} men instead of 1")
    if not crates:
        raise CommandError("no crates")
    if len(crates) > MAX_CRATES:
        raise CommandError(f"more than {MAX_CRATES} crates")
    if len(crates) != len(goals):
        raise CommandError(f"{len(crates)} crates but {len(goals)} goals")
    floor = sorted(set(cells["_"] + men + crates + goals))
    board = Board(len(rows), width, floor, goals)
    return Level(name, board, mask_of(crates), men[0])


# ----------------------------------------------------------------- game


def format_moves(moves):
    """Moves as they are printed, such as "2r3Ru"."""
    parts = []
    for letter, group in groupby(moves):
        count = len(list(group))
        parts.append(f"{count}{letter}" if count > 1 else letter)
    return "".join(parts)


class Game:
    """A position of a level, with all moves that led to it.

    In `moves` the pushes are capital letters.
    """

    def __init__(self, level):
        self.level = level
        self.board = level.board
        self.crates = level.crates
        self.man = level.man
        self.moves = []
        self.pushes = 0
        self._undone = []  # moves taken back, the last one at the end

    @property
    def is_solved(self):
        return self.crates == self.board.goals

    @property
    def undone_count(self):
        return len(self._undone)

    def crates_on_goals(self):
        return (self.crates & self.board.goals).bit_count()

    def _move(self, direction):
        """Do one move; returns why it is not possible, or None."""
        offset = self.board.offsets[direction]
        target = self.man + offset
        if not self.board.is_floor(target):
            return "wall"
        if self.crates >> target & 1:
            behind = target + offset
            if not self.board.is_floor(behind) or self.crates >> behind & 1:
                return "crate cannot move"
            self.crates ^= 1 << target | 1 << behind
            self.pushes += 1
            direction = direction.upper()
        self.man = target
        self.moves.append(direction)
        return None

    def perform(self, moves):
        """Do moves as long as they are possible.

        Returns the (moves, pushes) of the game at every time when a position
        became solved, and the message about the move that stopped it or None.
        """
        solutions = []
        for number, letter in enumerate(moves, 1):
            was_solved = self.is_solved
            obstacle = self._move(letter.lower())
            if obstacle is not None:
                return solutions, f"stopped at move {number}: {obstacle}"
            self._undone.clear()
            if self.is_solved and not was_solved:
                solutions.append((len(self.moves), self.pushes))
        return solutions, None

    def undo(self, count):
        for _ in range(count):
            letter = self.moves.pop()
            offset = self.board.offsets[letter.lower()]
            if letter.isupper():
                self.crates ^= 1 << self.man | 1 << self.man + offset
                self.pushes -= 1
            self.man -= offset
            self._undone.append(letter)

    def redo(self, count):
        for _ in range(count):
            self._move(self._undone.pop().lower())

    def snapshot(self):
        return self.crates, self.man, tuple(self.moves), self.pushes

    def restore(self, snapshot):
        self.crates, self.man, moves, self.pushes = snapshot
        self.moves = list(moves)
        self._undone.clear()

    def entered(self):
        """How often the man has entered each cell, by cell."""
        cell = self.level.man
        counts = {cell: 1}
        for letter in self.moves:
            cell += self.board.offsets[letter.lower()]
            counts[cell] = counts.get(cell, 0) + 1
        return counts

    def moves_for_pushes(self, pushes):
        """The moves for pushes (cell of the crate, direction), with walks."""
        crates = self.crates
        man = self.man
        moves = []
        for crate, direction in pushes:
            offset = self.board.offsets[direction]
            moves.append(self.board.walk(man, crate - offset, crates))
            moves.append(direction.upper())
            crates ^= 1 << crate | 1 << crate + offset
            man = crate
        return "".join(moves)


# ------------------------------------------------------------- searches


def find_push_way(board, man, crates, start, target):
    """The first shortest list of pushes for one crate, or None.

    A breadth-first search over the cells of the crate and the man.  Because
    the directions are tried in their order, the first way found to a state
    is also the first one in the order of ways.
    """
    others = crates & ~(1 << start)
    free = board.floor & ~others
    first = (start, man)
    came_from = {first: None}
    queue = deque([first])
    while queue:
        state = queue.popleft()
        crate, man = state
        if crate == target:
            pushes = []
            while came_from[state] is not None:
                state, push = came_from[state]
                pushes.append(push)
            return pushes[::-1]
        region = board.region(man, others | 1 << crate)
        for direction in DIRECTIONS:
            offset = board.offsets[direction]
            if region >> crate - offset & 1 and free >> crate + offset & 1:
                new_state = (crate + offset, crate)
                if new_state not in came_from:
                    came_from[new_state] = (state, (crate, direction))
                    queue.append(new_state)
    return None


class Solver:
    """Finds the first one of the solutions with the fewest pushes.

    A state is (mask of the crates, mask of the region of the man).  At first
    an A* search finds the number of pushes, then a depth-first search in the
    order of the pushes finds the first solution of this length.
    """

    def __init__(self, board):
        self._board = board
        stride = board.stride
        floor = board.floor
        alive = floor & ~board.dead
        self._alive = alive
        # where a crate can be pushed along a row or a column, and usefully
        self._row_movable = (floor << 1 & floor >> 1
                             & (alive << 1 | alive >> 1))
        self._column_movable = (floor << stride & floor >> stride
                                & (alive << stride | alive >> stride))

    def solve(self, crates, man, max_pushes):
        """A list of pushes (cell of the crate, direction), or None."""
        start = (crates, self._board.region(man, crates))
        depths = {start: 0}
        length = self._fewest_pushes(start, depths, max_pushes)
        if length is None:
            return None
        solution = []
        self._find_first(start, 0, length, depths, {}, solution)
        return solution[::-1]

    def _pushes(self, state):
        """All (cell, direction, new state) in order, without lost ones."""
        crates, region = state
        board = self._board
        targets = self._alive & ~crates
        found = []
        for order, direction in enumerate(DIRECTIONS):
            offset = board.offsets[direction]
            if offset > 0:
                movable = region << offset & crates & targets >> offset
            else:
                movable = region >> -offset & crates & targets << -offset
            for cell in cells_of(movable):
                found.append((cell, order, direction, offset))
        found.sort()
        for cell, _, direction, offset in found:
            new_crates = crates ^ (1 << cell | 1 << cell + offset)
            if not self._is_blocked(new_crates):
                region = board.region(cell, new_crates)
                yield cell, direction, (new_crates, region)

    def _is_blocked(self, crates):
        """Is there a crate, not on a goal, that can never move again?

        Crates that might move are taken away until only those are left that
        hold each other in their places, together with the walls.
        """
        stride = self._board.stride
        fixed = crates
        while fixed:
            movable = fixed & (
                self._row_movable & ~(fixed << 1 | fixed >> 1)
                | self._column_movable & ~(fixed << stride | fixed >> stride))
            if not movable:
                return fixed & ~self._board.goals != 0
            fixed ^= movable
        return False

    def _fewest_pushes(self, start, depths, max_pushes):
        """The A* search; `depths` gets the pushes to every state it meets."""
        least_pushes = self._board.least_pushes
        estimate = least_pushes(start[0])
        if estimate is None:
            return None
        waiting = [[] for _ in range(max_pushes + 1)]  # by estimated length
        if estimate <= max_pushes:
            waiting[estimate].append((start, 0))
        done = set()
        for length, states in enumerate(waiting):
            while states:
                state, depth = states.pop()
                if state in done:
                    continue
                if state[0] == self._board.goals:
                    return depth
                done.add(state)
                for _, _, new_state in self._pushes(state):
                    if depths.get(new_state, max_pushes + 1) <= depth + 1:
                        continue
                    estimate = least_pushes(new_state[0])
                    if estimate is None or depth + 1 + estimate > max_pushes:
                        continue
                    depths[new_state] = depth + 1
                    waiting[depth + 1 + estimate].append((new_state, depth + 1))
        return None

    def _find_first(self, state, depth, length, depths, failed, solution):
        """Search in order; fills `solution` from its end when it returns True.

        `failed` has the least depth at which a state did not lead to a goal.
        """
        if state[0] == self._board.goals:
            return True
        for cell, direction, new_state in self._pushes(state):
            new_depth = depth + 1
            if (depths.get(new_state, new_depth) < new_depth
                    or failed.get(new_state, length + 1) <= new_depth):
                continue
            estimate = self._board.least_pushes(new_state[0])
            if estimate is None or new_depth + estimate > length:
                continue
            if self._find_first(new_state, new_depth, length,
                                depths, failed, solution):
                solution.append((cell, direction))
                return True
        failed[state] = depth
        return False


# --------------------------------------------------------------- fields

NAME = re.compile(r"[a-z][a-z0-9]{0,11}")
NUMBER = re.compile(r"[0-9]+")
MOVE = re.compile(r"([0-9]*)([dlruDLRU])")
MOVES = re.compile(r"(?:[0-9]*[dlruDLRU])+")
MAX_REPEAT = 999


# A form is a function that returns the value of a field, or None if it is bad.

def name_form(text):
    return text if NAME.fullmatch(text) else None


def number_form(low, high):
    def parse(text):
        if NUMBER.fullmatch(text) and low <= int(text) <= high:
            return int(text)
        return None
    return parse


def moves_form(text):
    """The moves one by one, as small letters."""
    if not MOVES.fullmatch(text):
        return None
    parts = []
    for count, letter in MOVE.findall(text):
        repeat = int(count) if count else 1
        if not 1 <= repeat <= MAX_REPEAT:
            return None
        parts.append(letter.lower() * repeat)
    return "".join(parts)


# ------------------------------------------------------------- commands


class Command:
    def __init__(self, run, *forms, needs_game=True, block=False):
        self.run = run
        self.forms = forms
        self.needs_game = needs_game
        self.block = block


class Interpreter:
    def __init__(self, text):
        self._lines = [
            (number, line.strip())
            for number, line in enumerate(text.split("\n"), 1)
            if line.strip() and not line.lstrip().startswith("#")]
        self._position = 0
        self._output = []
        self._levels = {}
        self._game = None
        self._marks = {}
        name = name_form
        place = number_form(1, 20)
        count = number_form(1, 999)
        self._commands = {
            "level": Command(self._level, name, needs_game=False, block=True),
            "levels": Command(self._list_levels, needs_game=False),
            "play": Command(self._play, name, needs_game=False),
            "try": Command(self._try, name, moves_form, needs_game=False),
            "go": Command(self._go, moves_form),
            "walk": Command(self._walk, place, place),
            "push": Command(self._push, place, place, place, place),
            "undo": Command(self._undo, count),
            "redo": Command(self._redo, count),
            "mark": Command(self._mark, name),
            "back": Command(self._back, name),
            "show": Command(self._show),
            "moves": Command(self._moves),
            "reach": Command(self._reach),
            "trail": Command(self._trail),
            "dead": Command(self._dead),
            "check": Command(self._check),
            "bound": Command(self._bound),
            "solve": Command(self._solve, number_form(1, 60)),
            "scores": Command(self._scores, needs_game=False),
        }

    def run(self):
        while self._position < len(self._lines):
            number, line = self._lines[self._position]
            self._position += 1
            try:
                self._execute(*line.split())
            except CommandError as error:
                self._print(f"line {error.line or number}: {error}")
        return self._output

    def _execute(self, word, *fields):
        command = self._commands.get(word)
        if command is None:
            raise CommandError(f"unknown command {word}")
        extra = []
        has_end = True
        if command.block:
            block, has_end = self._take_block()
            extra.append(block)
        if len(fields) != len(command.forms):
            raise CommandError("wrong number of fields")
        values = []
        for field, form in zip(fields, command.forms):
            value = form(field)
            if value is None:
                raise CommandError(f"bad field {field}")
            values.append(value)
        if not has_end:
            raise CommandError(f"{word} without end")
        if command.needs_game and self._game is None:
            raise CommandError("no level is open")
        command.run(*values, *extra)

    def _take_block(self):
        """The lines up to "end", and whether there is an "end"."""
        block = []
        while self._position < len(self._lines):
            number, line = self._lines[self._position]
            self._position += 1
            if line == "end":
                return block, True
            block.append((number, line))
        return block, False

    def _print(self, text):
        self._output.append(text)

    def _print_map(self, marks):
        self._output.extend(self._game.board.draw(marks))

    # Levels

    def _level(self, name, lines):
        if name in self._levels:
            raise CommandError(f"level {name} is there already")
        level = read_level(name, lines)
        self._levels[name] = level
        self._print(level.describe())

    def _find_level(self, name):
        if name not in self._levels:
            raise CommandError(f"no level {name}")
        return self._levels[name]

    def _print_levels(self, describe):
        for name in sorted(self._levels):
            self._print(describe(self._levels[name]))
        if not self._levels:
            self._print("no levels")

    def _list_levels(self):
        self._print_levels(Level.describe)

    def _scores(self):
        self._print_levels(Level.describe_score)

    def _play(self, name):
        self._game = Game(self._find_level(name))
        self._marks = {}

    def _try(self, name, moves):
        game = Game(self._find_level(name))
        _, stopped = game.perform(moves)
        if stopped:
            self._print(stopped)
            return
        result = "solved" if game.is_solved else "not solved"
        self._print(f"{result} after {len(game.moves)} moves, "
                    f"{game.pushes} pushes")

    # Moves in the game

    def _perform(self, moves):
        solutions, stopped = self._game.perform(moves)
        for move_count, push_count in solutions:
            self._game.level.add_solution(move_count, push_count)
            self._print(f"solved with {move_count} moves, {push_count} pushes")
        if stopped:
            self._print(stopped)

    def _go(self, moves):
        self._perform(moves)

    def _find_cell(self, row, column):
        cell = self._game.board.cell(row, column)
        if cell is None:
            raise CommandError(f"no cell {row} {column}")
        return cell

    def _check_free(self, cell):
        game = self._game
        if not game.board.is_floor(cell) or game.crates >> cell & 1:
            raise CommandError(f"cell {game.board.place(cell)} is not free")

    def _print_moves(self, moves):
        if moves:
            self._print(f"{len(moves)} moves: {format_moves(moves)}")
        else:
            self._print("0 moves")

    def _print_pushes(self, pushes, moves):
        self._print(f"{len(pushes)} pushes, {len(moves)} moves: "
                    f"{format_moves(moves)}")

    def _walk(self, row, column):
        game = self._game
        target = self._find_cell(row, column)
        self._check_free(target)
        moves = game.board.walk(game.man, target, game.crates)
        if moves is None:
            raise CommandError(f"no way to {row} {column}")
        self._print_moves(moves)
        self._perform(moves)

    def _push(self, from_row, from_column, to_row, to_column):
        game = self._game
        start = self._find_cell(from_row, from_column)
        target = self._find_cell(to_row, to_column)
        if not game.crates >> start & 1:
            raise CommandError(f"no crate at {from_row} {from_column}")
        self._check_free(target)
        pushes = find_push_way(game.board, game.man, game.crates, start, target)
        if pushes is None:
            raise CommandError(f"crate cannot get to {to_row} {to_column}")
        moves = game.moves_for_pushes(pushes)
        self._print_pushes(pushes, moves)
        self._perform(moves)

    def _undo(self, count):
        possible = len(self._game.moves)
        if count > possible:
            raise CommandError(f"only {possible} moves to take back")
        self._game.undo(count)

    def _redo(self, count):
        possible = self._game.undone_count
        if count > possible:
            raise CommandError(f"only {possible} moves to do again")
        self._game.redo(count)

    def _mark(self, name):
        self._marks[name] = self._game.snapshot()

    def _back(self, name):
        if name not in self._marks:
            raise CommandError(f"no mark {name}")
        self._game.restore(self._marks[name])

    # Looking at the position

    def _position_marks(self):
        """The characters for the man and the crates, by cell."""
        game = self._game
        goals = game.board.goals
        marks = {cell: "C" if goals >> cell & 1 else "c"
                 for cell in cells_of(game.crates)}
        marks[game.man] = "M" if goals >> game.man & 1 else "m"
        return marks

    def _show(self):
        game = self._game
        self._print_map(self._position_marks())
        self._print(f"{len(game.moves)} moves, {game.pushes} pushes, "
                    f"{game.crates_on_goals()} of {game.crates.bit_count()} "
                    f"crates on goals")

    def _moves(self):
        self._print_moves(self._game.moves)

    def _reach(self):
        game = self._game
        region = game.board.region(game.man, game.crates) & ~(1 << game.man)
        marks = self._position_marks()
        marks.update((cell, "+") for cell in cells_of(region))
        self._print_map(marks)
        self._print(f"{region.bit_count()} cells")

    def _trail(self):
        self._print_map({cell: str(min(count, 9))
                         for cell, count in self._game.entered().items()})

    def _dead(self):
        dead = self._game.board.dead
        self._print_map({cell: "x" for cell in cells_of(dead)})
        self._print(f"{dead.bit_count()} dead cells")

    def _check(self):
        board = self._game.board
        crates = self._game.crates
        troubles = [f"crate at {board.place(cell)} is on a dead cell"
                    for cell in cells_of(crates & board.dead)]
        free = board.floor & ~crates
        misplaced = crates & ~board.goals
        for row in range(1, board.height):
            for column in range(1, board.width):
                corner = board.cell(row, column)
                square = mask_of((corner, corner + 1, corner + board.stride,
                                  corner + board.stride + 1))
                if not square & free and square & misplaced:
                    troubles.append(f"block at {row} {column}")
        self._output.extend(troubles or ["no trouble"])

    def _bound(self):
        pushes = self._game.board.least_pushes(self._game.crates)
        if pushes is None:
            self._print("cannot be solved")
        else:
            self._print(f"at least {pushes} pushes")

    def _solve(self, max_pushes):
        game = self._game
        if game.is_solved:
            self._print("solved already")
            return
        pushes = Solver(game.board).solve(game.crates, game.man, max_pushes)
        if pushes is None:
            self._print(f"no solution with {max_pushes} pushes")
        else:
            self._print_pushes(pushes, game.moves_for_pushes(pushes))


def main():
    output = Interpreter(sys.stdin.read()).run()
    sys.stdout.write("".join(line + "\n" for line in output))


if __name__ == "__main__":
    main()
