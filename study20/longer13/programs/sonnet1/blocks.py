#!/usr/bin/env python3
"""Game and planner of falling blocks: reads commands on stdin.

Rows and columns are counted from 0 inside the program, row 0 at the bottom.
A board is a list of strings, one per row, with "." for an empty cell.
"""
import re
import sys
from collections import deque

EMPTY = "."

DEFAULT_SHAPES = {
    "I": "####",
    "O": "## ##",
    "T": ".#. ###",
    "S": ".## ##.",
    "Z": "##. .##",
    "J": "#.. ###",
    "L": "..# ###",
}


class CommandError(Exception):
    """An error message for the current input line."""


# ---------------------------------------------------------------- shapes

class Turn:
    """A shape lying in one of its four ways."""

    def __init__(self, rows):
        self.rows = rows                      # top row first
        self.height = len(rows)
        self.width = len(rows[0])
        self.cells = tuple((r, c)
                           for r, row in enumerate(reversed(rows))
                           for c, char in enumerate(row) if char == "#")


def make_turns(rows):
    turns = []
    for _ in range(4):
        turns.append(Turn(tuple(rows)))
        rows = ["".join(column) for column in zip(*rows[::-1])]
    return turns


def distinct_turns(turns):
    """Numbers of the turns that look different from all lower ones."""
    seen = set()
    result = []
    for number, turn in enumerate(turns):
        if turn.rows not in seen:
            seen.add(turn.rows)
            result.append(number)
    return result


def check_shape(rows):
    columns = list(zip(*rows))
    if any("#" not in edge
           for edge in (rows[0], rows[-1], columns[0], columns[-1])):
        raise CommandError("shape has an empty edge")
    cells = {(r, c) for r, row in enumerate(rows)
             for c, char in enumerate(row) if char == "#"}
    if len(group_of(next(iter(cells)), cells)) != len(cells):
        raise CommandError("shape is in pieces")


def group_of(start, cells):
    """All cells connected to start by their sides."""
    group = {start}
    todo = [start]
    while todo:
        r, c = todo.pop()
        for next_cell in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
            if next_cell in cells and next_cell not in group:
                group.add(next_cell)
                todo.append(next_cell)
    return group


# ---------------------------------------------------------------- board rules

def fits(grid, turn, row, column):
    """Is the place inside the board and empty?"""
    if row < 0 or column < 0 or row + turn.height > len(grid) \
            or column + turn.width > len(grid[0]):
        return False
    return all(grid[row + r][column + c] == EMPTY for r, c in turn.cells)


def fall(grid, turn, row, column):
    """The lowest row reached from a place where the shape fits."""
    while fits(grid, turn, row - 1, column):
        row -= 1
    return row


def drop_row(grid, turn, column):
    """Row where a shape coming from above stops; may be above the board."""
    height = len(grid)
    row = height
    while row > 0 and all(
            row - 1 + r >= height or grid[row - 1 + r][column + c] == EMPTY
            for r, c in turn.cells):
        row -= 1
    return row


def settle(grid):
    """Let all groups of cells that do not rest fall (sticky mode)."""
    cells = {(r, c): char for r, row in enumerate(grid)
             for c, char in enumerate(row) if char != EMPTY}
    while True:
        groups = []
        group_index = {}
        for cell in cells:
            if cell not in group_index:
                group = group_of(cell, cells)
                for member in group:
                    group_index[member] = len(groups)
                groups.append(group)
        resting = {group_index[cell] for cell in cells if cell[0] == 0}
        todo = list(resting)
        while todo:
            for r, c in groups[todo.pop()]:
                above = group_index.get((r + 1, c))
                if above is not None and above not in resting:
                    resting.add(above)
                    todo.append(above)
        if len(resting) == len(groups):
            break
        cells = {(r if group_index[r, c] in resting else r - 1, c): char
                 for (r, c), char in cells.items()}
    width = len(grid[0])
    return ["".join(cells.get((r, c), EMPTY) for c in range(width))
            for r in range(len(grid))]


def land(grid, turn, row, column, letter, sticky):
    """Place the shape and clear full rows.

    Returns (new grid, removed rows, points); the grid given is not changed.
    """
    grid = list(grid)
    for r, c in turn.cells:
        line = grid[row + r]
        grid[row + r] = line[:column + c] + letter + line[column + c + 1:]
    removed = points = 0
    round_number = 0
    blank = EMPTY * len(grid[0])
    while True:
        full = [r for r, line in enumerate(grid) if EMPTY not in line]
        if not full:
            return grid, removed, points
        round_number += 1
        removed += len(full)
        points += len(full) ** 2 * round_number
        if sticky:
            for r in full:
                grid[r] = blank
            grid = settle(grid)
        else:
            kept = [line for line in grid if EMPTY in line]
            grid = kept + [blank] * len(full)


def column_heights(grid):
    heights = []
    for column in zip(*grid):
        height = len(column)
        while height and column[height - 1] == EMPTY:
            height -= 1
        heights.append(height)
    return heights


def measure(grid):
    """(heights, holes, bumps) of a board."""
    heights = column_heights(grid)
    holes = sum(column[:height].count(EMPTY)
                for column, height in zip(zip(*grid), heights))
    bumps = sum(abs(a - b) for a, b in zip(heights, heights[1:]))
    return heights, holes, bumps


# ---------------------------------------------------------------- moving

def spawn(grid, turns):
    turn = turns[0]
    state = (0, len(grid) - turn.height,
             (len(grid[0]) - turn.width) // 2)
    if not fits(grid, turn, state[1], state[2]):
        raise CommandError("no room")
    return state


def press(grid, turns, state, key):
    """The state (turn, row, column) after one key, or None if d lands."""
    number, row, column = state
    if key == "d":
        if fits(grid, turns[number], row - 1, column):
            return number, row - 1, column
        return None
    if key in "lr":
        new_column = column + (1 if key == "r" else -1)
        if fits(grid, turns[number], row, new_column):
            return number, row, new_column
        return state
    new_number = (number + (1 if key == "t" else -1)) % 4
    turn = turns[new_number]
    new_row = row + turns[number].height - turn.height
    for new_column in (column, column - 1, column + 1):
        if fits(grid, turn, new_row, new_column):
            return new_number, new_row, new_column
    return state


def reachable(grid, turns):
    """All states with their shortest keys, in order of (length, ASCII)."""
    start = spawn(grid, turns)
    seen = {start}
    queue = deque([(start, "")])
    while queue:
        state, keys = queue.popleft()
        yield state, keys
        for key in "dlrtu":
            following = press(grid, turns, state, key)
            if following is not None and following not in seen:
                seen.add(following)
                queue.append((following, keys + key))


def covered(turn, row, column):
    return frozenset((row + r, column + c) for r, c in turn.cells)


# ---------------------------------------------------------------- planning

def best_plan(grid, shapes, sticky):
    """Best (value, moves) for dropping the shapes, or None.

    shapes is a list of turn lists.  Ways are tried in the order of
    preference, so only a greater value replaces the best one.
    """
    best = None

    def search(board, depth, points, moves):
        nonlocal best
        if depth == len(shapes):
            heights, holes, bumps = measure(board)
            value = 10 * points - 4 * holes - sum(heights) - bumps
            if best is None or value > best[0]:
                best = (value, moves)
            return
        turns = shapes[depth]
        for number in distinct_turns(turns):
            turn = turns[number]
            for column in range(len(board[0]) - turn.width + 1):
                row = drop_row(board, turn, column)
                if row + turn.height > len(board):
                    continue
                new_board, _, gained = land(
                    board, turn, row, column, "X", sticky)
                search(new_board, depth + 1, points + gained,
                       moves + [(number, column)])

    search(grid, 0, 0, [])
    return best


# ---------------------------------------------------------------- the game

class Game:
    def __init__(self):
        self.shapes = {letter: make_turns(rows.split())
                       for letter, rows in DEFAULT_SHAPES.items()}
        self.grid = None
        self.sticky = False
        self.history = []        # (grid before, removed rows, points)

    def turns_of(self, letter):
        if letter not in self.shapes:
            raise CommandError(f"unknown shape {letter}")
        return self.shapes[letter]

    def finish_landing(self, letter, number, row, column):
        turn = self.shapes[letter][number]
        before = self.grid
        self.grid, removed, points = land(
            before, turn, row, column, letter, self.sticky)
        self.history.append((before, removed, points))
        text = (f"{letter} turn {number} lands at row {row + 1}, "
                f"column {column + 1}")
        if removed:
            text += f", {removed} rows, {points} points"
        return [text]

    # One method per command; arguments are already converted.

    def do_board(self, width, height, mode):
        self.grid = [EMPTY * width] * height
        self.sticky = mode == "sticky"
        self.history = []

    def do_fill(self, row, text):
        if row > len(self.grid):
            raise CommandError(f"no row {row}")
        if len(text) != len(self.grid[0]):
            raise CommandError(
                f"row needs {len(self.grid[0])} characters")
        if EMPTY not in text:
            raise CommandError("row would be full")
        self.grid = list(self.grid)
        self.grid[row - 1] = text
        self.history = []

    def do_shape(self, letter, *rows):
        check_shape(rows)
        self.shapes[letter] = make_turns(list(rows))

    def do_turns(self, letter):
        turns = self.turns_of(letter)
        lines = []
        for number in distinct_turns(turns):
            lines.append(f"turn {number}")
            lines.extend(turns[number].rows)
        return lines

    def do_drop(self, letter, number, column):
        turn = self.turns_of(letter)[number]
        if column - 1 + turn.width > len(self.grid[0]):
            raise CommandError(f"column {column} does not fit")
        row = drop_row(self.grid, turn, column - 1)
        if row + turn.height > len(self.grid):
            raise CommandError("no room")
        return self.finish_landing(letter, number, row, column - 1)

    def do_play(self, letter, keys):
        turns = self.turns_of(letter)
        state = spawn(self.grid, turns)
        for key in keys.replace("-", ""):
            following = press(self.grid, turns, state, key)
            if following is None:
                break
            state = following
        number, row, column = state
        row = fall(self.grid, turns[number], row, column)
        return self.finish_landing(letter, number, row, column)

    def do_show(self):
        blank = EMPTY * len(self.grid[0])
        top = len(self.grid)
        while top and self.grid[top - 1] == blank:
            top -= 1
        if not top:
            return ["empty board"]
        return [f"|{line}|" for line in reversed(self.grid[:top])]

    def do_stats(self):
        heights, holes, bumps = measure(self.grid)
        rows = sum(entry[1] for entry in self.history)
        points = sum(entry[2] for entry in self.history)
        return ["heights " + " ".join(map(str, heights)),
                f"holes {holes}, bumps {bumps}, "
                f"pieces {len(self.history)}, rows {rows}, points {points}"]

    def do_undo(self, count):
        if count > len(self.history):
            raise CommandError(
                f"only {len(self.history)} pieces to take back")
        self.grid = self.history[-count][0]
        del self.history[-count:]

    def do_plan(self, letters):
        shapes = [self.turns_of(letter) for letter in letters]
        best = best_plan(self.grid, shapes, self.sticky)
        if best is None:
            raise CommandError("no room")
        value, moves = best
        steps = ", ".join(f"{letter} {number} {column + 1}"
                          for letter, (number, column) in zip(letters, moves))
        return [f"plan: {steps}, value {value}"]

    def do_places(self, letter):
        turns = self.turns_of(letter)
        played = set()
        for (number, row, column), _ in reachable(self.grid, turns):
            turn = turns[number]
            row = fall(self.grid, turn, row, column)
            played.add(covered(turn, row, column))
        dropped = set()
        for turn in turns:
            for column in range(len(self.grid[0]) - turn.width + 1):
                row = drop_row(self.grid, turn, column)
                if row + turn.height <= len(self.grid):
                    dropped.add(covered(turn, row, column))
        return [f"{len(played)} places, {len(played - dropped)} covered"]

    def do_route(self, letter, number, row, column):
        turns = self.turns_of(letter)
        target = (number, row - 1, column - 1)
        for (turn, r, c), keys in reachable(self.grid, turns):
            if (turn, fall(self.grid, turns[turn], r, c), c) == target:
                return [f"keys {keys or '-'}"]
        raise CommandError("cannot be reached")


# ---------------------------------------------------------------- fields

def number_in(low, high):
    def convert(field):
        if re.fullmatch("[0-9]+", field) and low <= int(field) <= high:
            return int(field)
        return None
    return convert


def matching(pattern):
    def convert(field):
        return field if re.fullmatch(pattern, field) else None
    return convert


LETTER = matching("[A-Z]")

# command: converters of its fields ("shape" is handled separately)
COMMANDS = {
    "board": (number_in(4, 12), number_in(4, 24), matching("plain|sticky")),
    "fill": (number_in(1, 24), matching("[.A-Z]+")),
    "shape": None,
    "turns": (LETTER,),
    "drop": (LETTER, number_in(0, 3), number_in(1, 12)),
    "play": (LETTER, matching("[dlrtu]+|-")),
    "show": (),
    "stats": (),
    "undo": (number_in(1, 99),),
    "plan": (matching("[A-Z]{1,3}"),),
    "places": (LETTER,),
    "route": (LETTER, number_in(0, 3), number_in(1, 24), number_in(1, 12)),
}
NEEDS_NO_BOARD = {"board", "shape", "turns"}


def shape_converters(fields):
    if not 2 <= len(fields) <= 5:
        raise CommandError("wrong number of fields")
    length = len(fields[1])

    def row(field):
        if re.fullmatch("[#.]{1,4}", field) and len(field) == length:
            return field
        return None

    return (LETTER,) + (row,) * (len(fields) - 1)


def execute(game, words):
    command, fields = words[0], words[1:]
    if command not in COMMANDS:
        raise CommandError(f"unknown command {command}")
    if command == "shape":
        converters = shape_converters(fields)
    else:
        converters = COMMANDS[command]
        if len(fields) != len(converters):
            raise CommandError("wrong number of fields")
    values = []
    for field, convert in zip(fields, converters):
        value = convert(field)
        if value is None:
            raise CommandError(f"bad field {field}")
        values.append(value)
    if command not in NEEDS_NO_BOARD and game.grid is None:
        raise CommandError("no board")
    return getattr(game, "do_" + command)(*values) or []


def main():
    game = Game()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = [word for word in line.split(" ") if word]
        if not words or words[0].startswith("#"):
            continue
        try:
            for output in execute(game, words):
                print(output)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
